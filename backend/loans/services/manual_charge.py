"""
Charging a penalty or a fee on a loan by hand (on top of per-product penalty rules).

The charge becomes a schedule row like any other — a penalty row (penalty_amount)
or a fee row (amount_due, all of it fee) — so the balance, payment allocation,
statements, waivers and the books treat it exactly like a rule-charged penalty
or a fee charged on the release date. Income is booked when it is paid, as
Penalty Income or Fee Income.
"""
from decimal import Decimal, InvalidOperation

from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Max

from loans.models import LoanAuditLog, LoanRepaymentSchedule
from loans.models.loan_application import LoanApplication

ZERO = Decimal("0.00")
KINDS = {"penalty": "Penalty", "fee": "Fee"}
CHARGEABLE = (LoanApplication.LoanStatus.DISBURSED, LoanApplication.LoanStatus.ACTIVE)


def charge(loan, *, kind, amount, reason, date=None, charged_by="", source="added by staff"):
    """Add a penalty or fee to an open loan. Returns the new schedule row. `source` names who/what charged it.
    The in duplum cap may cut the amount; a system charge with no room left returns None (staff get an error)."""
    from settings.utils import tenant_localdate

    if kind not in KINDS:
        raise ValidationError("Choose a penalty or a fee.")
    try:
        amount = Decimal(str(amount)).quantize(Decimal("0.01"))
    except (InvalidOperation, TypeError, ValueError):
        raise ValidationError("Enter the amount.")
    if amount <= 0:
        raise ValidationError("The amount must be more than zero.")
    reason = (reason or "").strip()
    if not reason:
        raise ValidationError("Give a reason; it is kept in the loan's history.")

    with transaction.atomic():
        loan = LoanApplication.objects.select_for_update().get(pk=loan.pk)
        if loan.loan_status not in CHARGEABLE:
            raise ValidationError("Penalties and fees can only be added to a disbursed, running loan.")

        # In duplum: cut the charge to the room left under the product's cap.
        from loans.services import in_duplum
        capped = in_duplum.allowed(loan, amount, date or tenant_localdate()).quantize(Decimal("0.01"))
        if capped <= 0:
            if source == "added by staff":
                from loans.services import charge_stop
                if charge_stop.stopped(loan, date or tenant_localdate()):
                    raise ValidationError(f"Nothing more can be added to this loan: {charge_stop.reason(loan)}.")
                raise ValidationError("This loan has reached its in duplum cap: no more interest, fees or "
                                      "penalties can be added.")
            return None
        if capped < amount:
            reason = f"{reason} (cut from {amount:,.2f} to the in duplum cap)"
            amount = capped

        # Fix the existing installments' principal/interest/fee split first, so
        # the new row can't be folded into it later.
        from finance.services.accounting_service import ensure_components
        ensure_components(loan)

        number = (loan.repayment_schedule.aggregate(n=Max("installment_number"))["n"] or 0) + 1
        is_penalty = kind == "penalty"
        row = LoanRepaymentSchedule.objects.create(
            loan=loan, installment_number=number, due_date=date or tenant_localdate(),
            amount_due=ZERO if is_penalty else amount,
            penalty_amount=amount if is_penalty else ZERO,
            principal_due=ZERO, interest_due=ZERO, fee_due=ZERO if is_penalty else amount,
            row_type=LoanRepaymentSchedule.RowType.PENALTY if is_penalty else LoanRepaymentSchedule.RowType.FEE,
            description=f"{KINDS[kind]} ({source}): {reason}"[:255],
        )
        if is_penalty:
            loan.loan_penalty = (loan.loan_penalty or ZERO) + amount
            loan.save(update_fields=["loan_penalty"])
        loan.recalculate_outstanding_balance()
        LoanAuditLog.record(
            loan=loan,
            event_type=LoanAuditLog.EventType.PENALTY_APPLIED if is_penalty else LoanAuditLog.EventType.FEE_CHARGED,
            description=(f"{KINDS[kind]} of {amount:,.2f} "
                         f"{'added by hand' if source == 'added by staff' else source} (dated {row.due_date}): {reason}"),
            amount=amount, performed_by=charged_by,
            metadata={"manual": source == "added by staff", "source": source, "kind": kind, "schedule_row": row.pk, "due_date": str(row.due_date)},
        )
    return row
