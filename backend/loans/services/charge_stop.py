"""
A loan that's too late stops growing (LoanProduct.stop_charges_after_days).

Once a loan is more than that many days late, nothing more is added to it:
no penalties (daily, product rules, at maturity, staff charges), no new interest
on the monthly rollover, no rollover and no extension. What it already owes stays.

Days late count from the oldest unpaid installment. A loan made by rollover
counts from the maturity of the first loan in its chain, so rolling a bad
loan over doesn't restart the clock.

in_duplum.room() asks stopped() first, so every charge that goes through the
cap stops here too; maturity_service, rollover_service and loan_extension ask
it directly.
"""
from settings.utils import days_past_due, tenant_localdate


def limit(loan):
    product = getattr(loan, "loan_product", None)
    days = getattr(product, "stop_charges_after_days", None) if product else None
    return int(days) if days else None


def _chain_root(loan):
    root, seen = loan, set()
    while root.rolled_over_from_id and root.pk not in seen:
        seen.add(root.pk)
        root = root.rolled_over_from
    return root


def late_since(loan, today=None):
    """The day this debt first fell due unpaid, or None while nothing is late."""
    today = today or tenant_localdate()
    dates = []
    oldest = (loan.repayment_schedule.filter(is_paid=False, row_type="installment", due_date__lt=today)
              .order_by("due_date").values_list("due_date", flat=True).first())
    if oldest:
        dates.append(oldest)
    root = _chain_root(loan)
    if root.pk != loan.pk:
        from loans.services.maturity_service import maturity_date
        first = maturity_date(root)
        if first and first < today:
            dates.append(first)
    return min(dates) if dates else None


def days_late(loan, today=None) -> int:
    today = today or tenant_localdate()
    since = late_since(loan, today)
    return days_past_due(since, today) if since else 0


def stopped(loan, today=None) -> bool:
    """True when the loan must not grow any more: zero-rated by a restructure, or past its product's limit."""
    if getattr(loan, "charges_frozen", False):
        return True
    days = limit(loan)
    if not days or not getattr(loan, "pk", None):
        return False
    return days_late(loan, today) > days


def reason(loan) -> str:
    if getattr(loan, "charges_frozen", False):
        return "it was zero-rated when restructured, so no more charges or rollovers are added"
    return f"it is more than {limit(loan)} days late, so no more charges or rollovers are added"
