"""
The client registration form's settings (Settings → Clients → Client registration).

Each detail in CATALOG is required (GovernanceSettings.required_client_fields),
hidden (hidden_client_fields) or, by default, optional. Name and phone are
always required.

Required: staff registering on the web must fill it in; every client must have
it before activation (field agents register from the app, which can't take
photos or location, so their clients are completed on the web before approval).
Hidden: the form doesn't ask for it. Values already on file stay.
"""
from members.models.employment_information import EmploymentInfo
from members.services.address_levels import FIELDS as ADDRESS_FIELDS, levels, tenant_country

# key → (label, member attributes that must all be set, section of the form)
CATALOG = {
    "profile_photo":  ("Photo of the client", ("profile_picture",), "Personal"),
    "alt_phone":      ("Second phone number", ("alt_phone",), "Personal"),
    "id_number":      ("National ID number", ("id_number",), "Personal"),
    "id_front":       ("Photo of the ID (front)", ("id_document_front",), "Personal"),
    "id_back":        ("Photo of the ID (back)", ("id_document_back",), "Personal"),
    "email":          ("Email address", ("email",), "Personal"),
    "date_of_birth":  ("Date of birth", ("date_of_birth",), "Personal"),
    "gender":         ("Gender", ("gender",), "Personal"),
    "kra_pin_number": ("Tax Identification Number", ("kra_pin_number",), "Personal"),
    "business_name":  ("Business name", ("business_name",), "Personal"),
    "account_type":   ("Client type", ("account_type",), "Personal"),
    "district":       ("District", ("district",), "Address"),
    "county":         ("County", ("county",), "Address"),
    "sub_county":     ("Sub-county", ("sub_county",), "Address"),
    "parish":         ("Parish", ("parish",), "Address"),
    "village":        ("Village", ("village",), "Address"),
    "home_address":   ("Full home address (address, city, town)", ("address", "city", "town"), "Address"),
    "landmark":       ("Landmark", ("landmark",), "Address"),
    "home_pin":       ("Home location pin", ("home_latitude", "home_longitude"), "Address"),
    "house_photo":    ("Photo of the house / premises", ("house_photo",), "Address"),
    "business_pin":   ("Business location pin", ("business_latitude", "business_longitude"), "Address"),
    # Checked on each next of kin the client has (having one stays optional).
    "kin_photo":      ("Next of kin photo", ("photo",), "Next of kin"),
    "kin_alt_phone":  ("Next of kin second phone number", ("alt_phone",), "Next of kin"),
    # Whole steps of the form, shown or hidden (never required).
    "step_financial":  ("Financial (loan limit, credit score)", (), "Steps"),
    "step_guarantors": ("Guarantors", (), "Steps"),
    "step_collateral": ("Collateral", (), "Steps"),
}
STEP_KEYS = ("step_financial", "step_guarantors", "step_collateral")
KIN_KEYS = ("kin_photo", "kin_alt_phone")
# Payments are matched to clients by ID number, so the form always asks for it.
ALWAYS_SHOWN = ("id_number",)
EMPLOYMENT_TYPES = dict(EmploymentInfo._meta.get_field("employment_type").choices)


def _governance():
    from settings.models.governance_settings import GovernanceSettings
    return GovernanceSettings.objects.first()


def keys_for(country):
    """The catalog keys this country's form has."""
    own = [f for f, _ in levels(country)]
    types = account_types()
    return [k for k in CATALOG if (k not in ADDRESS_FIELDS or k in own) and (k != "account_type" or types)]


def account_types():
    """The organisation's client labels; none = the form doesn't ask."""
    gov = _governance()
    return list((gov.client_account_types if gov else None) or [])


def match_account_type(value):
    """The organisation's own spelling of `value`, or None if it isn't one of its account types."""
    wanted = (value or "").strip().lower()
    return next((t for t in account_types() if t.lower() == wanted), None)


def entry(key, country):
    """(label, attributes) of a detail, as this country's form has it."""
    label, attrs, _ = CATALOG[key]
    if key in ADDRESS_FIELDS:
        label = dict(levels(country)).get(key, label)
    elif key == "home_address" and levels(country):
        label, attrs = "Home address", ("address",)     # the levels replace city and town
    return label, attrs


def required_keys(country=None):
    gov = _governance()
    chosen = (gov.required_client_fields if gov else None) or []
    return [k for k in keys_for(country or tenant_country()) if k in chosen] if chosen else []


def hidden_keys(country=None):
    gov = _governance()
    if not gov or not gov.hidden_client_fields:
        return []
    off = set(gov.hidden_client_fields) - set(gov.required_client_fields or []) - set(ALWAYS_SHOWN)
    return [k for k in keys_for(country or tenant_country()) if k in off]


def employment_types():
    gov = _governance()
    chosen = (gov.client_employment_types if gov else None) or []
    return [k for k in EMPLOYMENT_TYPES if k in chosen] or list(EMPLOYMENT_TYPES)


def _filled(value):
    if value is None:
        return False
    if isinstance(value, str):
        return bool(value.strip())
    if hasattr(value, "name"):          # a FieldFile
        return bool(value.name)
    return True


def _value(source, attr):
    if isinstance(source, dict):
        return source.get(attr)
    if attr in ("email", "profile_picture"):
        return getattr(getattr(source, "tenant_user", None), attr, None)
    return getattr(source, attr, None)


def _kin(source):
    if isinstance(source, dict):
        return source.get("next_of_kin") or []
    return source.next_of_kin.all()


# Names the client form shows for each part of a multi-field detail, so a
# half-filled one says exactly what's left (Basiima, 2026-12-02: city and
# town were filled, the "Home Address" line wasn't, and the message just
# said "Full home address (address, city, town)" — staff thought it was done).
PART_LABELS = {"address": "Home Address", "city": "City", "town": "Town"}


def _gap_label(label, attrs, empty):
    named = [PART_LABELS[a] for a in empty if a in PART_LABELS]
    if len(empty) == len(attrs) or len(named) != len(empty):
        return label
    base = label.split(" (")[0]
    verb = "is" if len(named) == 1 else "are"
    return f"{base}: {' and '.join(named)} {verb} empty"


def missing(source, keys=None, country=None):
    """Labels of the required details `source` (a Member or registration data) lacks."""
    if keys is None:
        country = country or tenant_country()
        keys = required_keys(country)
    gaps = []
    for k in keys:
        label, attrs = entry(k, country or "KE")
        if k in KIN_KEYS:
            if any(not _filled(_value(kin, attrs[0])) for kin in _kin(source)):
                gaps.append(label)
            continue
        empty = [a for a in attrs if not _filled(_value(source, a))]
        if empty:
            gaps.append(_gap_label(label, attrs, empty))
    return gaps


def catalog(country=None):
    country = country or tenant_country()
    return [{"key": k, "label": entry(k, country)[0], "group": CATALOG[k][2], "can_hide": k not in ALWAYS_SHOWN,
             "can_require": k not in STEP_KEYS}
            for k in keys_for(country)]


def form_settings():
    """Everything the registration form and its settings card need."""
    country = tenant_country()
    return {
        "fields": required_keys(country),
        "hidden": hidden_keys(country),
        "catalog": catalog(country),
        "employment_types": employment_types(),
        "account_types": account_types(),
        "employment_catalog": [{"key": k, "label": v} for k, v in EMPLOYMENT_TYPES.items()],
        "address_levels": [{"key": k, "label": v} for k, v in levels(country)],
    }
