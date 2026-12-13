"""LoanProduct.collateral_cap: a loan can't be approved for more than its collateral allows."""
from decimal import Decimal

from django.core.exceptions import ValidationError

from settings.utils import tenant_currency_code as _cur


def lending_limit(loan):
    """The most to lend against the loan's collateral: value x the type's lending % (all of it if none is set)."""
    from loans.models import CollateralType, LoanCollateral
    pcts = CollateralType.percentages()
    C = LoanCollateral.Custody
    total = Decimal(0)
    for item in loan.collateral.filter(custody__in=[C.WITH_BORROWER, C.HELD]):
        pct = pcts.get(item.type, (None, None))[1]
        total += (item.valuation or Decimal(0)) * (Decimal(100) if pct is None else pct) / 100
    return total.quantize(Decimal("0.01"))


def check(loan):
    product = loan.loan_product
    if not (product.collateral_cap and product.collateral_type):
        return
    limit = lending_limit(loan)
    if loan.principal_amount > limit:
        raise ValidationError(
            f"{product.name} is capped by its collateral. This loan's collateral allows up to {_cur()} {limit:,.0f}, "
            f"but {_cur()} {loan.principal_amount:,.0f} was requested. Add or revalue the collateral, or lower the amount.")
