"""
Charges configured on a loan product (LoanProduct.charges) that every loan on
that product carries — e.g. a "Risk sharing fee" of KSh 30 a day.

Stored on the product as
    [{"name", "type": "fixed"|"percent", "value", "frequency", "recovery", "minimum"?}]
  value      per period: an amount, or a % of principal
  minimum    optional floor on the charge's total for the loan — e.g. KSh 30 a
             day but at least 900, so a 14-day loan still pays 900
  frequency  once | installment | daily | weekly | monthly — how many times
             the value is charged over the loan's term
  for_others optional true: money collected for someone else (insurer, tracking
             company, NTSA…) — booked to Charges Collected for Others (2040), not Fee Income
  recovery   installment = added to what the client repays, spread evenly
             over the installments whatever the product's fee placement (KSh 30/day on a daily loan → every
             installment is 30 higher); deduct = taken off the payout (only
             on products that pay out net — elsewhere it's repaid instead)

When a loan is priced (LoanApplication._calculate_loan_details) each charge is
copied onto the loan's extra_fees with "source": "product" and "periods" (how
many times it's charged), so allocation, statements and the books treat it like
any other fee. Product entries are rebuilt from the product every time the loan
is priced. The officer can still set a different per-period value for one
loan (a discount, or 0 to waive it for this client): that entry carries
"override": true and is applied by name on every re-pricing; the product's own
value stays on the entry as "default_value", and the product minimum no longer
applies (the officer chose the figure).
"""
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

from django.utils import timezone

MAX_CHARGES = 10
CENT = Decimal("0.01")
SOURCE = "product"

FREQUENCIES = {
    "once":        "Once per loan",
    "installment": "Per installment",
    "daily":       "Per day",
    "weekly":      "Per week",
    "monthly":     "Per month",
}
RECOVERIES = {
    "installment": "In the installments",
    "deduct":      "Deducted from the payout",
}
# Charged over time — always spread over the installments, whatever the
# product's fee placement says for its processing fee.
RECURRING = ("installment", "daily", "weekly", "monthly")


def validate_product_charges(raw):
    """Clean the request value → list, or raise ValueError with a readable message."""
    if raw in (None, "", []):
        return []
    if not isinstance(raw, list):
        raise ValueError("Charges must be a list.")
    if len(raw) > MAX_CHARGES:
        raise ValueError(f"Add at most {MAX_CHARGES} charges.")
    out = []
    for i, c in enumerate(raw, start=1):
        if not isinstance(c, dict):
            raise ValueError(f"Charge {i} is not valid.")
        name = str(c.get("name") or "").strip()[:60]
        if not name:
            raise ValueError(f"Charge {i} needs a name.")
        kind = c.get("type") or "fixed"
        if kind not in ("fixed", "percent"):
            raise ValueError(f"{name}: choose an amount or a percentage.")
        try:
            value = Decimal(str(c.get("value"))).quantize(Decimal("0.001"), rounding=ROUND_HALF_UP)
        except (InvalidOperation, TypeError, ValueError):
            raise ValueError(f"{name}: enter the amount.")
        if value <= 0:
            raise ValueError(f"{name}: must be more than zero.")
        if kind == "percent" and value > 100:
            raise ValueError(f"{name}: a percentage can't be more than 100.")
        frequency = c.get("frequency") or "once"
        if frequency not in FREQUENCIES:
            raise ValueError(f"{name}: choose how often it's charged.")
        recovery = c.get("recovery") or "installment"
        if recovery not in RECOVERIES:
            raise ValueError(f"{name}: choose how it's recovered.")
        entry = {"name": name, "type": kind, "value": f"{value.normalize():f}",
                 "frequency": frequency, "recovery": recovery}
        if c.get("for_others"):
            entry["for_others"] = True
        if c.get("minimum") not in (None, ""):
            try:
                minimum = Decimal(str(c["minimum"])).quantize(CENT, rounding=ROUND_HALF_UP)
            except (InvalidOperation, TypeError, ValueError):
                raise ValueError(f"{name}: the minimum must be an amount.")
            if minimum < 0:
                raise ValueError(f"{name}: the minimum can't be negative.")
            if minimum:
                entry["minimum"] = f"{minimum.normalize():f}"
        out.append(entry)
    return out


def _round(x) -> int:
    return int(Decimal(x).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def periods(product, frequency) -> int:
    """How many times a charge of `frequency` falls in the term of `product` (the loan's terms_product())."""
    if frequency == "once":
        return 1
    if frequency == "installment":
        return 1 if product.is_lump_sum else max(int(product.installments or 1), 1)
    start = timezone.localdate()
    days = max((product.calculate_due_date(start) - start).days, 1)
    if frequency == "daily":
        return days
    if frequency == "weekly":
        return max(_round(Decimal(days) / 7), 1)
    # monthly: the term's own month count where it has one
    if product.uses_flexible_terms:
        term_days, term_months = product.term()
        if product.is_lump_sum and term_months:
            return term_months
        _, cycle_months = product.cycle()
        if cycle_months and not product.is_lump_sum:
            return cycle_months * max(int(product.installments or 1), 1)
    elif product.duration_unit == product.DurationUnit.CALENDAR_MONTH:
        return max(int(product.loan_duration or 1), 1)
    return max(_round(Decimal(days) / 30), 1)


def loan_entries(product, overrides=None):
    """
    The product's charges as extra_fees entries (unpriced — extra_fees.priced
    works out the amount). overrides: {name: value} set by the officer for this loan.
    """
    overrides = overrides or {}
    out = []
    for c in getattr(product, "charges", None) or []:
        entry = {
            "name":      c["name"],
            "type":      c.get("type") or "fixed",
            "value":     str(c["value"]),
            "deduct":    c.get("recovery") == "deduct",
            "source":    SOURCE,
            "frequency": c.get("frequency") or "once",
            "periods":   periods(product, c.get("frequency") or "once"),
            **({"minimum": str(c["minimum"])} if c.get("minimum") else {}),
            **({"for_others": True} if c.get("for_others") else {}),
        }
        if c["name"] in overrides:
            entry.pop("minimum", None)
            entry.update(value=str(overrides[c["name"]]), default_value=str(c["value"]), override=True)
        out.append(entry)
    return out


def with_product_charges(fees, product):
    """The loan's own charges plus the product's (any earlier product entries replaced, per-loan values kept)."""
    own = [f for f in (fees or []) if f.get("source") != SOURCE]
    overrides = {f["name"]: f.get("value") or "0" for f in (fees or [])
                 if f.get("source") == SOURCE and f.get("override") and f.get("name")}
    return own + loan_entries(product, overrides)


def spread_amount(loan) -> Decimal:
    """Product charges the client repays in the installments (not withheld at payout)."""
    total = Decimal("0.00")
    for f in getattr(loan, "extra_fees", None) or []:
        if f.get("source") == SOURCE and not f.get("deduct"):
            total += Decimal(str(f.get("amount") or 0))
    return total
