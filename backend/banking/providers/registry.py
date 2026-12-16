"""
Every bank and payment API LendPoint knows about.

PROVIDERS have a BankProvider subclass — add one by writing the subclass and
listing it here (no model or migration change). A subclass with
`available = False` is wired up to the point of needing the provider's API
spec (e.g. Centenary): it shows on the setup page but can't be saved yet.

BANK_DIRECTORY is the rest of Africa's major banks, mobile money operators and
payment aggregators. They're listed on the setup page so a lender anywhere
finds theirs; picking one sends us a request to connect it.
"""
from banking.providers.absa import AbsaProvider
from banking.providers.centenary import CentenaryProvider
from banking.providers.equity import EquityJengaProvider
from banking.providers.mtn_momo import MtnMomoProvider

PROVIDERS = {cls.key: cls for cls in (MtnMomoProvider, CentenaryProvider, EquityJengaProvider, AbsaProvider)}


def _b(key, name, countries, short_name=None, kind="bank"):
    return {"key": key, "name": name, "short_name": short_name or name, "countries": countries, "kind": kind}


# Major banks by market. Countries are ISO codes (settings.models.localization_settings.COUNTRIES).
BANK_DIRECTORY = [
    # Pan-African groups
    _b("standard_bank", "Standard Bank / Stanbic", ["ZA", "NA", "UG", "KE", "TZ", "ZM", "MW", "BW", "LS", "SZ", "MZ", "AO", "GH", "NG", "CD"], "Standard Bank"),
    _b("ecobank", "Ecobank", ["GH", "NG", "CI", "SN", "CM", "KE", "UG", "RW", "TZ", "ZM", "MW", "BJ", "BF", "TG", "ML", "NE", "GN", "SL", "LR", "GM", "CD", "CG", "GA", "CF", "TD", "GW", "ZW", "MZ", "BI", "CV", "ST", "GQ"]),
    _b("access_bank", "Access Bank", ["NG", "GH", "KE", "RW", "ZM", "SL", "GM", "CD", "MZ", "AO", "BW", "ZA"]),
    _b("uba", "United Bank for Africa", ["NG", "GH", "KE", "UG", "TZ", "ZM", "CM", "SN", "CI", "BJ", "BF", "GN", "LR", "SL", "TD", "CD", "CG", "GA", "ML", "MZ"], "UBA"),
    _b("gtbank", "GTBank", ["NG", "GH", "KE", "UG", "RW", "TZ", "SL", "GM", "LR", "CI"]),
    _b("bank_of_africa", "Bank of Africa", ["ML", "SN", "CI", "BF", "BJ", "NE", "MG", "KE", "UG", "TZ", "BI", "CD", "DJ", "TG", "RW"], "BOA"),
    _b("attijariwafa", "Attijariwafa Bank", ["MA", "TN", "CI", "SN", "ML", "CM", "GA", "CG", "BF", "TG", "MR", "EG"], "Attijariwafa"),
    _b("societe_generale", "Société Générale", ["CI", "SN", "CM", "BF", "BJ", "GN", "TD", "MG", "MA", "TN", "GH"]),
    _b("nedbank", "Nedbank", ["ZA", "NA", "LS", "SZ"]),
    _b("fnb", "First National Bank (FNB)", ["ZA", "NA", "BW", "ZM", "LS", "SZ", "MZ"], "FNB"),
    # Namibia
    _b("bank_windhoek", "Bank Windhoek", ["NA"]),
    _b("letshego", "Letshego Bank", ["NA", "BW", "LS", "MZ", "TZ", "UG", "RW", "GH", "NG", "SZ"], "Letshego"),
    # Southern Africa
    _b("capitec", "Capitec", ["ZA"]),
    _b("investec", "Investec", ["ZA", "MU"]),
    _b("zanaco", "Zanaco", ["ZM"]),
    _b("national_bank_mw", "National Bank of Malawi", ["MW"]),
    _b("cbz", "CBZ Bank", ["ZW"]),
    _b("bci", "BCI", ["MZ"]),
    _b("millennium_bim", "Millennium bim", ["MZ"]),
    _b("bai", "Banco Angolano de Investimentos", ["AO"], "BAI"),
    _b("mcb", "MCB", ["MU", "MG", "SC"]),
    # East Africa
    _b("kcb", "KCB Bank", ["KE", "UG", "TZ", "RW", "SS", "BI"], "KCB"),
    _b("coop", "Co-operative Bank", ["KE"], "Co-op Bank"),
    _b("ncba", "NCBA", ["KE", "UG", "TZ", "RW"]),
    _b("im_bank", "I&M Bank", ["KE", "UG", "TZ", "RW"]),
    _b("dtb", "Diamond Trust Bank", ["KE", "UG", "TZ", "BI"], "DTB"),
    _b("family_bank", "Family Bank", ["KE"]),
    _b("dfcu", "dfcu Bank", ["UG"]),
    _b("crdb", "CRDB Bank", ["TZ", "BI", "CD"], "CRDB"),
    _b("nmb", "NMB Bank", ["TZ"], "NMB"),
    _b("bank_of_kigali", "Bank of Kigali", ["RW"]),
    _b("cbe", "Commercial Bank of Ethiopia", ["ET"], "CBE"),
    _b("dashen", "Dashen Bank", ["ET"]),
    _b("awash", "Awash Bank", ["ET"]),
    # Uganda (Centenary has its own provider; KCB, Stanbic, DTB, NCBA, I&M, Ecobank,
    # UBA, GTBank, Bank of Africa and Letshego are listed above)
    _b("equity_ug", "Equity Bank Uganda", ["UG"]),
    _b("absa_ug", "Absa Bank Uganda", ["UG"]),
    _b("stanchart_ug", "Standard Chartered Uganda", ["UG"], "Standard Chartered"),
    _b("housing_finance_ug", "Housing Finance Bank", ["UG"]),
    _b("postbank_ug", "PostBank Uganda", ["UG"], "PostBank"),
    _b("bank_of_baroda_ug", "Bank of Baroda Uganda", ["UG"], "Bank of Baroda"),
    _b("exim_ug", "Exim Bank Uganda", ["UG"], "Exim Bank"),
    _b("tropical_ug", "Tropical Bank", ["UG"]),
    _b("cairo_ug", "Cairo Bank Uganda", ["UG"], "Cairo Bank"),
    _b("citibank_ug", "Citibank Uganda", ["UG"], "Citibank"),
    _b("finance_trust_ug", "Finance Trust Bank", ["UG"]),
    _b("opportunity_ug", "Opportunity Bank Uganda", ["UG"], "Opportunity Bank"),
    _b("pride_ug", "Pride Bank", ["UG"]),
    _b("abc_capital_ug", "ABC Capital Bank", ["UG"]),
    # West & Central Africa
    _b("first_bank", "First Bank", ["NG", "GH", "SL", "GM", "GN", "CD", "SN"]),
    _b("zenith_bank", "Zenith Bank", ["NG", "GH", "SL", "GM"]),
    _b("gcb", "GCB Bank", ["GH"]),
    _b("afriland", "Afriland First Bank", ["CM", "GQ", "CD"]),
    _b("rawbank", "Rawbank", ["CD"]),
    _b("cbao", "CBAO", ["SN"]),
    # North Africa
    _b("nbe", "National Bank of Egypt", ["EG"]),
    _b("banque_misr", "Banque Misr", ["EG"]),
    _b("cib", "CIB", ["EG"]),
    _b("bank_of_africa_ma", "BMCE Bank of Africa", ["MA"]),
    # Mobile money APIs (MTN MoMo has its own provider)
    _b("airtel_money_api", "Airtel Money (Airtel Africa API)", ["UG", "KE", "TZ", "RW", "ZM", "MW", "CD", "CG", "GA",
                                                               "MG", "NE", "TD", "SC", "NG"], "Airtel Money",
       kind="mobile_money"),
    _b("orange_money_api", "Orange Money API", ["CI", "SN", "CM", "ML", "BF", "GN", "MG", "CD", "SL", "LR"],
       "Orange Money", kind="mobile_money"),
    # Payment aggregators: one connection, several wallets and banks
    _b("flutterwave", "Flutterwave", ["NG", "GH", "KE", "UG", "TZ", "RW", "ZM", "CM", "CI", "SN", "ZA", "EG"],
       kind="aggregator"),
    _b("yo_payments", "Yo! Payments", ["UG"], kind="aggregator"),
    _b("pegasus", "Pegasus Technologies", ["UG"], "Pegasus", kind="aggregator"),
    _b("relworx", "Relworx", ["UG", "KE", "TZ", "RW"], kind="aggregator"),
    _b("onafriq", "Onafriq (MFS Africa / Beyonic)", ["UG", "KE", "GH", "NG", "CI", "SN", "CM", "TZ", "RW"],
       "Onafriq", kind="aggregator"),
]


def get_provider_class(key):
    return PROVIDERS.get(key)


def all_providers():
    return list(PROVIDERS.values())


def directory_payload():
    """Directory entries for the setup page — requestable, not connectable yet."""
    live = {key for key in PROVIDERS}
    return [
        {**b, "description": "", "available": False, "requestable": True,
         "capabilities": [], "fields": [], "setup_steps": []}
        for b in BANK_DIRECTORY if b["key"] not in live
    ]
