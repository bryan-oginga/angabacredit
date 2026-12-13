from django.db import models
import logging

logger = logging.getLogger(__name__)


# ── Country master table ──────────────────────────────────────────────────────
# Every African country, plus the European markets the public site prices in
# (home/markets.py). The organization picks its COUNTRY in Settings →
# Localization and everything else follows from it: currency + symbol on
# loans, statements and messages, phone dial code and length, timezone and
# number locale. Kenya is the default.
#
#   digits — digits after the dial code in a mobile number: one length, or
#            (min, max) where numbers vary or the numbering plan is changing.

def _c(name, currency, symbol, phone_code, timezone, language, digits=9):
    return {"name": name, "currency": currency, "symbol": symbol, "phone_code": phone_code,
            "timezone": timezone, "language": language, "digits": digits}


COUNTRIES = {
    "DZ": _c("Algeria",                  "DZD", "DA",     "+213", "Africa/Algiers",       "ar"),
    "AO": _c("Angola",                   "AOA", "Kz",     "+244", "Africa/Luanda",        "pt"),
    "BJ": _c("Benin",                    "XOF", "CFA",    "+229", "Africa/Porto-Novo",    "fr", (8, 10)),
    "BW": _c("Botswana",                 "BWP", "P",      "+267", "Africa/Gaborone",      "en", 8),
    "BF": _c("Burkina Faso",             "XOF", "CFA",    "+226", "Africa/Ouagadougou",   "fr", 8),
    "BI": _c("Burundi",                  "BIF", "FBu",    "+257", "Africa/Bujumbura",     "fr", 8),
    "CV": _c("Cabo Verde",               "CVE", "Esc",    "+238", "Atlantic/Cape_Verde",  "pt", 7),
    "CM": _c("Cameroon",                 "XAF", "FCFA",   "+237", "Africa/Douala",        "en"),
    "CF": _c("Central African Republic", "XAF", "FCFA",   "+236", "Africa/Bangui",        "fr", 8),
    "TD": _c("Chad",                     "XAF", "FCFA",   "+235", "Africa/Ndjamena",      "fr", 8),
    "KM": _c("Comoros",                  "KMF", "CF",     "+269", "Indian/Comoro",        "fr", 7),
    "CG": _c("Congo",                    "XAF", "FCFA",   "+242", "Africa/Brazzaville",   "fr"),
    "CD": _c("DR Congo",                 "CDF", "FC",     "+243", "Africa/Kinshasa",      "fr"),
    "CI": _c("Côte d'Ivoire",            "XOF", "CFA",    "+225", "Africa/Abidjan",       "fr", (8, 10)),
    "DJ": _c("Djibouti",                 "DJF", "Fdj",    "+253", "Africa/Djibouti",      "fr", 8),
    "EG": _c("Egypt",                    "EGP", "E£",     "+20",  "Africa/Cairo",         "ar", 10),
    "GQ": _c("Equatorial Guinea",        "XAF", "FCFA",   "+240", "Africa/Malabo",        "es"),
    "ER": _c("Eritrea",                  "ERN", "Nfk",    "+291", "Africa/Asmara",        "en", 7),
    "SZ": _c("Eswatini",                 "SZL", "E",      "+268", "Africa/Mbabane",       "en", 8),
    "ET": _c("Ethiopia",                 "ETB", "Br",     "+251", "Africa/Addis_Ababa",   "am"),
    "GA": _c("Gabon",                    "XAF", "FCFA",   "+241", "Africa/Libreville",    "fr", (7, 9)),
    "GM": _c("Gambia",                   "GMD", "D",      "+220", "Africa/Banjul",        "en", 7),
    "GH": _c("Ghana",                    "GHS", "GH₵",    "+233", "Africa/Accra",         "en"),
    "GN": _c("Guinea",                   "GNF", "FG",     "+224", "Africa/Conakry",       "fr"),
    "GW": _c("Guinea-Bissau",            "XOF", "CFA",    "+245", "Africa/Bissau",        "pt", (7, 9)),
    "KE": _c("Kenya",                    "KES", "KSh",    "+254", "Africa/Nairobi",       "en"),
    "LS": _c("Lesotho",                  "LSL", "M",      "+266", "Africa/Maseru",        "en", 8),
    "LR": _c("Liberia",                  "LRD", "L$",     "+231", "Africa/Monrovia",      "en", (7, 9)),
    "LY": _c("Libya",                    "LYD", "LD",     "+218", "Africa/Tripoli",       "ar"),
    "MG": _c("Madagascar",               "MGA", "Ar",     "+261", "Indian/Antananarivo",  "fr"),
    "MW": _c("Malawi",                   "MWK", "MK",     "+265", "Africa/Blantyre",      "en"),
    "ML": _c("Mali",                     "XOF", "CFA",    "+223", "Africa/Bamako",        "fr", 8),
    "MR": _c("Mauritania",               "MRU", "UM",     "+222", "Africa/Nouakchott",    "ar", 8),
    "MU": _c("Mauritius",                "MUR", "Rs",     "+230", "Indian/Mauritius",     "en", 8),
    "MA": _c("Morocco",                  "MAD", "DH",     "+212", "Africa/Casablanca",    "fr"),
    "MZ": _c("Mozambique",               "MZN", "MT",     "+258", "Africa/Maputo",        "pt"),
    "NA": _c("Namibia",                  "NAD", "N$",     "+264", "Africa/Windhoek",      "en"),
    "NE": _c("Niger",                    "XOF", "CFA",    "+227", "Africa/Niamey",        "fr", 8),
    "NG": _c("Nigeria",                  "NGN", "₦",      "+234", "Africa/Lagos",         "en", 10),
    "RW": _c("Rwanda",                   "RWF", "RF",     "+250", "Africa/Kigali",        "en"),
    "ST": _c("São Tomé and Príncipe",    "STN", "Db",     "+239", "Africa/Sao_Tome",      "pt", 7),
    "SN": _c("Senegal",                  "XOF", "CFA",    "+221", "Africa/Dakar",         "fr"),
    "SC": _c("Seychelles",               "SCR", "SR",     "+248", "Indian/Mahe",          "en", 7),
    "SL": _c("Sierra Leone",             "SLE", "Le",     "+232", "Africa/Freetown",      "en", 8),
    "SO": _c("Somalia",                  "SOS", "Sh.So.", "+252", "Africa/Mogadishu",     "en", (8, 9)),
    "ZA": _c("South Africa",             "ZAR", "R",      "+27",  "Africa/Johannesburg",  "en"),
    "SS": _c("South Sudan",              "SSP", "SSP",    "+211", "Africa/Juba",          "en"),
    "SD": _c("Sudan",                    "SDG", "SDG",    "+249", "Africa/Khartoum",      "ar"),
    "TZ": _c("Tanzania",                 "TZS", "TSh",    "+255", "Africa/Dar_es_Salaam", "en"),
    "TG": _c("Togo",                     "XOF", "CFA",    "+228", "Africa/Lome",          "fr", 8),
    "TN": _c("Tunisia",                  "TND", "DT",     "+216", "Africa/Tunis",         "fr", 8),
    "UG": _c("Uganda",                   "UGX", "USh",    "+256", "Africa/Kampala",       "en"),
    "ZM": _c("Zambia",                   "ZMW", "ZK",     "+260", "Africa/Lusaka",        "en"),
    # Lenders in Zimbabwe lend and collect in US dollars.
    "ZW": _c("Zimbabwe",                 "USD", "US$",    "+263", "Africa/Harare",        "en"),

    # Europe
    "BE": _c("Belgium",                  "EUR", "€",      "+32",  "Europe/Brussels",      "fr", (8, 9)),
    "FR": _c("France",                   "EUR", "€",      "+33",  "Europe/Paris",         "fr"),
    "DE": _c("Germany",                  "EUR", "€",      "+49",  "Europe/Berlin",        "de", (10, 11)),
    "IE": _c("Ireland",                  "EUR", "€",      "+353", "Europe/Dublin",        "en"),
    "IT": _c("Italy",                    "EUR", "€",      "+39",  "Europe/Rome",          "it", (9, 10)),
    "NL": _c("Netherlands",              "EUR", "€",      "+31",  "Europe/Amsterdam",     "nl"),
    "ES": _c("Spain",                    "EUR", "€",      "+34",  "Europe/Madrid",        "es"),
    "GB": _c("United Kingdom",           "GBP", "£",      "+44",  "Europe/London",        "en", 10),
}
for _iso, _m in COUNTRIES.items():
    _m["iso"] = _iso
    _m["locale"] = f"en-{_iso}"   # number/date formatting: English, local region
del _iso, _m

DEFAULT_COUNTRY = "KE"

# Which country a currency means when only a currency is given (older API
# clients, rows saved before countries existed). Shared currencies resolve to
# the country offered back then (XAF → Cameroon), else the largest user.
_CURRENCY_HOME = {"XAF": "CM", "XOF": "SN", "USD": "ZW", "EUR": "DE"}


def country_for_currency(currency_code):
    """ISO country code for a currency code, or None."""
    if currency_code in _CURRENCY_HOME:
        return _CURRENCY_HOME[currency_code]
    return next((iso for iso, m in COUNTRIES.items() if m["currency"] == currency_code), None)


def phone_lengths(dial_code):
    """Allowed national-number lengths for a dial code ("+256" or "256"), e.g. (9,) or (7, 8, 9)."""
    code = "+" + str(dial_code or "").lstrip("+")
    m = next((m for m in COUNTRIES.values() if m["phone_code"] == code), None)
    d = m["digits"] if m else 9
    return tuple(range(d[0], d[1] + 1)) if isinstance(d, tuple) else (d,)


# Digits after the dial code (the longest allowed), for older callers.
NATIONAL_DIGITS = {m["phone_code"]: phone_lengths(m["phone_code"])[-1] for m in COUNTRIES.values()}

# Languages an organization can record as its clients' main language.
LANGUAGES = {
    "en": "English",
    "fr": "French",
    "sw": "Swahili",
    "pt": "Portuguese",
    "ar": "Arabic",
    "es": "Spanish",
    "am": "Amharic",
    "rw": "Kinyarwanda",
    "de": "German",
    "nl": "Dutch",
    "it": "Italian",
}

COUNTRY_CHOICES       = sorted(((iso, m["name"]) for iso, m in COUNTRIES.items()), key=lambda c: c[1])
CURRENCY_CODE_CHOICES = sorted({(m["currency"], m["currency"]) for m in COUNTRIES.values()})
TIMEZONE_CHOICES      = sorted({(m["timezone"], m["timezone"]) for m in COUNTRIES.values()})
LANGUAGE_CHOICES      = list(LANGUAGES.items())


def country_for_phone(phone):
    """
    ISO country code for an E.164 number's dial code, or Kenya when the number
    is blank, local-format or from outside Africa. Gives a new workspace the
    owner's country instead of always starting on Kenya.
    """
    raw = str(phone or "").strip()
    digits = "".join(ch for ch in raw if ch.isdigit())
    if raw.startswith("+") or len(digits) > 10:
        for iso, m in sorted(COUNTRIES.items(), key=lambda kv: -len(kv[1]["phone_code"])):
            code = m["phone_code"].lstrip("+")
            if digits.startswith(code) and len(digits) - len(code) in phone_lengths(code):
                return iso
    return DEFAULT_COUNTRY


def localization_defaults(country_code):
    """Field values for a LocalizationSettings row in this country."""
    iso = country_code if country_code in COUNTRIES else DEFAULT_COUNTRY
    m = COUNTRIES[iso]
    return {
        "country_code":       iso,
        "currency_code":      m["currency"],
        "timezone":           m["timezone"],
        "phone_country_code": m["phone_code"],
        "locale":             m["locale"],
        "default_language":   m["language"],
    }


def countries_payload():
    """The country list as the settings form and the signup page show it."""
    return [
        {"iso": m["iso"], "name": m["name"], "currency": m["currency"], "symbol": m["symbol"],
         "phone_code": m["phone_code"], "timezone": m["timezone"], "language": m["language"]}
        for m in sorted(COUNTRIES.values(), key=lambda m: m["name"])
    ]


class LocalizationSettings(models.Model):
    """Regional, currency, and phone settings — one row per tenant (singleton)."""

    # The one setting an organization chooses; the fields below follow it.
    country_code = models.CharField(
        max_length=2,
        default=DEFAULT_COUNTRY,
        choices=COUNTRY_CHOICES,
    )
    currency_code = models.CharField(
        max_length=3,
        default="KES",
        choices=CURRENCY_CODE_CHOICES,
    )
    timezone = models.CharField(
        max_length=50,
        default="Africa/Nairobi",
        choices=TIMEZONE_CHOICES,
    )
    default_language = models.CharField(
        max_length=10,
        default="en",
        choices=LANGUAGE_CHOICES,
    )
    # Stored explicitly so an org can override if needed (e.g. multi-country)
    phone_country_code = models.CharField(
        max_length=5,
        default="+254",
        help_text="E.164 dial prefix e.g. +254",
    )
    locale = models.CharField(
        max_length=10,
        default="en-KE",
        help_text="IETF locale tag e.g. en-KE, en-UG — used for number/date formatting",
    )

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at  = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Localization Settings"
        verbose_name_plural = "Localization Settings"

    def __str__(self):
        return f"Localization — {self.currency_code}"

    # ── Derived helpers ───────────────────────────────────────────────────────

    @property
    def market(self):
        """This organization's country entry (name, currency, symbol, phone code…)."""
        iso = self.country_code if self.country_code in COUNTRIES else country_for_currency(self.currency_code)
        return COUNTRIES[iso or DEFAULT_COUNTRY]

    @property
    def country_name(self):
        return self.market["name"]

    @property
    def currency_symbol(self):
        m = self.market
        return m["symbol"] if m["currency"] == self.currency_code else self.currency_code

    def get_currency_symbol_display_value(self):
        """Legacy helper used by LocalizationMixin — returns the symbol string."""
        return self.currency_symbol

    def sync_from_country(self, keep=()):
        """
        Set currency, phone code, locale, timezone and language from the
        country. Fields named in `keep` (sent explicitly by the caller) are
        left as they are. Returns the names of the fields it changed.
        """
        changed = []
        for field, value in localization_defaults(self.country_code).items():
            if field == "country_code" or field in keep:
                continue
            if getattr(self, field) != value:
                setattr(self, field, value)
                changed.append(field)
        return changed
