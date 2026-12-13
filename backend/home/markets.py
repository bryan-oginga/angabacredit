"""Country / currency picker for the public site's pricing.

The header shows a flag; the pricing section shows the visitor's own currency.
On a first visit, lassets/js/country-pricing.js guesses the country from the
device's timezone (no IP lookup), saves it in the `lp_country` cookie and swaps
the prices in place. The flag menu lets visitors change it. Countries not listed
here get USD ("XX").

Only Kenya is billed in its own currency (M-Pesa, KES). Everyone else is billed
in USD at checkout (billing.mpesa.billing_currency), so the local figures below
are rounded guides to USD 39 / 62 / 78 and the page says so. Update them here if
exchange rates move a lot. Yearly = 10 x monthly, as in KES and USD.
"""

COOKIE_NAME = "lp_country"

# Server-rendered default when there's no cookie yet (no-JS visitors and search
# engines). The JS then switches to the detected country.
DEFAULT_COUNTRY = "KE"
FALLBACK_COUNTRY = "XX"

# code, name, currency, prefix, starter/month, professional/month, onboarding fee
_MARKETS = [
    ("KE", "Kenya", "KES", "KES ", 5_000, 8_000, 10_000),
    ("UG", "Uganda", "UGX", "UGX ", 145_000, 230_000, 290_000),
    ("TZ", "Tanzania", "TZS", "TZS ", 100_000, 160_000, 200_000),
    ("RW", "Rwanda", "RWF", "RWF ", 57_000, 90_000, 113_000),
    ("ET", "Ethiopia", "ETB", "ETB ", 6_000, 9_600, 12_000),
    ("NG", "Nigeria", "NGN", "NGN ", 60_000, 96_000, 121_000),
    ("GH", "Ghana", "GHS", "GHS ", 430, 680, 860),
    ("CM", "Cameroon", "XAF", "XAF ", 22_000, 35_000, 44_000),
    ("ZM", "Zambia", "ZMW", "ZMW ", 900, 1_430, 1_800),
    ("MW", "Malawi", "MWK", "MWK ", 68_000, 109_000, 137_000),
    ("ZA", "South Africa", "ZAR", "ZAR ", 690, 1_090, 1_370),
    ("BW", "Botswana", "BWP", "BWP ", 530, 840, 1_050),
    ("NA", "Namibia", "NAD", "NAD ", 690, 1_090, 1_370),
    ("GB", "United Kingdom", "GBP", "£", 29, 47, 59),
    ("IE", "Ireland", "EUR", "€", 34, 54, 68),
    ("DE", "Germany", "EUR", "€", 34, 54, 68),
    ("FR", "France", "EUR", "€", 34, 54, 68),
    ("NL", "Netherlands", "EUR", "€", 34, 54, 68),
    ("BE", "Belgium", "EUR", "€", 34, 54, 68),
    ("ES", "Spain", "EUR", "€", 34, 54, 68),
    ("IT", "Italy", "EUR", "€", 34, 54, 68),
    ("XX", "Other countries", "USD", "USD ", 39, 62, 78),
]

USD_STARTER, USD_PROFESSIONAL = 39, 62


def _build(code, name, currency, prefix, starter, pro, onboarding):
    def money(amount):
        return f"{prefix}{amount:,}"

    if currency in ("KES", "USD"):
        note = ""  # billed in exactly this currency
    else:
        note = (
            f"Prices in {currency} are a guide: you are billed in USD "
            f"(USD {USD_STARTER} or USD {USD_PROFESSIONAL} a month) at checkout."
        )
    return {
        "code": code,
        "name": name,
        "currency": currency,
        "flag": code.lower() if code != FALLBACK_COUNTRY else "",
        "starter_month": f"{money(starter)} / Month",
        "pro_month": f"{money(pro)} / Month",
        "starter_year": f"{money(starter * 10)} / Year",
        "pro_year": f"{money(pro * 10)} / Year",
        "onboarding": money(onboarding),
        "note": note,
    }


MARKETS = {row[0]: _build(*row) for row in _MARKETS}
MARKET_LIST = list(MARKETS.values())


def market_for(request):
    code = (request.COOKIES.get(COOKIE_NAME) or "").upper()
    return MARKETS.get(code) or MARKETS[DEFAULT_COUNTRY]


def market(request):
    """Context processor: the visitor's pricing market for public pages."""
    return {
        "lp_market": market_for(request),
        "lp_markets": MARKET_LIST,
        "lp_markets_data": MARKETS,
    }
