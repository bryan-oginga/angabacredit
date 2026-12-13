"""
Guarantor recovery — pay a borrower's overdue installments from their
guarantors' accounts.

Organisation setting (Settings → Financial, FinancialSettings):
  guarantor_recovery_enabled       off by default
  guarantor_recovery_after_days    an installment unpaid this many days past
                                   its due date is "in default"
  guarantor_recovery_account_type  which guarantor account pays (empty: their
                                   Client balance)

Daily (loans.tasks.guarantor_recovery), per open loan with an installment in
default: what those installments still owe is taken from each guarantor who
is a client of the organisation, in the order they were added, until it is
covered. Each guarantor pays at most what their account holds (less any
Reconciliation move still waiting for approval) and, when a guaranteed_amount
is set on the loan, no more than that across all runs. Installments that are
late but not yet in default are left for the borrower.

Money moves the same way as a Reconciliation "account → loan": the guarantor's
account is debited and the loan repaid with ledger_origin wallet_apply, so the
books take it from that account's liability. Every recovery is a
GuarantorRecovery row and a loan audit entry, and both the guarantor and the
borrower are told by SMS/email.

The guarantor's consent is part of the organisation's guarantor terms; the loan
agreement (loans.services.agreement) states it while the setting is on.
"""
import logging
from datetime import timedelta
from decimal import Decimal, ROUND_HALF_UP

from django.db import connection, transaction
from django.db.models import Sum

logger = logging.getLogger("loans.guarantor_recovery")

ZERO = Decimal("0.00")
OPEN = ("Disbursed", "Active")


def _q(value):
    return Decimal(str(value or 0)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def settings_on():
    """The FinancialSettings row when recovery is switched on, else None."""
    from settings.models.financial_settings import FinancialSettings
    fs = FinancialSettings.objects.select_related("guarantor_recovery_account_type").first()
    return fs if fs is not None and fs.guarantor_recovery_enabled else None


def _in_default(loan, cutoff):
    """What installments due on or before cutoff still owe."""
    from loans.models.loan_application import BALANCE_REMAINING_EXPR
    rows = loan.repayment_schedule.filter(is_paid=False, due_date__lte=cutoff).annotate(left=BALANCE_REMAINING_EXPR)
    return max(_q(rows.aggregate(t=Sum("left"))["t"]), ZERO)


def _already_paid(guarantor, loan):
    from loans.models.guarantor_recovery import GuarantorRecovery
    return _q(GuarantorRecovery.objects.filter(guarantor=guarantor, loan=loan).aggregate(t=Sum("amount"))["t"])


def recover_loan(loan, *, cutoff, today, account_type=None):
    """
    Take what loan's installments due on or before cutoff still owe from its
    guarantors' accounts. Returns the GuarantorRecovery rows created.
    """
    from finance.services import reconciliation_service as recon
    from finance.services.member_accounts import account_for, label
    from finance.services.wallet_service import WalletService
    from loans.models.guarantor_recovery import GuarantorRecovery
    from loans.models.loan_application import LoanApplication
    from loans.models.loan_audit_log import LoanAuditLog
    from settings.utils import tenant_currency_code

    cur = tenant_currency_code()
    what = label(account_type)
    origin = "wallet_apply" if account_type is None else f"wallet_apply:{account_type.pk}"
    guarantors = (loan.guarantors.filter(is_active=True, member__isnull=False)
                  .exclude(member_id=loan.applicant_id).select_related("member").order_by("pk"))
    made = []
    for g in guarantors:
        with transaction.atomic():
            loan = LoanApplication.objects.select_for_update().select_related("applicant").get(pk=loan.pk)
            if loan.loan_status not in OPEN or loan.payment_complete:
                break
            due = _in_default(loan, cutoff)
            if due <= ZERO:
                break
            take = min(due, recon.wallet_available(g.member, account_type=account_type))
            if g.guaranteed_amount is not None:
                take = min(take, _q(g.guaranteed_amount) - _already_paid(g, loan))
            take = _q(take)
            if take <= ZERO:
                continue
            oldest = loan.repayment_schedule.filter(is_paid=False).order_by("due_date").values_list(
                "due_date", flat=True).first()
            days_late = (today - oldest).days if oldest else 0
            name = g.member.full_name
            wallet_entry = WalletService.debit_wallet(
                account=account_for(g.member, account_type), amount=take,
                description=f"Guarantor recovery — loan {loan.application_ref} ({loan.applicant.full_name})",
                reference=f"GUAR-{loan.pk}",
            )
            gl = recon._apply_to_loan(
                loan, take, payment_date=None, ledger_origin=origin,
                description=f"Paid by guarantor {name} from their {what} — {days_late} days overdue",
                reference=f"GUAR-{g.pk}", notify=False,
            )
            row = GuarantorRecovery.objects.create(
                loan=loan, guarantor=g, member=g.member, account_type=account_type, amount=take,
                wallet_entry=wallet_entry, ledger_entry=gl, days_late=days_late,
            )
            LoanAuditLog.record(
                loan=loan, event_type=LoanAuditLog.EventType.GUARANTOR_RECOVERY,
                description=f"{cur} {take:,.2f} taken from guarantor {name}'s {what}: "
                            f"installments {days_late} days overdue.",
                amount=take, performed_by="System",
                metadata={"guarantor_id": g.pk, "member_id": g.member_id, "recovery_id": row.pk,
                          "account_type_id": account_type.pk if account_type else None},
            )
            _notify_after_commit(row.pk)
            made.append(row)
            logger.info("[GuarantorRecovery] %s %s from guarantor %s → loan %s", cur, take, g.pk,
                        loan.application_ref)
    return made


def run_for_tenant(today=None):
    """Every open loan with an installment in default. Returns {"recovered": n, "amount": str, "failed": n}."""
    from loans.models.repayment_schedule import LoanRepaymentSchedule
    from loans.models.loan_application import LoanApplication
    from settings.utils import tenant_localdate

    fs = settings_on()
    if fs is None:
        return {}
    today = today or tenant_localdate()
    cutoff = today - timedelta(days=fs.guarantor_recovery_after_days)
    loan_ids = (LoanRepaymentSchedule.objects
                .filter(is_paid=False, due_date__lte=cutoff, loan__loan_status__in=OPEN,
                        loan__guarantors__is_active=True, loan__guarantors__member__isnull=False)
                .values_list("loan_id", flat=True).distinct())
    out = {"recovered": 0, "amount": ZERO, "failed": 0}
    for loan in LoanApplication.objects.filter(pk__in=list(loan_ids)).select_related("applicant"):
        try:
            rows = recover_loan(loan, cutoff=cutoff, today=today, account_type=fs.guarantor_recovery_account_type)
        except Exception:
            logger.exception("[GuarantorRecovery] failed for loan %s", loan.application_ref)
            out["failed"] += 1
            continue
        out["recovered"] += len(rows)
        out["amount"] += sum((r.amount for r in rows), ZERO)
    out["amount"] = str(out["amount"])
    return out


def _notify_after_commit(recovery_id):
    schema = connection.schema_name

    def send():
        from loans.tasks.guarantor_recovery import send_guarantor_recovery_notice_task
        send_guarantor_recovery_notice_task.delay(tenant_schema=schema, recovery_id=recovery_id)

    transaction.on_commit(send)
