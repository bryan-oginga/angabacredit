# loans/services/manual_repayment_service.py
import datetime
import logging
from decimal import Decimal

from django.db import transaction
from django.utils import timezone

from finance.services.general_ledger_service import GeneralLedgerService
from loans.models.loan_application import LoanApplication
from loans.models.loan_audit_log import LoanAuditLog
from loans.services.repayment_schedule_service import LoanScheduleService
from settings.utils import tenant_currency_code as _cur

logger = logging.getLogger("loans.manual_repayment")

REPAYABLE_STATUSES = {
    LoanApplication.LoanStatus.DISBURSED,
    LoanApplication.LoanStatus.ACTIVE,
    LoanApplication.LoanStatus.WRITTEN_OFF,   # recoveries on a written-off loan
}


class RepaymentNotAllowed(Exception):
    pass


class DuplicateRepayment(Exception):
    pass


def mpesa_code_required() -> bool:
    """Settings → Loan Rules → "M-Pesa code required"."""
    from settings.models.governance_settings import GovernanceSettings
    gov = GovernanceSettings.objects.only("require_mpesa_code").first()
    return bool(gov and gov.require_mpesa_code)


def reference_in_use(reference, payment_method="", exclude_pending_id=None):
    """
    Where this payment reference (M-Pesa receipt / bank ref) is already used in
    the organisation, as a message for staff — or None when it's free.

    A receipt pays once: checked against every ledger entry, every paybill
    payment received (applied or still unmatched), and repayments waiting for
    approval. Case-insensitive. Any method — a cash receipt number identifies a
    payment too; staff leave the reference blank when there isn't one.
    """
    from django.db.models import Q
    from finance.models.c2b_transactions import MpesaC2BTransaction
    from finance.models.general_ledger import GeneralLedger
    from loans.models.pending_repayment import PendingRepayment

    ref = (reference or "").strip()
    if not ref:
        return None
    cur = _cur()

    entry = (GeneralLedger.objects.filter(Q(reference__iexact=ref) | Q(mpesa_receipt__iexact=ref))
             .select_related("loan_application", "member__tenant_user").order_by("id").first())
    if entry is not None:
        who = entry.member.tenant_user.full_name if entry.member and entry.member.tenant_user else "a client"
        loan = f" on loan {entry.loan_application.application_ref}" if entry.loan_application else ""
        return (f"Reference {ref} already exists: {cur} {entry.amount:,.2f} from {who}{loan}, "
                f"recorded {timezone.localtime(entry.transaction_date):%d %b %Y}.")

    c2b = MpesaC2BTransaction.objects.filter(trans_id__iexact=ref).first()
    if c2b is not None:
        return (f"Reference {ref} already exists: M-Pesa payment of {cur} {c2b.trans_amount:,.2f} received through "
                f"the paybill. If it isn't on a loan yet, allocate it from Unmatched payments instead.")

    pending = (PendingRepayment.objects.filter(reference__iexact=ref, status=PendingRepayment.Status.PENDING)
               .exclude(pk=exclude_pending_id).select_related("loan").first())
    if pending is not None:
        return (f"Reference {ref} already exists: a {cur} {pending.amount:,.2f} repayment on loan "
                f"{pending.loan.application_ref} is waiting for approval.")
    return None


def record_manual_repayment(*, loan, amount, payment_date, payment_method, reference="", notes="",
                            performed_by="", reject_duplicate_reference=False, audit_metadata=None):
    """
    Allocate a repayment that arrived outside M-Pesa C2B/STK (cash, bank, or
    an M-Pesa receipt keyed in by hand, or posted by a partner over the API)
    to the loan's schedule, spill any excess to the client's other loans and
    wallet, and post it to the ledger. Returns the refreshed loan.

    reject_duplicate_reference: the partner API passes True so a retried
    request with the same reference can't post the same money twice.
    """
    amount = Decimal(str(amount))
    payment_dt = timezone.make_aware(datetime.datetime.combine(payment_date, datetime.time.min))

    with transaction.atomic():
        loan = LoanApplication.objects.select_for_update().get(pk=loan.pk)

        if loan.loan_status not in REPAYABLE_STATUSES:
            raise RepaymentNotAllowed(
                f"Cannot record repayment for a loan with status '{loan.loan_status}'. "
                f"Loan must be Disbursed or Active."
            )

        if reject_duplicate_reference and reference:
            # Staff entry, approvals and the partner API: a receipt pays once, org-wide.
            # (Group meetings, payroll check-off and collateral sales share one
            # reference across many loans on purpose, so they don't pass this flag.)
            used = reference_in_use(reference, payment_method)
            if used:
                raise DuplicateRepayment(used)

        # 1. Allocate payment to schedule rows (backdated to payment_date)
        overpayment = LoanScheduleService.allocate_payment(
            loan=loan,
            amount=amount,
            payment_date=payment_date,
        )

        description = (
            f"Manual repayment via {payment_method.upper()}"
            + (f" — {notes}" if notes else "")
        )

        # 1b. Spill-over: the rest goes to the client's other open loans
        # (if the organisation has it on), then to their wallet.
        from loans.services.repayment_allocation import spill_over
        spilled, overpayment = spill_over(
            loan, overpayment, description=description, ledger_origin="manual_repayment",
            payment_date=payment_date, transaction_date=payment_dt,
            transaction_type="MANUAL_REPAYMENT", reference=reference or None,
        )

        if overpayment > Decimal("0.00"):
            logger.info(
                "[ManualRepayment] Loan %s: overpayment of KES %s — crediting to wallet",
                loan.application_ref, overpayment,
            )
            try:
                from finance.services.wallet_service import WalletService
                from finance.models.member_wallet import MemberWalletAccount
                wallet_account = MemberWalletAccount.objects.filter(member=loan.applicant, account_type__isnull=True).first()
                if wallet_account:
                    WalletService.credit_wallet(
                        account=wallet_account,
                        amount=overpayment,
                        description=f"Loan overpayment credit — {loan.application_ref}",
                    )
                    logger.info(
                        "[ManualRepayment] KES %s overpayment credited to wallet for member %s",
                        overpayment, loan.applicant,
                    )
                else:
                    logger.warning(
                        "[ManualRepayment] No wallet account for member %s — overpayment KES %s not credited",
                        loan.applicant, overpayment,
                    )
            except Exception as exc:
                logger.exception("[ManualRepayment] Failed to credit overpayment to wallet: %s", exc)

        # 2. Record in general ledger (updates outstanding balance + completion status)
        GeneralLedgerService.record_repayment(
            member=loan.applicant,
            loan=loan,
            amount=amount - spilled,
            mpesa_receipt=None,
            description=description,
            transaction_date=payment_dt,
            transaction_type="MANUAL_REPAYMENT",
            ledger_origin="manual_repayment",
            reference=reference or loan.application_ref,
        )

        # 3. Audit log
        LoanAuditLog.record(
            loan=loan,
            event_type=LoanAuditLog.EventType.REPAYMENT,
            description=(
                f"Manual repayment of {_cur()} {amount} recorded. "
                f"Method: {payment_method.upper()} | "
                f"Reference: {reference or '—'} | "
                f"Payment date: {payment_date}"
                + (f" | Notes: {notes}" if notes else "")
            ),
            amount=amount,
            performed_by=performed_by,
            metadata={
                "payment_method": payment_method,
                "reference":      reference,
                "payment_date":   str(payment_date),
                "notes":          notes,
                **(audit_metadata or {}),
            },
        )

    loan.refresh_from_db()
    return loan
