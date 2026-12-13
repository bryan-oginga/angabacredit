"""
Monthly rollover on the same loan (the at-maturity actions "cycle" and "cycle_carry").

How lenders such as Mint Mine run bullet loans: when a loan reaches its due date the client has the
grace period (the product's maturity_grace_days) to pay that period's interest. Then, once per period:

  - the principal still owed carries forward to the next due date (same loan, no new loan);
  - new interest is charged on that principal only: rate × principal (never interest on interest);
  - interest still unpaid stays owed, carried forward as interest;
  - "cycle" only: if any interest due by the due date is still unpaid after the grace period, one
    penalty is charged — the product's maturity_penalty_value, as a % of the principal still owed
    (basis "principal"), of the unpaid balance (basis "percent"), or a fixed amount — dated on the
    due date it belongs to. "cycle_carry" never charges the penalty.

A partial interest payment during the grace period still leaves interest unpaid, so the penalty
applies; the penalty is charged once per period at most, because each period runs once (the next
run waits for the new due date + grace).

Period length and rate: the loan's own cycle_days / cycle_rate when set (migrated loans); otherwise
one product term from the old due date, at the interest the loan charged for its first term
(loan_yield / principal).
"""
import calendar
from datetime import date, timedelta
from decimal import Decimal, ROUND_HALF_UP

from loans.models.loan_audit_log import LoanAuditLog
from loans.models.repayment_schedule import LoanRepaymentSchedule

CENT = Decimal("0.01")
ZERO = Decimal("0.00")
SYSTEM = "system (monthly rollover)"


def add_month(d: date) -> date:
    y, m = (d.year + 1, 1) if d.month == 12 else (d.year, d.month + 1)
    return date(y, m, min(d.day, calendar.monthrange(y, m)[1]))


def _unpaid(row):
    """What's still owed on a row, by component (payments settle penalty → fees → interest → principal)."""
    paid = Decimal(row.amount_paid or 0)
    out = {}
    for comp, value in (("penalty", row.penalty_amount), ("fees", row.fee_due),
                        ("interest", row.interest_due), ("principal", row.principal_due)):
        value = Decimal(value or 0)
        take = min(paid, value)
        out[comp] = value - take
        paid -= take
    return out


def period_rate(loan) -> Decimal:
    if loan.cycle_rate is not None:
        return Decimal(loan.cycle_rate)
    product_rate = getattr(loan.loan_product, "cycle_rate", None)
    if product_rate is not None:
        return Decimal(product_rate)
    if loan.imported_from:
        # Migrated loans: their own monthly rate. Their loan_yield holds years of accumulated
        # interest, so yield ÷ principal would be wildly high (e.g. 375% instead of 25%).
        return Decimal(loan.interest_rate or 0)
    if loan.principal_amount and loan.loan_yield:
        return (Decimal(loan.loan_yield) / Decimal(loan.principal_amount) * 100).quantize(Decimal("0.0001"))
    return Decimal(loan.interest_rate or 0)


def next_due(loan, due: date) -> date:
    if loan.cycle_days:
        return due + timedelta(days=int(loan.cycle_days))
    product_days = getattr(loan.loan_product, "cycle_days", None)
    if product_days:
        return due + timedelta(days=int(product_days))
    if loan.imported_from or getattr(loan.loan_product, "cycle_monthly", False):
        return add_month(due)
    return loan.calculate_due_date(due)


def roll(loan, today, *, penalty: bool) -> str:
    """One period for a locked, open loan. Returns what happened."""
    from finance.services.accounting_service import ensure_components
    from loans.services.manual_charge import charge

    ensure_components(loan)      # schedules made without a principal/interest split get one first
    due = loan.due_date
    rows = list(loan.repayment_schedule.order_by("due_date", "installment_number"))
    owed = {r.pk: _unpaid(r) for r in rows}
    principal = sum((o["principal"] for o in owed.values()), ZERO)
    interest_unpaid = sum((owed[r.pk]["interest"] for r in rows if r.due_date <= due), ZERO)
    if principal <= ZERO:
        return "no principal left to roll"

    notes = []
    # A daily penalty is charged by daily_penalties() instead of once here.
    if penalty and interest_unpaid > ZERO and not getattr(loan.loan_product, "maturity_penalty_daily", False):
        product = loan.loan_product
        value = Decimal(product.maturity_penalty_value or 0)
        if value > 0:
            basis = product.maturity_penalty_basis
            if basis == "fixed":
                amount, how = value, "fixed amount"
            else:
                base = principal if basis == "principal" else sum(
                    (sum(o.values(), ZERO) for o in owed.values()), ZERO)
                amount, how = base * value / 100, (f"{value:g}% of the principal" if basis == "principal"
                                                   else f"{value:g}% of the unpaid balance")
            amount = amount.quantize(CENT, rounding=ROUND_HALF_UP)
            if amount > 0:
                row = charge(loan, kind="penalty", amount=amount, date=due, charged_by=SYSTEM, source="at maturity",
                             reason=f"Interest of {interest_unpaid:,.2f} unpaid after the grace period ({how})")
                if row is not None:
                    notes.append(f"penalty {row.penalty_amount:,.2f}")
                else:
                    notes.append("no penalty (in duplum cap reached)")

    rate = period_rate(loan)
    interest = (principal * rate / 100).quantize(CENT, rounding=ROUND_HALF_UP)
    new_due = next_due(loan, due)
    # In duplum: the new period's interest stops at the room left under the cap.
    from loans.services import in_duplum
    full_interest = interest
    interest = in_duplum.allowed(loan, interest, new_due).quantize(CENT, rounding=ROUND_HALF_UP)
    if interest < full_interest:
        notes.append(f"interest cut from {full_interest:,.2f} to {interest:,.2f} by the in duplum cap")

    # Carry the principal forward: it leaves the old rows (their unpaid interest/penalty stay owed there).
    for r in rows:
        move = owed[r.pk]["principal"]
        if move > ZERO:
            r.principal_due = Decimal(r.principal_due) - move
            r.amount_due = Decimal(r.amount_due) - move
            if Decimal(r.amount_paid or 0) >= Decimal(r.amount_due) + Decimal(r.penalty_amount or 0):
                r.is_paid, r.paid_on = True, r.paid_on or today
            r.save(update_fields=["principal_due", "amount_due", "is_paid", "paid_on"])

    from django.db.models import Max
    last_no = loan.repayment_schedule.aggregate(n=Max("installment_number"))["n"] or 0   # after any penalty row
    LoanRepaymentSchedule.objects.create(
        loan=loan, installment_number=last_no + 1, due_date=new_due,
        principal_due=principal, interest_due=interest, fee_due=ZERO, amount_due=principal + interest,
        penalty_amount=ZERO, row_type=LoanRepaymentSchedule.RowType.INSTALLMENT,
        description=f"Rolled over: principal carried forward, interest {rate:g}% for {due:%d/%m}–{new_due:%d/%m/%Y}",
    )
    loan.due_date = new_due
    loan.loan_yield = Decimal(loan.loan_yield or 0) + interest
    loan.total_repayment = Decimal(loan.total_repayment or 0) + interest
    loan.maturity_actioned_on = None          # the next period runs at the new due date + grace
    loan.save(update_fields=["due_date", "loan_yield", "total_repayment", "maturity_actioned_on"])
    loan.recalculate_outstanding_balance()
    carried = f"; unpaid interest {interest_unpaid:,.2f} carried forward" if interest_unpaid > ZERO else ""
    LoanAuditLog.record(
        loan=loan, event_type=LoanAuditLog.EventType.ROLLED_OVER, performed_by=SYSTEM, amount=interest,
        description=(f"Rolled over on the same loan: principal {principal:,.2f} carried to {new_due:%d/%m/%Y} "
                     f"with interest {interest:,.2f} ({rate:g}%){carried}"
                     + (f"; {', '.join(notes)}" if notes else "") + "."),
        metadata={"cycle": True, "from_due": str(due), "to_due": str(new_due), "principal": str(principal),
                  "interest": str(interest), "interest_unpaid": str(interest_unpaid),
                  "penalty": any(n.startswith("penalty") for n in notes)},
    )
    return f"rolled to {new_due:%d/%m/%Y}" + (" with penalty" if any(n.startswith("penalty") for n in notes) else "")


def preview(loan) -> dict:
    """What the next period will do, without changing anything: for the loan page."""
    from loans.services import maturity_service
    rows = list(loan.repayment_schedule.order_by("due_date", "installment_number"))
    owed = {r.pk: _unpaid(r) for r in rows}
    due = loan.due_date
    principal = sum((o["principal"] for o in owed.values()), ZERO)
    interest_unpaid = sum((owed[r.pk]["interest"] for r in rows if due and r.due_date <= due), ZERO)
    rate = period_rate(loan)
    product = loan.loan_product
    value = Decimal(product.maturity_penalty_value or 0)
    basis = product.maturity_penalty_basis
    if value <= 0 or maturity_service.effective_action(loan) != "cycle":
        penalty = ZERO
    elif basis == "fixed":
        penalty = value
    elif basis == "principal":
        penalty = principal * value / 100
    else:
        penalty = sum((sum(o.values(), ZERO) for o in owed.values()), ZERO) * value / 100
    return {
        "due_date": due, "rolls_on": maturity_service.action_date(loan),
        "next_due_date": next_due(loan, due) if due else None,
        "principal": str(principal), "rate": str(rate),
        "interest_next": str((principal * rate / 100).quantize(CENT, rounding=ROUND_HALF_UP)),
        "interest_unpaid_now": str(interest_unpaid),
        "penalty_if_unpaid": str(penalty.quantize(CENT, rounding=ROUND_HALF_UP)),
        "cycle_rate": str(loan.cycle_rate) if loan.cycle_rate is not None else None,
        "cycle_days": loan.cycle_days,
        "penalty_daily": bool(getattr(product, "maturity_penalty_daily", False)),
        "penalty_rule": (f"{value:g}% of the principal" if basis == "principal" else
                         f"{value:g}% of the unpaid balance" if basis == "percent" else f"{value:,.2f} fixed")
        if value > 0 else "",
    }


def _penalty_for(loan, principal):
    product = loan.loan_product
    value = Decimal(product.maturity_penalty_value or 0)
    if value <= 0:
        return ZERO, ""
    basis = product.maturity_penalty_basis
    if basis == "fixed":
        return value.quantize(CENT, rounding=ROUND_HALF_UP), "fixed amount"
    if basis == "principal":
        return (principal * value / 100).quantize(CENT, rounding=ROUND_HALF_UP), f"{value:g}% of the principal"
    loan.recalculate_outstanding_balance()
    return ((Decimal(loan.outstanding_balance or 0) * value / 100).quantize(CENT, rounding=ROUND_HALF_UP),
            f"{value:g}% of the unpaid balance")


DAILY_SOURCE = "daily after grace"


def daily_penalty(loan, today) -> str | None:
    """
    One day's penalty for a "Roll into the next period (penalty)" loan whose product charges it
    daily: while an instalment's interest (or principal) is still unpaid after that instalment's
    grace, charge the product's penalty once for `today`. Stops once it is paid. Returns a note,
    or None when nothing was due today.
    """
    from loans.services.manual_charge import charge
    from loans.services.maturity_service import effective_action
    from settings.utils import counts_due_date

    product = loan.loan_product
    if not getattr(product, "maturity_penalty_daily", False) or effective_action(loan) != "cycle":
        return None
    from finance.services.accounting_service import ensure_components
    ensure_components(loan)
    from loans.services.maturity_service import grace_days
    grace = grace_days(loan)
    last_free_day = today - timedelta(days=grace + (0 if counts_due_date() else 1))
    rows = list(loan.repayment_schedule.filter(due_date__lte=last_free_day, is_paid=False))
    late = sum(((o := _unpaid(r))["interest"] + o["principal"] for r in rows), ZERO)
    if late <= ZERO:
        return None
    # Once a day: charge() writes the penalty row (and its own audit line) dated today.
    if loan.repayment_schedule.filter(row_type=LoanRepaymentSchedule.RowType.PENALTY, due_date=today,
                                      description__contains=DAILY_SOURCE).exists():
        return None
    principal = sum((_unpaid(r)["principal"] for r in loan.repayment_schedule.all()), ZERO)
    amount, how = _penalty_for(loan, principal)
    if amount <= ZERO:
        return None
    row = charge(loan, kind="penalty", amount=amount, date=today, charged_by=SYSTEM, source=DAILY_SOURCE,
                 reason=f"{late:,.2f} unpaid after the grace period ({how})")
    return "daily penalty" if row is not None else "daily penalty capped"

