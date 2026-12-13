"""
Every bank LendPoint knows about.

PROVIDERS are the banks with a live integration — add one by writing its
BankProvider subclass and listing it here (no model or migration change).

BANK_DIRECTORY is the rest of Africa's major banks. They're listed on the
setup page so a lender anywhere finds their bank; picking one sends us a
request to connect it (we build the integration with the lender's bank).
"""
from banking.providers.absa import AbsaProvider
from banking.providers.equity import EquityJengaProvider

PROVIDERS = {cls.key: cls for cls in (EquityJengaProvider, AbsaProvider)}


def _b(key, name, countries, short_name=None):
    return {"key": key, "name": name, "short_name": short_name or name, "countries": countries}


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
    _b("centenary", "Centenary Bank", ["UG"]),
    _b("dfcu", "dfcu Bank", ["UG"]),
    _b("crdb", "CRDB Bank", ["TZ", "BI", "CD"], "CRDB"),
    _b("nmb", "NMB Bank", ["TZ"], "NMB"),
    _b("bank_of_kigali", "Bank of Kigali", ["RW"]),
    _b("cbe", "Commercial Bank of Ethiopia", ["ET"], "CBE"),
    _b("dashen", "Dashen Bank", ["ET"]),
    _b("awash", "Awash Bank", ["ET"]),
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
]


def get_provider_class(key):
    return PROVIDERS.get(key)


def all_providers():
    return list(PROVIDERS.values())


def directory_payload():
    """Directory banks for the setup page — requestable, not connectable yet."""
    live = {key for key in PROVIDERS}
    return [
        {**b, "description": "", "available": False, "requestable": True,
         "capabilities": [], "fields": [], "setup_steps": []}
        for b in BANK_DIRECTORY if b["key"] not in live
    ]
