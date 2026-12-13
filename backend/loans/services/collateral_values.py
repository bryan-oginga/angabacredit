"""
Figures worked out from a collateral item's second-hand value (LoanCollateral.valuation)
and its type's percentages (loans.CollateralType.forced_sale_pct / lending_pct):

- forced-sale value: what staff entered, else valuation x forced_sale_pct (e.g. 30%);
- lending limit: valuation x lending_pct (e.g. 60%) — the most to lend against the item.
"""
from decimal import ROUND_HALF_UP, Decimal

CENT = Decimal("0.01")


def _pct(value, pct):
    if value in (None, "") or pct in (None, ""):
        return None
    return (Decimal(value) * Decimal(pct) / 100).quantize(CENT, ROUND_HALF_UP)


def figures(item, percentages):
    """percentages: CollateralType.percentages() → {key: (forced_sale_pct, lending_pct)}."""
    forced_pct, lending_pct = percentages.get(item.type, (None, None))
    entered = item.forced_sale_value
    as_str = lambda v: None if v is None else str(v)    # money as strings, like the rest of the API
    return {
        "forced_sale_pct": as_str(forced_pct),
        "lending_pct": as_str(lending_pct),
        "forced_sale_estimate": as_str(entered if entered is not None else _pct(item.valuation, forced_pct)),
        "forced_sale_is_estimate": entered is None and forced_pct is not None and item.valuation is not None,
        "lending_limit": as_str(_pct(item.valuation, lending_pct)),
    }


class CollateralFiguresMixin:
    """Adds `figures` to a LoanCollateral serializer; type percentages are read once per serializer."""

    def _percentages(self):
        root = self.root if hasattr(self, "root") else self
        cache = getattr(root, "_collateral_pcts", None)
        if cache is None:
            from loans.models import CollateralType
            cache = CollateralType.percentages()
            root._collateral_pcts = cache
        return cache

    def get_figures(self, obj):
        return figures(obj, self._percentages())
