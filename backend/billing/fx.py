"""
What LendPoint's own billing looks like to a lender outside Kenya.

They are charged in USD on Paystack (the platform Paystack account is Kenyan:
it takes KES and USD only), but the Billing page shows their plan and invoices
in their own currency, converted at the rates below, with the USD amount the
card is charged beside it. Invoices stay in USD: nothing here changes what is
charged.

The rates are a fixed table, not a live feed: they only change what a lender
sees. Set BILLING_LOCAL_PER_USD in settings ({"NGN": 1600, …}) to override one.
"""
from decimal import Decimal

from django.conf import settings

# Units of each currency per 1 USD (approximate).
LOCAL_PER_USD = {
    # Africa
    "AOA": 920, "BIF": 2950, "BWP": 13.7, "CDF": 2850, "CVE": 101, "DJF": 178,
    "DZD": 133, "EGP": 49, "ERN": 15, "ETB": 135, "GHS": 12, "GMD": 72,
    "GNF": 8650, "KMF": 450, "LRD": 180, "LSL": 18, "LYD": 5.5, "MAD": 9.4,
    "MGA": 4500, "MRU": 40, "MUR": 46, "MWK": 1735, "MZN": 64, "NAD": 18,
    "NGN": 1500, "RWF": 1450, "SCR": 14, "SDG": 600, "SLE": 23, "SOS": 571,
    "SSP": 4500, "STN": 22, "SZL": 18, "TND": 3, "TZS": 2450, "UGX": 3600,
    "XAF": 600, "XOF": 600, "ZAR": 18, "ZMW": 23,
    # Europe
    "EUR": 0.92, "GBP": 0.79,
}


def local_per_usd(code):
    """Rate for `code`, or None when it isn't one we show (KES and USD never are)."""
    code = (code or "").upper()
    if code in ("", "KES", "USD"):
        return None
    rates = {**LOCAL_PER_USD, **getattr(settings, "BILLING_LOCAL_PER_USD", {})}
    rate = rates.get(code)
    return Decimal(str(rate)) if rate else None


def local_currency(client):
    """The workspace's own currency (its localization settings). Safe from any schema."""
    from django_tenants.utils import schema_context
    from settings.models.localization_settings import LocalizationSettings
    try:
        with schema_context(client.schema_name):
            loc = LocalizationSettings.objects.only("currency_code").first()
    except Exception:
        loc = None
    return ((loc.currency_code if loc else "") or "").upper()


def display_options(client, billing_currency):
    """{"display_currency", "display_rate"} for the Billing page — both None
    when the lender is shown what they're charged (Kenya, or no rate)."""
    code = local_currency(client) if billing_currency == "USD" else ""
    rate = local_per_usd(code)
    return {"display_currency": code if rate else None, "display_rate": str(rate) if rate else None}
