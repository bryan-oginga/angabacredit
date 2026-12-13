"""
Kenyan bank codes (KBA clearing codes) — where a payout to "a bank account"
goes. Providers that need a different code per bank map from these.
"""
KENYA_BANKS = [
    ("01", "KCB Bank"),
    ("02", "Standard Chartered"),
    ("03", "Absa Bank Kenya"),
    ("07", "NCBA Bank"),
    ("10", "Prime Bank"),
    ("11", "Co-operative Bank"),
    ("12", "National Bank"),
    ("16", "Citibank"),
    ("18", "Middle East Bank"),
    ("19", "Bank of Africa"),
    ("23", "Consolidated Bank"),
    ("25", "Credit Bank"),
    ("31", "Stanbic Bank"),
    ("35", "African Banking Corporation"),
    ("43", "Ecobank"),
    ("49", "Spire Bank"),
    ("50", "Paramount Bank"),
    ("51", "Kingdom Bank"),
    ("53", "Guaranty Trust Bank"),
    ("54", "Victoria Commercial Bank"),
    ("55", "Guardian Bank"),
    ("57", "I&M Bank"),
    ("59", "Development Bank of Kenya"),
    ("60", "SBM Bank"),
    ("61", "HFC"),
    ("63", "Diamond Trust Bank"),
    ("65", "Mayfair CIB Bank"),
    ("66", "Sidian Bank"),
    ("68", "Equity Bank"),
    ("70", "Family Bank"),
    ("72", "Gulf African Bank"),
    ("74", "First Community Bank"),
    ("75", "DIB Bank"),
    ("76", "UBA Kenya"),
    ("78", "KWFT Bank"),
    ("79", "Faulu Bank"),
]

_NAMES = dict(KENYA_BANKS)


def bank_name(code: str) -> str:
    return _NAMES.get((code or "").strip(), f"Bank {code}" if code else "Bank")


def is_known(code: str) -> bool:
    return (code or "").strip() in _NAMES
