"""
Payment account numbers: how each organisation's clients fill in the
"account number" on a paybill or bank payment (Settings → Payments).

Built-in formats, each switchable (GovernanceSettings.payment_account_formats):
    loan_ref           LN26006
    id_number          22835019, or with a short tag: 22835019LN, 22835019-ln
    membership_number  PR0012
    phone              0772123456, 256772123456, or with a short tag: 0772123456LN

Custom formats (GovernanceSettings.payment_account_custom) are templates with
placeholders, matched ignoring case and spaces:
    {id}#REPO   LN-{id}   {phone}LN   {loan}-{id}   {member}

payment_account_display is the format reminders tell clients to pay with:
a built-in key or one of the templates. account_number_for() fills it in.

Matching itself lives in loans.services.repayment_allocation; this module
answers "which formats are on" and "does this reference fit a template".
"""
import re

from settings.models.governance_settings import PAYMENT_ACCOUNT_BUILTINS

BUILTIN_LABELS = {
    "loan_ref": "Loan number",
    "id_number": "ID number",
    "membership_number": "Membership number",
    "phone": "Phone number",
}

# What each placeholder may stand for. Lazy (+?) so a literal suffix like
# "REPO" isn't swallowed by an alphanumeric placeholder.
PLACEHOLDERS = {
    "id": r"[A-Za-z0-9]+?",
    "phone": r"\+?\d{9,12}",
    "loan": r"[A-Za-z0-9]+?",
    "member": r"[A-Za-z0-9/\-]+?",
}
_PLACEHOLDER = re.compile(r"\{(\w+)\}")
MAX_CUSTOM = 10


def _gov():
    from settings.models.governance_settings import GovernanceSettings
    return GovernanceSettings.objects.first()


def enabled_builtins(gov=None) -> set:
    gov = gov if gov is not None else _gov()
    if gov is None:
        return set(PAYMENT_ACCOUNT_BUILTINS)
    return set(gov.payment_account_formats or []) & set(PAYMENT_ACCOUNT_BUILTINS)


def custom_templates(gov=None) -> list:
    gov = gov if gov is not None else _gov()
    return list((gov.payment_account_custom if gov else None) or [])


def _squash(text) -> str:
    return "".join((text or "").split())


def validate_template(template) -> str:
    """The template, cleaned; raises ValueError with a message staff can act on."""
    template = _squash(template)
    if not template:
        raise ValueError("Enter a format.")
    if len(template) > 40:
        raise ValueError("Keep a format to 40 characters or fewer.")
    names = _PLACEHOLDER.findall(template)
    if not names:
        raise ValueError("A format needs at least one of {id}, {phone}, {loan} or {member}.")
    unknown = [n for n in names if n not in PLACEHOLDERS]
    if unknown:
        raise ValueError(f"Unknown placeholder {{{unknown[0]}}}. Use {{id}}, {{phone}}, {{loan}} or {{member}}.")
    if len(names) != len(set(names)):
        raise ValueError("Use each placeholder once.")
    literal = _PLACEHOLDER.sub("", template)
    if "{" in literal or "}" in literal:
        raise ValueError("Braces are only for placeholders like {id}.")
    # Two placeholders side by side ("{id}{phone}") can't be told apart.
    if re.search(r"\}\{", template):
        raise ValueError("Put a letter or symbol between two placeholders, e.g. {loan}-{id}.")
    return template


def _regex(template):
    parts, last = [], 0
    for m in _PLACEHOLDER.finditer(template):
        parts.append(re.escape(template[last:m.start()]))
        parts.append(f"(?P<{m.group(1)}>{PLACEHOLDERS[m.group(1)]})")
        last = m.end()
    parts.append(re.escape(template[last:]))
    return re.compile("^" + "".join(parts) + "$", re.IGNORECASE)


def match_template(template, reference):
    """{placeholder: value} if `reference` fits `template`, else None."""
    try:
        template = validate_template(template)
    except ValueError:
        return None
    m = _regex(template).match(_squash(reference))
    return {k: v for k, v in m.groupdict().items()} if m else None


def example(template) -> str:
    """What a client would type for this template, for the settings screen."""
    samples = {"id": "CM90010100ABCD", "phone": "0772123456", "loan": "LN26006", "member": "PR0012"}
    return _PLACEHOLDER.sub(lambda m: samples.get(m.group(1), m.group(0)), _squash(template))


# ── What clients are told to pay with ────────────────────────────────────────

def _local_phone(member) -> str:
    phone = getattr(getattr(member, "tenant_user", None), "phone_number", "") or ""
    digits = re.sub(r"\D", "", phone)
    # +256772123456 → 0772123456: clients type the local form.
    if phone.startswith("+") and len(digits) == 12:
        return "0" + digits[-9:]
    return phone


def account_number_for(member, loan=None, gov=None, loan_ref=None) -> str:
    """
    The account number to tell this client to pay with, per the organisation's
    chosen format. Falls back to the ID (or membership number) when the chosen
    format needs something this client or message doesn't have.
    """
    fallback = (member.id_number or member.membership_number or "") if member else ""
    if member is None:
        return ""
    gov = gov if gov is not None else _gov()
    display = (gov.payment_account_display if gov else "") or "id_number"
    values = {
        "id": member.id_number or "",
        "phone": _local_phone(member),
        "loan": (loan.application_ref if loan is not None else loan_ref) or "",
        "member": member.membership_number or "",
    }
    builtin = {"id_number": "id", "phone": "phone", "loan_ref": "loan", "membership_number": "member"}
    if display in builtin:
        return values[builtin[display]] or fallback
    try:
        template = validate_template(display)
    except ValueError:
        return fallback
    names = _PLACEHOLDER.findall(template)
    if any(not values[n] for n in names):
        return fallback
    return _PLACEHOLDER.sub(lambda m: values[m.group(1)], template)
