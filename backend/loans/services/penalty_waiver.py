"""
Waiving penalties on a loan.

A penalty sits on a schedule row's penalty_amount: either its own row (row_type
"penalty", amount_due 0 — product penalty rules and migrated penalties) or on
an installment (the original one-time 5%). Payments clear the penalty first,
so the paid part of a row's penalty is min(amount_paid, penalty_amount); only
the rest can be waived. The row keeps its penalty_key, so the daily run never
charges the same penalty again.

Books are cash-basis (penalty income is posted when collected), so a waiver
of an unpaid penalty needs no journal entry.
"""
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db import transaction

from loans.models import LoanApplication, LoanAuditLog, LoanRepaymentSchedule

ZERO = Decimal("0.00")


def unpaid_penalty(row) -> Decimal:
    penalty = row.penalty_amount or ZERO
    return max(penalty - min(row.amount_paid or ZERO, penalty), ZERO)


def penalties(loan):
    """Every schedule row carrying a penalty, with what's paid and what's still owed."""
    rows = loan.repayment_schedule.filter(penalty_amount__gt=0).order_by("due_date", "installment_number")
    return [{
        "id": r.pk, "due_date": r.due_date, "row_type": r.row_type,
        "description": r.description or (f"Penalty on installment {r.installment_number}"
                                         if r.row_type == LoanRepaymentSchedule.RowType.INSTALLMENT else "Penalty"),
        "penalty": r.penalty_amount, "paid": r.penalty_amount - unpaid_penalty(r), "unpaid": unpaid_penalty(r),
    } for r in rows]


def waive(loan, *, row_ids=None, reason, waived_by, stop_future=False):
    """
    Waive the unpaid penalty on the given rows (None = every row). Optionally
    stop the daily run charging this loan any more penalties. Returns the total waived.
    """
    reason = (reason or "").strip()
    if not reason:
        raise ValidationError("Give a reason for the waiver.")

    with transaction.atomic():
        loan = LoanApplication.objects.select_for_update().get(pk=loan.pk)
        rows = loan.repayment_schedule.select_for_update().filter(penalty_amount__gt=0)
        if row_ids is not None:
            rows = rows.filter(pk__in=row_ids)
        total, waived_rows = ZERO, []
        for row in rows:
            amount = unpaid_penalty(row)
            if amount <= 0:
                continue
            row.penalty_amount -= amount
            row.is_paid = row.balance_remaining <= 0
            row.save(update_fields=["penalty_amount", "is_paid"])
            total += amount
            waived_rows.append({"row": row.pk, "due_date": str(row.due_date), "amount": str(amount)})

        if total <= 0 and not (stop_future and not loan.penalty_waived):
            raise ValidationError("There are no unpaid penalties to waive.")

        if total > 0:
            loan.loan_penalty = max((loan.loan_penalty or ZERO) - total, ZERO)
            loan.save(update_fields=["loan_penalty"])
        if stop_future and not loan.penalty_waived:
            loan.penalty_waived = True
            loan.save(update_fields=["penalty_waived"])
        loan.recalculate_outstanding_balance()
        loan.update_completion_status()

        parts = []
        if total > 0:
            parts.append(f"Waived {total:,.2f} in penalties")
        if stop_future:
            parts.append("no further penalties will be charged")
        LoanAuditLog.record(
            loan=loan, event_type=LoanAuditLog.EventType.PENALTY_WAIVED,
            description=f"{'; '.join(parts).capitalize()}. Reason: {reason}",
            amount=total or None, performed_by=waived_by,
            metadata={"rows": waived_rows, "stop_future": bool(stop_future), "reason": reason},
        )
    return total
