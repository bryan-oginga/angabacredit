"""
Who a loan's money goes to: the borrower (default), a supplier (school, shop, garage)
or another person. The loan product says which of these its loans may use
(LoanProduct.payee_options).

payee_type is "" for the borrower and "third_party" for anyone else (disbursement code
checks that); payee_kind says which: "supplier" or "individual".
"""
import re

KINDS = ("borrower", "supplier", "individual")
KIND_LABELS = {"borrower": "the borrower", "supplier": "a supplier", "individual": "another person"}
CHANNELS = ("mtn", "airtel", "bank", "cash", "paybill", "till", "other")
MOBILE_CHANNELS = ("mtn", "airtel")
FIELDS = ("payee_type", "payee_kind", "payee_name", "payee_channel", "payee_account", "payee_reference",
          "payee_bank")


def default_payee_options():
    return list(KINDS)


def clean_payee_options(value):
    """A product's payee_options: a list of KINDS, at least one, in KINDS order."""
    if isinstance(value, str):
        value = [v for v in value.split(",")]
    if not isinstance(value, (list, tuple)):
        raise ValueError("A list of who loans may be paid to.")
    chosen = {str(v).strip().lower() for v in value if str(v).strip()}
    unknown = chosen - set(KINDS)
    if unknown:
        raise ValueError(f"Unknown option: {', '.join(sorted(unknown))}. Use borrower, supplier or individual.")
    if not chosen:
        raise ValueError("Choose at least one: the borrower, a supplier or another person.")
    return [k for k in KINDS if k in chosen]


def allowed_kinds(product):
    return list(getattr(product, "payee_options", None) or KINDS) if product is not None else list(KINDS)


def _phone(raw):
    """Ugandan mobile number → 2567XXXXXXXX, or None."""
    digits = re.sub(r"\D", "", str(raw or ""))
    if digits.startswith("256"):
        digits = digits[3:]
    elif digits.startswith("0"):
        digits = digits[1:]
    return f"256{digits}" if re.fullmatch(r"7\d{8}", digits) else None


def clean_payee(data, product=None):
    """
    data: None / {} (the borrower) or {kind, name, channel, account, reference, bank}.
    product: the loan's product, whose payee_options limit who may be paid.
    Returns the LoanApplication field values; raises ValueError with a message.
    """
    allowed = allowed_kinds(product)
    data = data if isinstance(data, dict) else {}
    given_kind = str(data.get("kind") or "").strip().lower()
    if given_kind == "borrower" or (not given_kind and not any(str(v or "").strip() for v in data.values())):
        if "borrower" not in allowed:
            others = " or ".join(KIND_LABELS[k] for k in allowed)
            raise ValueError(f"This product pays {others}, not the borrower. Say who is being paid.")
        return {f: "" for f in FIELDS}
    kind = given_kind or "supplier"   # older clients send no kind
    if kind not in KINDS:
        raise ValueError("Choose who is being paid: the borrower, a supplier or another person.")
    if kind not in allowed:
        raise ValueError(f"This product's loans can't be paid to {KIND_LABELS[kind]}.")
    name = str(data.get("name") or "").strip()
    channel = str(data.get("channel") or "").strip().lower()
    account = re.sub(r"\s+", "", str(data.get("account") or ""))
    if not name:
        raise ValueError("Who is being paid? Give the supplier's name." if kind == "supplier"
                         else "Who is being paid? Give the person's name.")
    if channel not in CHANNELS:
        raise ValueError("How are they paid? Choose MTN Mobile Money, Airtel Money, bank, cash or other.")
    if channel in MOBILE_CHANNELS:
        account = _phone(account)
        if not account:
            raise ValueError("Enter their mobile money number, e.g. 0772 123456.")
    if channel in ("paybill", "till") and not re.fullmatch(r"\d{5,7}", account):
        raise ValueError("Enter the paybill / till number (5–7 digits).")
    if channel == "bank" and not account:
        raise ValueError("Enter the bank account number.")
    return {
        "payee_type": "third_party", "payee_kind": kind, "payee_name": name[:150], "payee_channel": channel,
        "payee_account": account[:60], "payee_reference": str(data.get("reference") or "").strip()[:60],
        "payee_bank": str(data.get("bank") or "").strip()[:100],
    }
