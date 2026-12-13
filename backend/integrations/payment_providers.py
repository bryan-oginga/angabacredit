"""
Mobile money and other payment channels a lender can collect repayments on,
by country. A lender adds the ones it uses (integrations.PaymentProvider) with
its own merchant code / till / paybill / number; the primary one is quoted in
client messages ("Please pay via MTN MoMo merchant code 123456").

These are payment instructions only: LendPoint has no API connection to these
providers yet, so payments on them are recorded by staff or uploaded from a
statement. M-Pesa (Kenya) and bank feeds have their own live integrations
on their own cards; Kopo Kopo is listed here but opens its own setup page.

    countries — ISO codes (settings.models.localization_settings.COUNTRIES);
                empty means every country.
    account   — the default account type: merchant | till | paybill | phone | bank_account
"""

ACCOUNT_TYPES = {
    "merchant":     "merchant code",
    "till":         "till number",
    "paybill":      "paybill",
    "phone":        "number",
    "bank_account": "account",
}


def _p(name, countries, account="merchant", kind="mobile_money"):
    return {"name": name, "countries": countries, "account": account, "kind": kind}


PAYMENT_PROVIDERS = {
    "mtn_momo":       _p("MTN MoMo", ["UG", "GH", "CM", "RW", "ZM", "CI", "BJ", "CG", "GN", "LR", "SS", "SZ", "GW", "NG"]),
    "airtel_money":   _p("Airtel Money", ["UG", "KE", "TZ", "RW", "ZM", "MW", "CD", "CG", "GA", "MG", "NE", "TD", "SC", "NG"]),
    "orange_money":   _p("Orange Money", ["CI", "SN", "CM", "ML", "BF", "GN", "MG", "CD", "CF", "SL", "LR", "BW", "GW", "MA", "TN", "EG"]),
    "vodacom_mpesa":  _p("M-Pesa (Vodacom)", ["TZ", "CD", "MZ", "LS"], account="paybill"),
    "safaricom_et":   _p("M-Pesa (Safaricom Ethiopia)", ["ET"], account="till"),
    "telebirr":       _p("telebirr", ["ET"]),
    "cbe_birr":       _p("CBE Birr", ["ET"]),
    "mixx_yas":       _p("Mixx by Yas (Tigo Pesa)", ["TZ"], account="paybill"),
    "halopesa":       _p("HaloPesa", ["TZ"]),
    "wave":           _p("Wave", ["SN", "CI", "ML", "BF", "GM"]),
    "moov_money":     _p("Moov Money (Flooz)", ["CI", "BJ", "TG", "BF", "NE", "TD", "CF", "GA"]),
    "telecel_cash":   _p("Telecel Cash", ["GH"]),
    "at_money":       _p("AT Money", ["GH"]),
    "ecocash":        _p("EcoCash", ["ZW", "LS", "BI"]),
    "onemoney":       _p("OneMoney", ["ZW"]),
    "tnm_mpamba":     _p("TNM Mpamba", ["MW"]),
    "zamtel_kwacha":  _p("Zamtel Kwacha", ["ZM"]),
    "mvola":          _p("MVola", ["MG"]),
    "lumicash":       _p("Lumicash", ["BI"]),
    "afrimoney":      _p("Afrimoney", ["SL", "GM", "AO"]),
    "qmoney":         _p("QMoney", ["GM"]),
    "myzaka":         _p("MyZaka (Mascom)", ["BW"]),
    "smega":          _p("Smega (BTC)", ["BW"]),
    "emola":          _p("e-Mola", ["MZ"]),
    "mkesh":          _p("mKesh", ["MZ"]),
    "unitel_money":   _p("Unitel Money", ["AO"]),
    "zaad":           _p("Zaad", ["SO"], account="phone"),
    "evc_plus":       _p("EVC Plus", ["SO"], account="phone"),
    "dmoney":         _p("D-Money", ["DJ"]),
    "vodafone_cash":  _p("Vodafone Cash", ["EG"]),
    "opay":           _p("OPay", ["NG"], account="bank_account", kind="wallet"),
    "palmpay":        _p("PalmPay", ["NG"], account="bank_account", kind="wallet"),
    "paga":           _p("Paga", ["NG"], account="bank_account", kind="wallet"),
    # Anything not listed above.
    "other_mobile":   _p("Other mobile money", [], account="merchant"),
    "bank":           _p("Bank account", [], account="bank_account", kind="bank"),
}

# Providers whose name the lender types in (the catalogue name is a placeholder).
CUSTOM_NAME_PROVIDERS = {"other_mobile", "bank"}


# Live integrations offered in the same "Add payment provider" list; picking
# one opens its own setup page instead of saving payment instructions.
LINKED_INTEGRATIONS = [
    {"key": "kopo_kopo", "name": "Kopo Kopo", "countries": ["KE"], "account": "till", "kind": "mobile_money",
     "custom_name": False, "setup_route": "/integrations/kopokopo"},
]


def providers_payload():
    return [
        {"key": key, "name": p["name"], "countries": p["countries"], "account": p["account"], "kind": p["kind"],
         "custom_name": key in CUSTOM_NAME_PROVIDERS,
         # Banks live under Bank Integration now; kept here only so lenders
         # who already saved a bank account can still edit it.
         "hidden": p["kind"] == "bank"}
        for key, p in PAYMENT_PROVIDERS.items()
    ] + LINKED_INTEGRATIONS
