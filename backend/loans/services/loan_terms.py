"""
Glue between a loan / loan product and the terms engine.

Two paths:
  - products on the ORIGINAL rules (repayment_cycle blank — every product
    created before flexible terms existed): interest and schedules come out
    exactly as they always did — the original interest functions are called
    unchanged, and the engine reproduces the original schedules to the cent
    (see loans/tests/test_terms_engine.py).
  - products on FLEXIBLE terms: rate period, interest method, cycle and term
    as configured on the product.
"""
from datetime import date

from loans.services import interest_calculator, terms_engine


def resolve_method(product) -> str:
    """The product's interest method; 'Organisation default' maps to Settings → Interest calculation method."""
    method = getattr(product, "interest_method", "default") or "default"
    if method != "default":
        return method
    from settings.models.financial_settings import FinancialSettings
    fs = FinancialSettings.objects.first()
    reducing = fs is not None and fs.interest_calculation_method == FinancialSettings.InterestCalculationMethod.REDUCING_BALANCE
    return "reducing_equal_principal" if reducing else "flat"


def loan_interest(loan) -> "Decimal":
    """Total interest (loan_yield) for the loan's principal and rate."""
    product = loan.terms_product()   # the loan's own term, if it has one
    method = resolve_method(product)
    if not product.uses_flexible_terms and method in ("flat", "reducing_equal_principal"):
        # Original formulas, called exactly as before.
        if method == "reducing_equal_principal":
            n = getattr(product, "installments", None) or 1
            return interest_calculator.reducing_balance_yield(loan.principal_amount, loan.interest_rate, n)
        return interest_calculator.simple_yield(loan.principal_amount, loan.interest_rate)
    # Flexible terms, or an original-rules product given one of the newer
    # methods: the interest is whatever the schedule charges.
    start = loan.disbursement_date.date() if loan.disbursement_date else date.today()
    return sum((r.interest for r in loan_schedule(loan, start, charge_interest=True)), terms_engine.ZERO)


def loan_schedule(loan, start, total=None, charge_interest=None):
    """The loan's installments, with fees placed where the product wants them (see _schedule)."""
    # Product charges repaid in the installments (e.g. KSh 30 a day) are
    # always spread evenly over them; only the other fees follow the
    # product's fee placement. Only where `total` includes them.
    from loans.services.product_charges import spread_amount
    product = loan.terms_product()
    spread = spread_amount(loan) if total is not None else terms_engine.ZERO
    # A registration fee repaid through this loan sits where Settings → Financial
    # says (first installment / spread), whatever the product's fee placement.
    reg, reg_placement = _registration_fee(loan) if total is not None else (terms_engine.ZERO, "")
    own_total = total - spread - reg if total is not None else None
    rows = _schedule(loan, start, total=own_total if (spread or reg) else total, charge_interest=charge_interest)
    placement = getattr(product, "fee_placement", "spread")
    # "upfront" only concerns the processing fee (kept out of the loan); any
    # other fee repaid in the installments is spread as usual.
    rows = terms_engine.place_fees(rows, "spread" if placement == "upfront" else placement, start)
    if spread:
        terms_engine.spread_fee(rows, spread, rounding=getattr(product, "installment_rounding", 0))
    if reg:
        targets = [r for r in rows if getattr(r, "row_type", "") != "fee"] or rows
        if reg_placement == "spread":
            terms_engine.spread_fee(targets, reg)
        else:
            targets[0].fee += reg
    return rows


def _registration_fee(loan):
    """(amount, placement) of the client's registration fee repaid in this loan's installments."""
    from decimal import Decimal
    for f in getattr(loan, "extra_fees", None) or []:
        if f.get("source") == "registration" and not f.get("deduct") and f.get("amount"):
            return Decimal(str(f["amount"])), f.get("placement") or "first"
    return terms_engine.ZERO, ""


def _schedule(loan, start, total=None, charge_interest=None):
    """
    The loan's installments from `start` (its disbursement date).
    total: amount to repay including fees folded into repayment
    (loan.total_repayment once approved); None = principal + interest.
    charge_interest: None = unless the interest was withheld from the payout
    (product deducts interest upfront) — then installments repay principal
    and any fees only.
    """
    product = loan.terms_product()   # the loan's own term, if it has one
    method = resolve_method(product)
    if charge_interest is None:
        charge_interest = not getattr(loan, "interest_withheld", 0)
    principal, rate = loan.principal_amount, (loan.interest_rate if charge_interest else 0)

    if not product.uses_flexible_terms:
        if product.loan_type == product.LoanType.BULLET:
            return terms_engine.lump_sum_schedule(
                principal=principal, rate=rate, rate_period="loan", method=method,
                start=start, due=product.calculate_due_date(start), total=total,
            )
        n = getattr(product, "installments", None) or 4   # original fallback
        days = getattr(product, "installment_frequency", None) or 7
        return terms_engine.build_schedule(
            principal=principal, rate=rate, rate_period="loan", method=method,
            dates=terms_engine.due_dates(start, n, cycle_days=days), cycle_days=days, total=total,
        )

    if product.is_lump_sum:
        _, term_months = product.term()
        return terms_engine.lump_sum_schedule(
            principal=principal, rate=rate, rate_period=product.interest_rate_period, method=method,
            start=start, due=product.calculate_due_date(start), total=total, term_months=term_months,
        )
    days, months = product.cycle()
    return terms_engine.build_schedule(
        principal=principal, rate=rate, rate_period=product.interest_rate_period, method=method,
        dates=terms_engine.due_dates(start, product.installments, cycle_days=days, cycle_months=months),
        cycle_days=days, cycle_months=months, total=total, rounding=product.installment_rounding,
    )
