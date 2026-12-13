"""
The in duplum rule: a cap on the interest, fees and penalties a loan can build up.

Set per product (LoanProduct.in_duplum):

  statutory  Kenya Banking Act s.44A. Once a loan is non-performing (its oldest
             unpaid installment is past the first non-performing band in
             Settings > Governance, 91 days by CBK/PG/04), the interest, fees
             and penalties that fall due from that day on can't exceed the
             principal owed on that day. What was owed before is untouched.
             The day and that principal are snapshotted on the loan
             (in_duplum_npl_on / in_duplum_principal); a loan that catches up
             leaves the cap, and starts a new one if it goes bad again.
             A loan found non-performing after the fact is snapshotted with
             today's principal, which can only be lower, so the cap errs safe.

  strict     All interest, fees and penalties over the loan's whole life, those
             taken off the payout included, never exceed the principal lent.

  off        No cap.

Everything that adds to a loan after it's issued asks allowed() first:
the daily 5% penalty (penalty_service), product penalty rules (penalty_rules),
maturity and staff charges (manual_charge), and each month of interest on the
monthly rollover (cycle_service). A charge is cut to the room left, or skipped.
Interest already in the schedule when the loan went bad isn't removed; status()
reports any excess so staff can waive it.
"""
from datetime import timedelta
from decimal import Decimal

from django.db.models import Sum

ZERO = Decimal("0.00")
CENT = Decimal("0.01")
DEFAULT_NPL_DAYS = 91


def applies() -> bool:
    """In duplum is Kenyan law (Banking Act s.44A): it only applies to Kenyan
    workspaces. Elsewhere every product reads as "off", whatever it stores."""
    from settings.models.localization_settings import DEFAULT_COUNTRY, LocalizationSettings
    try:
        code = LocalizationSettings.objects.values_list("country_code", flat=True).first()
    except Exception:
        code = None
    return (code or DEFAULT_COUNTRY) == "KE"


def mode(loan) -> str:
    product = getattr(loan, "loan_product", None)
    if not product or not applies():
        return "off"
    return getattr(product, "in_duplum", "") or "off"


def _npl_days() -> int:
    try:
        from loans.services.loan_classification import get_bands
        first = next((b for b in get_bands() if b.non_performing), None)
        return first.from_days if first else DEFAULT_NPL_DAYS
    except Exception:
        return DEFAULT_NPL_DAYS


def _rows(loan):
    return loan.repayment_schedule.all()


def _charges(qs) -> Decimal:
    t = qs.aggregate(i=Sum("interest_due"), f=Sum("fee_due"), p=Sum("penalty_amount"))
    return sum((Decimal(t[k] or 0) for k in ("i", "f", "p")), ZERO)


def _principal_owed(loan) -> Decimal:
    """Principal still unpaid. Payments settle penalty, fees, then interest, then principal."""
    owed = ZERO
    for r in _rows(loan).filter(is_paid=False):
        paid = Decimal(r.amount_paid or 0)
        before = Decimal(r.penalty_amount or 0) + Decimal(r.fee_due or 0) + Decimal(r.interest_due or 0)
        owed += max(Decimal(r.principal_due or 0) - max(paid - before, ZERO), ZERO)
    return owed.quantize(CENT)


def _npl_start(loan, today):
    """The day the loan became non-performing, or None while it's performing."""
    oldest = (_rows(loan).filter(is_paid=False, row_type="installment")
              .order_by("due_date").values_list("due_date", flat=True).first())
    if oldest is None:
        return None
    start = oldest + timedelta(days=_npl_days())
    return start if start <= today else None


def _statutory(loan, today):
    """(cap, used, since) for a non-performing loan, else None. Keeps the snapshot on the loan current."""
    start = _npl_start(loan, today)
    if start is None:
        if loan.in_duplum_npl_on is not None:
            loan.in_duplum_npl_on, loan.in_duplum_principal = None, None
            loan.save(update_fields=["in_duplum_npl_on", "in_duplum_principal"])
        return None
    if loan.in_duplum_npl_on is None:
        loan.in_duplum_npl_on, loan.in_duplum_principal = start, _principal_owed(loan)
        loan.save(update_fields=["in_duplum_npl_on", "in_duplum_principal"])
    since = loan.in_duplum_npl_on
    used = _charges(_rows(loan).filter(due_date__gte=since))
    return Decimal(loan.in_duplum_principal or 0), used, since


def _strict(loan):
    principal = Decimal(loan.principal_amount or 0)
    withheld = ZERO
    net = Decimal(loan.net_disbursement or 0)
    if net > 0:
        withheld = max(principal - net, ZERO)        # fees/interest taken off the payout
    return principal, _charges(_rows(loan)) + withheld, None


def _measure(loan, today):
    m = mode(loan)
    if m in ("statutory", "strict"):
        # Installments only carry their principal/interest/fee split once it's been stored.
        from finance.services.accounting_service import ensure_components
        ensure_components(loan)
    if m == "statutory":
        return _statutory(loan, today)
    if m == "strict":
        return _strict(loan)
    return None


def room(loan, today):
    """What can still be added under the cap, or None when there's no cap right now."""
    # Past the product's "stop charges after N days late": nothing more, whatever the cap.
    from loans.services import charge_stop
    if charge_stop.stopped(loan, today):
        return ZERO
    got = _measure(loan, today)
    if got is None:
        return None
    cap, used, _ = got
    return max(cap - used, ZERO).quantize(CENT)


def allowed(loan, amount, today) -> Decimal:
    """The part of `amount` the cap lets through (the whole amount when there's no cap)."""
    amount = Decimal(amount)
    r = room(loan, today)
    return amount if r is None else min(amount, r)


def status(loan, today=None) -> dict:
    """For the loan page: the mode and, while a cap applies, how much of it is used."""
    from settings.utils import tenant_localdate
    m = mode(loan)
    out = {"mode": m, "active": False}
    if m == "off":
        return out
    got = _measure(loan, today or tenant_localdate())
    if got is None:
        return out
    cap, used, since = got
    out.update(active=True, cap=str(cap.quantize(CENT)), used=str(used.quantize(CENT)),
               room=str(max(cap - used, ZERO).quantize(CENT)),
               over_by=str(max(used - cap, ZERO).quantize(CENT)),
               since=str(since) if since else None)
    return out
