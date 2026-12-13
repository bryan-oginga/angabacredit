# loans/services/topup_service.py
"""
Loan top-up: a new loan that clears the borrower's running loan and pays them
the difference in cash.

    new principal 50,000 (fees per the product as usual)
    old loan owes 18,000 (12,000 principal + 6,000 interest not yet due)
    cleared from the payout: 12,000 — the unpaid principal (default, "principal";
    the rest is waived), that plus arrears ("arrears"), or 18,000 ("full")
    borrower receives 50,000 − withheld fees − 12,000

The top-up is an ordinary application (topup_of = the running loan) and goes
through approval and disbursement like any other. The old loan stays open and
takes repayments until the payout lands; LoanApplication.disbursement_amount
takes its live balance off the payout, so money paid in meanwhile reaches the
borrower in cash. When the payout lands (GeneralLedgerService.record_disbursement
— every channel ends there) settle() closes the old loan and fixes topup_payoff.

Unlike a rollover (rollover_service), the borrower gets new money, and the
debt goes through approval.
"""
import logging
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db.models import Sum

ZERO = Decimal("0.00")
OPEN_STATUSES = ("Active", "Disbursed")
# What a top-up clears (LoanApplication.topup_payoff_mode).
PRINCIPAL, ARREARS, FULL = "principal", "arrears", "full"
MODES = (PRINCIPAL, ARREARS, FULL)

logger = logging.getLogger("loans.topup")


def _q(value) -> Decimal:
    return Decimal(str(value or 0)).quantize(Decimal("0.01"))


def old_balance(old_loan, mode=FULL) -> Decimal:
    """
    What a top-up must clear on the running loan now. FULL: everything it still
    owes (penalties and interest not yet due included). PRINCIPAL: its unpaid
    principal only. ARREARS: that plus the interest, fees and penalties of
    instalments already past due. What isn't cleared is waived. Saves nothing but the
    instalments' principal/interest split, if they had none yet.
    """
    from loans.models.loan_application import BALANCE_REMAINING_EXPR

    if old_loan is None or old_loan.loan_status not in OPEN_STATUSES:
        return ZERO
    if mode in (PRINCIPAL, ARREARS):
        return unpaid_principal(old_loan, with_arrears=mode == ARREARS)
    total = (old_loan.repayment_schedule.filter(is_paid=False)
             .annotate(bal=BALANCE_REMAINING_EXPR).aggregate(t=Sum("bal"))["t"])
    if total is None and not old_loan.repayment_schedule.exists():
        total = old_loan.outstanding_balance   # no schedule (unusual) — the stored balance
    return max(_q(total), ZERO)


def unpaid_principal(old_loan, with_arrears=False, today=None) -> Decimal:
    """Unpaid principal of every instalment (+ whatever else is unpaid on those already past due)."""
    from finance.services.accounting_service import ensure_components
    from loans.services.cycle_service import _unpaid
    from settings.utils import tenant_localdate

    today = today or tenant_localdate()
    ensure_components(old_loan)   # each instalment's principal / interest / fee split
    total = ZERO
    for row in old_loan.repayment_schedule.filter(is_paid=False):
        owed = _unpaid(row)
        total += owed["principal"]
        if with_arrears and row.due_date < today:
            total += owed["interest"] + owed["fees"] + owed["penalty"]
    return max(_q(total), ZERO)


def payoff_options(old_loan) -> dict:
    """The amounts a top-up of old_loan could clear today, for the top-up form."""
    return {m: str(old_balance(old_loan, m)) for m in MODES}


def payoff_for(loan) -> Decimal:
    """The old balance this top-up clears: fixed once paid out, else worked out live from the old loan."""
    if not loan.topup_of_id:
        return ZERO
    if loan.topup_payoff is not None:
        return _q(loan.topup_payoff)
    return old_balance(loan.topup_of, loan.topup_payoff_mode or PRINCIPAL)


def refinanced_rows(old_loan, today):
    """Ids of old_loan's unpaid instalments not yet due — refinanced, not collected (see retire_rows)."""
    return list(old_loan.repayment_schedule.filter(is_paid=False, due_date__gt=today).values_list("pk", flat=True))


def retire_rows(row_ids):
    """
    Instalments of a loan closed by a top-up or rollover that hadn't fallen due:
    the money moved to the new loan, so they now ask only for what was paid on
    them. Without this, due-vs-paid reports (Collection Rate, expected
    collections) would count them as due and unpaid in the months ahead.
    Call after the closing journal is posted — it reads their full amounts.
    """
    from django.db.models import F
    from loans.models.repayment_schedule import LoanRepaymentSchedule

    if not row_ids:
        return 0
    rows = LoanRepaymentSchedule.objects.filter(pk__in=row_ids)
    rows.filter(amount_paid=0).update(principal_due=ZERO, interest_due=ZERO, fee_due=ZERO)
    return rows.update(amount_due=F("amount_paid"), penalty_amount=ZERO)


def validate_application(old_loan, applicant, principal, created_by=None, mode=PRINCIPAL):
    """Raise ValidationError (field → message) unless old_loan can be topped up by this application."""
    from loans.models.loan_application import LoanApplication

    if created_by is not None and getattr(created_by, "role", None) == "member":
        raise ValidationError({"topup_of": "Top-ups are arranged by staff."})
    if old_loan.applicant_id != getattr(applicant, "pk", applicant):
        raise ValidationError({"topup_of": "That loan belongs to another client."})
    if old_loan.loan_status not in OPEN_STATUSES:
        raise ValidationError({"topup_of": f"Only a running loan can be topped up — "
                                           f"{old_loan.application_ref} is {old_loan.get_loan_status_display()}."})
    S = LoanApplication.LoanStatus
    pending = LoanApplication.objects.filter(
        topup_of=old_loan, loan_status__in=[S.PENDING, S.APPROVED, S.DISBURSING, S.DISBURSEMENT_FAILED],
    ).first()
    if pending is not None:
        raise ValidationError({"topup_of": f"{old_loan.application_ref} already has a top-up in progress "
                                           f"({pending.application_ref})."})
    if mode not in MODES:
        raise ValidationError({"topup_payoff_mode": "Choose principal, principal + arrears, or the full balance."})
    balance = old_balance(old_loan, mode)
    if principal is not None and _q(principal) <= balance:
        from settings.utils import tenant_currency_code as _cur
        raise ValidationError({"principal_amount": (
            f"A top-up must be more than the {_cur()} {balance:,.2f} it clears on {old_loan.application_ref}, "
            "so there is something to pay out.")})


def check_before_disbursement(loan):
    """Refuse a top-up payout that the old balance (plus withheld fees) would swallow."""
    if not loan.topup_of_id or loan.topup_payoff is not None:
        return
    if loan.disbursement_amount <= ZERO:
        from settings.utils import tenant_currency_code as _cur
        raise ValidationError(
            f"{loan.application_ref} tops up {loan.topup_of.application_ref}, which still owes "
            f"{_cur()} {payoff_for(loan):,.2f} — more than the {_cur()} {loan.base_disbursement_amount:,.2f} "
            "this loan pays out. Raise the amount or record the old loan's repayments first."
        )


def settle(loan, cash_out, performed_by=None):
    """
    The top-up's payout landed (cash_out actually sent): close the old loan and fix
    the payoff. Runs inside record_disbursement's transaction, before the
    disbursement is posted to the books (post_disbursement reads topup_payoff).
    Idempotent: a loan already settled is left alone. Returns the old loan's
    instalments not yet due, for retire_rows() after the posting.
    """
    from loans.models.loan_application import LoanApplication
    from loans.models.loan_audit_log import LoanAuditLog
    from settings.utils import tenant_currency_code as _cur, tenant_localdate

    if not loan.topup_of_id or loan.topup_payoff is not None:
        return []
    old = LoanApplication.objects.select_for_update().get(pk=loan.topup_of_id)
    # What was actually kept back from this payout — the old balance at the moment it was sent.
    payoff = max(_q(loan.base_disbursement_amount) - _q(cash_out), ZERO)
    mode = loan.topup_payoff_mode or PRINCIPAL
    still_owed = old_balance(old, mode)
    waived = max(old_balance(old, FULL) - payoff, ZERO) if mode != FULL else ZERO
    if abs(payoff - still_owed) < 1:
        payoff = still_owed   # B2C sends whole shillings — the cents are rounding, not a payment
    loan.topup_payoff = payoff
    loan.save(update_fields=["topup_payoff"])

    was_open = old.loan_status in OPEN_STATUSES
    future_rows = refinanced_rows(old, tenant_localdate()) if was_open else []
    if was_open:
        # Before the rows are marked paid — the posting reads the old loan's unpaid components.
        old.repayment_schedule.filter(is_paid=False).update(is_paid=True, paid_on=tenant_localdate())
        old.loan_status = LoanApplication.LoanStatus.CLOSED
        old.payment_complete = True
        old.is_overdue = False
        old.outstanding_balance = ZERO
        old.save(update_fields=["loan_status", "payment_complete", "is_overdue", "outstanding_balance"])

    note = ""
    if was_open and still_owed != payoff:
        # A repayment or penalty landed between sending the payout and its confirmation.
        note = (f" The old loan showed {_cur()} {still_owed:,.2f} owing when the payout was confirmed — "
                f"check its last transactions.")
        logger.warning("[TOPUP] %s cleared %s from %s but it owed %s at confirmation",
                       loan.application_ref, payoff, old.application_ref, still_owed)
    if was_open:
        LoanAuditLog.record(
            loan=old, event_type=LoanAuditLog.EventType.TOPPED_UP,
            description=(f"Closed by top-up {loan.application_ref}: {_cur()} {payoff:,.2f} cleared from its payout"
                         + (f"; {_cur()} {waived:,.2f} of interest and charges waived" if waived > 0 else "")
                         + f".{note}"),
            amount=payoff, performed_by=performed_by, metadata={"topup_ref": loan.application_ref},
        )
    LoanAuditLog.record(
        loan=loan, event_type=LoanAuditLog.EventType.TOPPED_UP,
        description=(f"Top-up of {old.application_ref}: {_cur()} {payoff:,.2f} cleared, "
                     f"{_cur()} {_q(cash_out):,.2f} paid to the borrower.{note}"),
        amount=payoff, performed_by=performed_by, metadata={"topup_of_ref": old.application_ref},
    )
    return future_rows   # for retire_rows, once the disbursement is posted
