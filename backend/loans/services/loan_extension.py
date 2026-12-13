"""
Extend a loan's term on request (Loandisk's "extend"): a 15-day loan at 15% becomes a 30-day loan
at 30%. The disbursement date stays; the due date moves to disbursement + the new term and the
interest becomes principal x the new rate. Payments already made stay applied.

Only for a running loan whose remaining money is one instalment (lump sum) that hasn't been rolled
over: extending a multi-instalment or already-rolled loan would rewrite its history.
"""
from datetime import timedelta
from decimal import ROUND_HALF_UP, Decimal

from django.core.exceptions import ValidationError
from django.db import transaction

from loans.models.loan_application import LoanApplication
from loans.models.loan_audit_log import LoanAuditLog
from loans.models.loan_product import LoanProduct
from loans.models.repayment_schedule import LoanRepaymentSchedule

CENT = Decimal("0.01")


def _local(dt):
    from settings.utils import tenant_localdate
    return tenant_localdate(dt) if hasattr(dt, "tzinfo") else dt


def preview(loan, days, rate):
    """{due_date, interest, total} the extension would give, without saving."""
    if not loan.disbursement_date:
        raise ValidationError("The loan has no disbursement date.")
    days, rate = int(days), Decimal(str(rate))
    if days <= 0 or rate < 0:
        raise ValidationError("Give the new term in days and the rate for it.")
    due = _local(loan.disbursement_date) + timedelta(days=LoanProduct._day_count(days, 0))
    principal = Decimal(loan.principal_amount or 0)
    interest = (principal * rate / 100).quantize(CENT, rounding=ROUND_HALF_UP)
    return {"due_date": due, "interest": interest, "total": principal + interest, "days": days, "rate": rate}


def extend(loan, *, days, rate, performed_by=""):
    with transaction.atomic():
        loan = LoanApplication.objects.select_for_update().get(pk=loan.pk)
        if loan.loan_status not in (LoanApplication.LoanStatus.ACTIVE, LoanApplication.LoanStatus.DISBURSED):
            raise ValidationError("Only a running loan can be extended.")
        from loans.services import charge_stop
        if charge_stop.stopped(loan):
            raise ValidationError(f"This loan can't be extended: {charge_stop.reason(loan)}.")
        rows = list(loan.repayment_schedule.filter(row_type=LoanRepaymentSchedule.RowType.INSTALLMENT))
        if len(rows) != 1:
            raise ValidationError("Only a one-payment loan can be extended this way.")
        if loan.repayment_schedule.filter(description__startswith="Rolled over").exists():
            raise ValidationError("This loan has already rolled over; extend it from its rollover settings instead.")
        p = preview(loan, days, rate)
        row = rows[0]
        if p["due_date"] <= row.due_date:
            raise ValidationError(f"The new due date ({p['due_date']:%d/%m/%Y}) must be after the current one.")
        before = (loan.due_date, loan.interest_rate, row.interest_due, loan.outstanding_balance)

        principal = Decimal(row.principal_due if row.principal_due is not None else loan.principal_amount)
        row.interest_due = p["interest"]
        row.principal_due = principal
        row.amount_due = principal + p["interest"] + Decimal(row.fee_due or 0)
        row.due_date = p["due_date"]
        row.is_paid = Decimal(row.amount_paid or 0) >= row.amount_due + Decimal(row.penalty_amount or 0)
        row.save(update_fields=["interest_due", "principal_due", "amount_due", "due_date", "is_paid"])

        loan.due_date = p["due_date"]
        loan.interest_rate = p["rate"]
        loan.loan_yield = p["interest"]
        loan.total_repayment = principal + p["interest"]
        loan.is_overdue = False
        loan.maturity_actioned_on = None
        loan.save(update_fields=["due_date", "interest_rate", "loan_yield", "total_repayment", "is_overdue",
                                 "maturity_actioned_on"])
        loan.recalculate_outstanding_balance()
        loan.refresh_from_db()
        LoanAuditLog.record(
            loan=loan, event_type=LoanAuditLog.EventType.STATUS_CHANGED, performed_by=performed_by,
            amount=p["interest"],
            description=(f"Term extended to {p['days']} days at {p['rate']:g}%: due {before[0]:%d/%m/%Y} → "
                         f"{p['due_date']:%d/%m/%Y}, interest {before[2]} → {p['interest']}, "
                         f"outstanding {before[3]} → {loan.outstanding_balance}."),
            metadata={"extension": {"days": p["days"], "rate": str(p["rate"])}},
        )
    return loan
