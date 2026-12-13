"""
What a payer typed as the account → which loan.

Bank paybills take "<business short code or account>#<reference>", e.g.
MINT#30111222 on Equity's 247247. The part after '#' is the client's
reference (loan number like LN26006, national ID, membership number or phone);
without a '#' the whole text is the reference. Case and spaces don't matter.
"""


def parse_reference(raw: str) -> str:
    text = (raw or "").strip()
    if "#" in text:
        text = text.split("#", 1)[1]
    return "".join(text.split()).upper()


def loan_for_reference(reference: str):
    """The open loan a reference points at, or None. Same rules as the M-Pesa paybill."""
    from loans.services.repayment_allocation import open_loan_for_payment

    if not reference:
        return None
    return open_loan_for_payment(reference)[0]
