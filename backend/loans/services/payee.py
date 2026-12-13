"""Who a loan's money goes to — the borrower (default) or a third party (school, supplier)."""
import re

CHANNELS = ("paybill", "till", "bank", "other")
FIELDS = ("payee_type", "payee_name", "payee_channel", "payee_account", "payee_reference", "payee_bank")


def clean_payee(data):
    """
    data: None / {} (the borrower) or {name, channel, account, reference, bank}.
    Returns the LoanApplication field values; raises ValueError with a message.
    """
    if not data or not any(str(v or "").strip() for v in data.values()):
        return {f: "" for f in FIELDS}
    name = str(data.get("name") or "").strip()
    channel = str(data.get("channel") or "").strip().lower()
    account = re.sub(r"\s+", "", str(data.get("account") or ""))
    if not name:
        raise ValueError("Who is being paid? Give the school or supplier's name.")
    if channel not in CHANNELS:
        raise ValueError("How are they paid? Choose M-Pesa paybill, M-Pesa till, bank or other.")
    if channel in ("paybill", "till") and not re.fullmatch(r"\d{5,7}", account):
        raise ValueError("Enter the paybill / till number (5–7 digits).")
    if channel == "bank" and not account:
        raise ValueError("Enter the bank account number.")
    return {
        "payee_type": "third_party", "payee_name": name[:150], "payee_channel": channel,
        "payee_account": account[:60], "payee_reference": str(data.get("reference") or "").strip()[:60],
        "payee_bank": str(data.get("bank") or "").strip()[:100],
    }
