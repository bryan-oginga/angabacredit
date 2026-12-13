"""
Custom charges added to one loan at application ("Additional charges" in the
Adjust Rates panel) — insurance, valuation, CRB check, anything the product's
processing and chattel fees don't cover.

Stored on LoanApplication.extra_fees as
    [{"name", "type": "fixed"|"percent", "value", "deduct", "amount"}]
where amount is worked out (percent = of principal) by _calculate_loan_details.
Entries with "source": "product" are the loan product's own charges, copied in
by loans.services.product_charges (they also carry "frequency" and "periods").
The officer can change a product charge for one loan — a lower rate, or 0 to
waive it for this client — by sending it back as
    {"source": "product", "name", "value", "override": true}
which with_product_charges applies by name (value is per period, in the
product's own unit: an amount or a % of principal).

Like the product's own fees, each one is either taken off the payout
("deduct", only on NET-payout products) or added to what the client repays —
never both. Repaid charges become part of the schedule's fee portion, so
allocation, statements and the books (Fee Income) treat them like any fee;
deducted ones are booked as fees withheld at disbursement.
"""
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

MAX_FEES = 10
CENT = Decimal("0.01")


def validate_extra_fees(raw):
    """Clean the request value → list, or raise ValueError with a readable message."""
    if raw in (None, "", []):
        return []
    if not isinstance(raw, list):
        raise ValueError("Additional charges must be a list.")
    if len(raw) > MAX_FEES:
        raise ValueError(f"Add at most {MAX_FEES} additional charges.")
    out = []
    for i, f in enumerate(raw, start=1):
        if not isinstance(f, dict):
            raise ValueError(f"Charge {i} is not valid.")
        if f.get("source") == "registration":
            # The client's registration fee is added from Settings when the loan
            # is priced (members.services.registration_fee); the officer can
            # only leave it off this loan.
            if f.get("skip"):
                out.append({"source": "registration", "skip": True})
            continue
        if f.get("source") == "product":
            # The product's own charges are re-added from the product when
            # priced; only an officer's per-loan value for one is kept.
            if f.get("override"):
                out.append(_product_override(f, i))
            continue
        name = str(f.get("name") or "").strip()[:60]
        if not name:
            raise ValueError(f"Charge {i} needs a name.")
        kind = f.get("type") or "fixed"
        if kind not in ("fixed", "percent"):
            raise ValueError(f"{name}: choose an amount or a percentage.")
        try:
            value = Decimal(str(f.get("value"))).quantize(CENT, rounding=ROUND_HALF_UP)
        except (InvalidOperation, TypeError, ValueError):
            raise ValueError(f"{name}: enter the amount.")
        if value <= 0:
            raise ValueError(f"{name}: must be more than zero.")
        if kind == "percent" and value > 100:
            raise ValueError(f"{name}: a percentage can't be more than 100.")
        entry = {"name": name, "type": kind, "value": str(value), "deduct": bool(f.get("deduct"))}
        if f.get("for_others"):
            entry["for_others"] = True   # collected for someone else: not income (see accounting_service)
        out.append(entry)
    return out


def _product_override(f, i):
    name = str(f.get("name") or "").strip()[:60]
    if not name:
        raise ValueError(f"Charge {i} needs a name.")
    try:
        value = Decimal(str(f.get("value") if f.get("value") not in (None, "") else "0")).quantize(
            Decimal("0.001"), rounding=ROUND_HALF_UP)
    except (InvalidOperation, TypeError, ValueError):
        raise ValueError(f"{name}: enter the amount (0 to waive it).")
    if value < 0:
        raise ValueError(f"{name}: can't be negative.")
    if f.get("type") == "percent" and value > 100:
        raise ValueError(f"{name}: a percentage can't be more than 100.")
    return {"source": "product", "name": name, "value": f"{value.normalize():f}", "override": True}


def priced(fees, principal, can_deduct):
    """
    fees with their amount worked out and "deduct" settled (only NET products
    can take a charge off the payout). → (fees, withheld_total, repaid_total)
    """
    principal = Decimal(str(principal or 0))
    withheld = repaid = Decimal("0.00")
    out = []
    for f in fees or []:
        if f.get("skip"):
            out.append(f)   # registration fee left off this loan — a marker, not a charge
            continue
        value = Decimal(str(f.get("value") or 0))
        amount = value if f.get("type") != "percent" else principal * value / 100
        amount *= int(f.get("periods") or 1)   # product charges: per day / week / installment…
        if f.get("minimum"):                    # product charges: e.g. at least 900 whatever the term
            amount = max(amount, Decimal(str(f["minimum"])))
        amount = amount.quantize(CENT, rounding=ROUND_HALF_UP)
        deduct = bool(f.get("deduct")) and can_deduct
        if deduct:
            withheld += amount
        else:
            repaid += amount
        out.append({**f, "deduct": deduct, "amount": str(amount)})
    return out, withheld, repaid
