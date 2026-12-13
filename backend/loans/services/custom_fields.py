"""
Custom fields (loans.CustomField) and collateral rules — which fields apply,
checking values, and the product templates (logbook, title deed, school fees,
payslip, electronics).

Values are checked when a loan is applied for, and whenever a loan's or a
collateral item's fields are edited:
  - type (number, date, dropdown option…), required, and
  - unique: no two OPEN loans (pending → active) may share the value — so the
    same logbook / title deed / IMEI can't secure two loans at once.
"""
import re
from datetime import datetime
from decimal import Decimal, InvalidOperation

from django.db.models import Q
from django.utils.text import slugify

OPEN_STATUSES = ("Pending", "Approved", "Disbursing", "Disbursed", "Active")

# Built-in collateral fields per type: (field, label, required at application, unique on open loans)
COLLATERAL_CORE = {
    "vehicle": [
        ("registration_number", "Registration no.", True, True),
        ("logbook_number", "Logbook no.", True, True),
        ("chassis_number", "Chassis no.", True, True),
        ("engine_number", "Engine no.", False, True),
        ("make_model", "Make / model", True, False),
        ("model_number", "Model no.", False, False),
        ("year_of_manufacture", "Year", True, False),
        ("colour", "Colour", True, False),
        ("mileage", "Mileage (km)", False, False),
        ("insurance_expiry", "Insurance expires", False, False),
        ("tracker_expiry", "Tracker expires", False, False),
    ],
    "land": [
        ("serial_number", "Title no.", True, True),
        ("location", "Location", True, False),
    ],
    "electronics": [
        ("make_model", "Brand / model", True, False),
        ("serial_number", "Serial no. / IMEI", True, True),
    ],
    "household": [("make_model", "Item", True, False)],
    "business": [("make_model", "Asset", True, False), ("serial_number", "Serial no.", False, True)],
    "other": [],
}
# (field, label, required at application). valuation = the second-hand (current) value.
COLLATERAL_COMMON = [("name", "Name", True), ("value_new", "Value when new", False),
                     ("valuation", "Second-hand value", True), ("forced_sale_value", "Forced-sale value", False)]


# ── Templates ────────────────────────────────────────────────────────────────
# key, label, type, required, unique, options, help
def _f(key, label, field_type="text", required=False, unique=False, options=None, help_text="", for_=None):
    """for_: the template's item types (categories) this field is limited to; None = every type."""
    return {"key": key, "label": label, "field_type": field_type, "required": required, "unique": unique,
            "options": options or [], "help_text": help_text, "for": list(for_ or [])}


STORAGE = ["32 GB", "64 GB", "128 GB", "256 GB", "512 GB", "1 TB", "2 TB"]


TEMPLATES = {
    "logbook": {
        "label": "Logbook loan",
        "collateral_type": "vehicle", "collateral_required": True,
        "loan": [],
        "collateral": [
            _f("insurer", "Insurer"),
            _f("insurance_policy_no", "Insurance policy no."),
            _f("tracker_company", "Tracker company"),
            _f("logbook_owner", "Logbook registered owner", help_text="As on the logbook, if not the borrower."),
            _f("body_type", "Body type", "dropdown", options=["Saloon", "Station wagon", "Pick-up", "Van", "Lorry",
                                                             "Bus", "Motorcycle", "Tuk-tuk", "Other"]),
        ],
    },
    "title_deed": {
        "label": "Title deed loan",
        "collateral_type": "land", "collateral_required": True,
        "loan": [],
        "collateral": [
            _f("lr_number", "LR / parcel no.", required=True, unique=True),
            _f("county", "County", required=True),
            _f("acreage", "Size (acres)", "decimal"),
            _f("registered_owner", "Registered owner", required=True),
            _f("official_search_date", "Official search date", "date"),
            _f("valuer", "Valuer"),
        ],
    },
    "school_fees": {
        "label": "School fees loan",
        "collateral_type": "", "collateral_required": False,
        "loan": [
            _f("student_name", "Student name", required=True),
            _f("school_name", "School", required=True),
            _f("admission_number", "Admission no.", required=True),
            _f("class_grade", "Class / grade"),
            _f("school_term", "Term", "dropdown", required=True, options=["Term 1", "Term 2", "Term 3", "Annual"]),
            _f("school_year", "Year", "number"),
            _f("school_paybill", "School paybill / bank account",
               help_text="Where the fees are paid — used when paying the school directly."),
            _f("school_account_ref", "Account reference (e.g. admission no.)"),
        ],
        "collateral": [],
    },
    "payslip": {
        "label": "Payslip (check-off) loan",
        "collateral_type": "", "collateral_required": False,
        "checkoff": True, "affordability_check": "warn",
        "loan": [
            _f("employer", "Employer", required=True),
            _f("payroll_number", "Payroll / staff no.", required=True),
            _f("gross_pay", "Gross monthly pay", "money", required=True),
            _f("net_pay", "Net monthly pay", "money", required=True),
            _f("hr_contact", "HR / payroll contact"),
            _f("hr_phone", "HR phone", "phone"),
        ],
        "collateral": [],
    },
    "electronics": {
        "label": "Electronics loan",
        "collateral_type": "electronics", "collateral_required": True,
        # Item types (loans.LoanProductCategory): one product instead of a TV loan, a laptop loan…
        "categories": ["TV", "Laptop", "Tablet", "Phone"],
        "loan": [],
        "collateral": [
            _f("supplier", "Supplier / shop"),
            _f("invoice_number", "Invoice no."),
            _f("warranty_until", "Warranty until", "date"),
            _f("tv_screen_size", "Screen size (inches)", "number", required=True, for_=["TV"]),
            _f("tv_smart", "Smart TV", "checkbox", for_=["TV"]),
            _f("laptop_processor", "Processor", help_text="e.g. Intel Core i5, Apple M2", for_=["Laptop"]),
            _f("laptop_ram", "RAM", "dropdown", options=["4 GB", "8 GB", "16 GB", "32 GB", "64 GB"], for_=["Laptop"]),
            _f("device_storage", "Storage", "dropdown", options=STORAGE, for_=["Laptop", "Tablet", "Phone"]),
            _f("device_sim", "Takes a SIM card", "checkbox", for_=["Tablet"]),
            _f("phone_imei_2", "IMEI 2", unique=True, help_text="Dual-SIM phones.", for_=["Phone"]),
            _f("device_colour", "Colour", for_=["Phone", "Tablet"]),
        ],
    },
}


def apply_template(product, name):
    """Set the product's collateral rule and attach the template's fields (created if new)."""
    from loans.models import CustomField
    t = TEMPLATES[name]
    product.collateral_type = t["collateral_type"]
    product.collateral_required = t["collateral_required"]
    update = ["collateral_type", "collateral_required"]
    for flag in ("checkoff", "affordability_check"):
        if flag in t:
            setattr(product, flag, t[flag])
            update.append(flag)
    product.save(update_fields=update)
    types = ensure_categories(product, t.get("categories", []))
    attached = []
    for entity in ("loan", "collateral"):
        for order, spec in enumerate(t[entity], start=1):
            field, _ = CustomField.objects.get_or_create(
                entity=entity, key=spec["key"],
                defaults={**{k: v for k, v in spec.items() if k not in ("key", "for")}, "order": order,
                          "collateral_type": t["collateral_type"] if entity == "collateral" else ""},
            )
            field.products.add(product)
            if spec["for"]:
                field.categories.add(*[types[name.lower()] for name in spec["for"]])
            attached.append(field)
    return attached


def add_default_item_types(product):
    """
    TV, Laptop, Tablet, Phone on a product — and, when it takes electronics as
    collateral, their item fields (screen size, RAM, storage, IMEI 2…). Leaves
    the product's collateral rule as it is (apply_template would reset it).
    """
    from loans.models import CustomField
    t = TEMPLATES["electronics"]
    types = ensure_categories(product, t["categories"])
    if product.collateral_type != t["collateral_type"]:
        return
    for order, spec in enumerate(t["collateral"], start=1):
        if not spec["for"]:
            continue
        field, _ = CustomField.objects.get_or_create(
            entity="collateral", key=spec["key"],
            defaults={**{k: v for k, v in spec.items() if k not in ("key", "for")}, "order": order,
                      "collateral_type": t["collateral_type"]},
        )
        field.products.add(product)
        field.categories.add(*[types[name.lower()] for name in spec["for"]])


def ensure_categories(product, names):
    """The product's item types with these names (created if missing, reactivated if off). {lower name: type}."""
    from loans.models import LoanProductCategory
    existing = {c.name.lower(): c for c in product.categories.all()}
    start = max([c.order for c in existing.values()], default=0)
    for i, name in enumerate(names, start=1):
        c = existing.get(name.lower())
        if c is None:
            existing[name.lower()] = LoanProductCategory.objects.create(product=product, name=name, order=start + i)
        elif not c.is_active:
            c.is_active = True
            c.save(update_fields=["is_active", "updated_at"])
    return existing


# ── Which fields apply ───────────────────────────────────────────────────────

ANY_CATEGORY = object()


def definitions(entity, product=None, collateral_type=None, category=None):
    """
    The fields that apply. category: the loan's item type (LoanProductCategory)
    — fields limited to other types of the product drop out; None = a loan with
    no type (only fields for every type); ANY_CATEGORY = every field of the
    product, each carrying its `categories` (the application form filters as
    the applicant picks a type).
    """
    from loans.models import CustomField
    qs = CustomField.objects.filter(entity=entity, is_active=True)
    if entity in ("loan", "collateral"):
        qs = qs.filter(Q(products__isnull=True) | Q(products=product)) if product else qs.filter(products__isnull=True)
    if entity == "collateral" and collateral_type:
        qs = qs.filter(Q(collateral_type="") | Q(collateral_type=collateral_type))
    fields = list(qs.distinct().prefetch_related("categories").order_by("order", "id"))
    if entity not in ("loan", "collateral") or product is None or category is ANY_CATEGORY:
        return fields
    return [f for f in fields if fits_category(f, product, category)]


def field_categories(field, product):
    """Ids of this product's item types the field is limited to ([] = every type)."""
    return [c.id for c in field.categories.all() if c.product_id == product.id]


def fits_category(field, product, category):
    limited = field_categories(field, product)
    return not limited or (category is not None and category.id in limited)


def resolve_category(product, raw):
    """
    The item type an application names. Returns (category or None, error or None):
    once a product has active types, one of them must be chosen.
    """
    active = list(product.categories.filter(is_active=True))
    if raw in (None, "", 0, "0"):
        if active:
            return None, f"Choose the item type: {', '.join(c.name for c in active)}."
        return None, None
    try:
        pk = int(raw.get("id") if isinstance(raw, dict) else raw)
    except (TypeError, ValueError, AttributeError):
        return None, "Unknown item type."
    match = next((c for c in active if c.id == pk), None)
    if match is None:
        return None, f"That item type isn't available on {product.name}."
    return match, None


def make_key(label, entity):
    from loans.models import CustomField
    base = slugify(label).replace("-", "_")[:50] or "field"
    key, n = base, 1
    while CustomField.objects.filter(entity=entity, key=key).exists():
        n += 1
        key = f"{base}_{n}"
    return key


# ── Checking values ──────────────────────────────────────────────────────────

def _coerce(field, raw):
    """Value as stored (JSON-safe) or raise ValueError with a message."""
    t = field.field_type
    if isinstance(raw, str):
        raw = raw.strip()
    if raw in (None, ""):
        return None
    if t == "checkbox":
        if isinstance(raw, bool):
            return raw
        return str(raw).lower() in ("1", "true", "yes", "y", "on")
    if t == "number":
        try:
            return int(str(raw).replace(",", ""))
        except ValueError:
            raise ValueError("must be a whole number")
    if t in ("decimal", "money"):
        try:
            return str(Decimal(str(raw).replace(",", "")))
        except InvalidOperation:
            raise ValueError("must be a number")
    if t == "date":
        for fmt in ("%Y-%m-%d", "%d/%m/%Y"):
            try:
                return datetime.strptime(str(raw), fmt).date().isoformat()
            except ValueError:
                continue
        raise ValueError("must be a date")
    if t == "month":
        for fmt in ("%Y-%m", "%m/%Y"):
            try:
                return datetime.strptime(str(raw), fmt).strftime("%Y-%m")
            except ValueError:
                continue
        raise ValueError("must be a month and year")
    if t == "dropdown":
        if field.options and str(raw) not in field.options:
            raise ValueError(f"must be one of: {', '.join(field.options)}")
        return str(raw)
    if t == "phone":
        if not re.fullmatch(r"[+\d][\d\s-]{6,19}", str(raw)):
            raise ValueError("must be a phone number")
        return str(raw)
    if t == "link":
        if not re.match(r"^(https?://)?[\w.-]+\.[a-z]{2,}", str(raw), re.I):
            raise ValueError("must be a web link")
        return str(raw)
    return str(raw)[:2000]


def _taken(entity, key, value, exclude_loan_id=None, exclude_collateral_id=None):
    from loans.models import LoanApplication, LoanCollateral
    if entity == "loan":
        qs = LoanApplication.objects.filter(loan_status__in=OPEN_STATUSES, **{f"custom_fields__{key}": value})
        if exclude_loan_id:
            qs = qs.exclude(pk=exclude_loan_id)
        return qs.values_list("application_ref", flat=True).first()
    lookup = {key: value} if key in {f for f, *_ in sum(COLLATERAL_CORE.values(), [])} \
        else {f"custom_fields__{key}": value}
    qs = LoanCollateral.objects.filter(loan__loan_status__in=OPEN_STATUSES, **lookup)
    if exclude_collateral_id:
        qs = qs.exclude(pk=exclude_collateral_id)
    if exclude_loan_id:
        qs = qs.exclude(loan_id=exclude_loan_id)
    return qs.values_list("loan__application_ref", flat=True).first()


def clean_values(entity, values, defs, *, exclude_loan_id=None, exclude_collateral_id=None, partial=False,
                 client_level=False):
    """
    values: {key: raw}. Returns (cleaned {key: value}, errors {key: message}).
    Unknown keys are dropped. partial=True skips "required" for keys not given (edits).
    client_level=True (a client's own collateral register): values are type-checked
    only — "required" and "unique on open loans" are loan rules.
    """
    values = values or {}
    cleaned, errors = {}, {}
    for f in defs:
        if partial and f.key not in values:
            continue
        try:
            v = _coerce(f, values.get(f.key))
        except ValueError as exc:
            errors[f.key] = f"{f.label} {exc}."
            continue
        if v is None:
            if f.required and f.field_type != "checkbox" and not client_level:
                errors[f.key] = f"{f.label} is required."
            cleaned[f.key] = None
            continue
        if f.unique and not client_level:
            ref = _taken(entity, f.key, v, exclude_loan_id, exclude_collateral_id)
            if ref:
                errors[f.key] = f"{f.label} {v} is already on open loan {ref}."
                continue
        cleaned[f.key] = v
    return {k: v for k, v in cleaned.items() if v is not None}, errors


def check_collateral(data, collateral_type, product=None, *, exclude_loan_id=None, exclude_collateral_id=None,
                     partial=False, category=None):
    """
    Validate a collateral item: common + type-specific built-in fields, and the
    collateral custom fields. Returns (custom_values, errors).
    """
    errors = {}
    if not partial:
        for field, label, required in COLLATERAL_COMMON:
            if required and data.get(field) in (None, ""):
                errors[field] = f"{label} is required."
    for field, label, required, unique in COLLATERAL_CORE.get(collateral_type or "other", []):
        value = data.get(field)
        if isinstance(value, str):
            value = value.strip()
        if value in (None, ""):
            if required and not (partial and field not in data):
                errors[field] = f"{label} is required."
            continue
        if unique:
            norm = str(value).upper().replace(" ", "") if field != "serial_number" else str(value).strip()
            from loans.models import LoanCollateral
            from django.db.models.functions import Replace, Upper
            from django.db.models import Value
            qs = LoanCollateral.objects.filter(loan__loan_status__in=OPEN_STATUSES)
            if field == "serial_number":
                qs = qs.filter(serial_number__iexact=norm)
            else:
                qs = qs.annotate(_n=Replace(Upper(field), Value(" "), Value(""))).filter(_n=norm)
            if exclude_collateral_id:
                qs = qs.exclude(pk=exclude_collateral_id)
            if exclude_loan_id:
                qs = qs.exclude(loan_id=exclude_loan_id)
            ref = qs.values_list("loan__application_ref", flat=True).first()
            if ref:
                errors[field] = f"{label} {value} already secures open loan {ref}."
    defs = definitions("collateral", product, collateral_type, category)
    custom, custom_errors = clean_values("collateral", data.get("custom_fields"), defs,
                                         exclude_loan_id=exclude_loan_id,
                                         exclude_collateral_id=exclude_collateral_id, partial=partial)
    errors.update({f"custom_fields.{k}": v for k, v in custom_errors.items()})
    return custom, errors


def repeated_in_application(items, collateral_type, product):
    """
    Several items on one application: the same serial no. / logbook / IMEI can't
    be on two of them (check_collateral only sees loans already saved).
    items: checked collateral dicts. Returns {position: {field: message}}.
    """
    unique = [(f, l, False) for f, l, _, u in COLLATERAL_CORE.get(collateral_type or "other", []) if u]
    unique += [(f.key, f.label, True)
               for f in definitions("collateral", product, collateral_type, ANY_CATEGORY) if f.unique]
    errors = {}
    for key, label, custom in unique:
        seen = {}
        for i, item in enumerate(items):
            raw = (item.get("custom_fields") or {}).get(key) if custom else item.get(key)
            norm = str(raw or "").upper().replace(" ", "")
            if not norm:
                continue
            if norm in seen:
                errors.setdefault(i, {})[f"custom_fields.{key}" if custom else key] = \
                    f"{label} {raw} is already on item {seen[norm] + 1}."
            else:
                seen[norm] = i
    return errors


def collateral_spec(collateral_type):
    """For the frontend: the built-in fields a collateral type shows (serial no. on every type)."""
    from loans.models import CollateralType
    fields = [{"field": f, "label": l, "required": r, "unique": u}
              for f, l, r, u in COLLATERAL_CORE.get(collateral_type or "other", [])]
    if not any(f["field"] == "serial_number" for f in fields):
        fields.append({"field": "serial_number", "label": "Serial no.", "required": False, "unique": False})
    return {
        "type_label": CollateralType.label_for(collateral_type),
        "common": [{"field": f, "label": l, "required": r} for f, l, r in COLLATERAL_COMMON],
        "fields": fields,
    }


# ── Collateral types (loans.CollateralType) ──────────────────────────────────

NUMBER_FIELDS = {"year_of_manufacture", "mileage"}
DATE_FIELDS = {"insurance_expiry", "tracker_expiry"}

# Every type shows these (MemberCollateral columns; LoanCollateral: valuation = second-hand, custody = status).
STANDARD_FIELDS = [
    {"field": "name", "label": "Name", "input": "text"},
    {"field": "serial_number", "label": "Serial no.", "input": "text"},
    {"field": "value_new", "label": "Value when new", "input": "money"},
    {"field": "value_second_hand", "label": "Second-hand value", "input": "money"},
    {"field": "forced_sale_value", "label": "Forced-sale value", "input": "money",
     "help_text": "What it would fetch in a quick sale — often about 30% of its value."},
    {"field": "status", "label": "Status", "input": "dropdown"},
]


def _input(field):
    return "number" if field in NUMBER_FIELDS else "date" if field in DATE_FIELDS else "text"


def type_fields(collateral_type):
    """The type's built-in fields. Serial no. is standard on every type — a type that
    gives it its own name (land: Title no., electronics: Serial no. / IMEI) keeps it."""
    rows = [{"field": f, "label": l, "required": r, "unique": u, "input": _input(f)}
            for f, l, r, u in COLLATERAL_CORE.get(collateral_type or "other", [])]
    return rows


def serial_label(collateral_type):
    for f, l, *_ in COLLATERAL_CORE.get(collateral_type or "other", []):
        if f == "serial_number":
            return l
    return "Serial no."


def collateral_types(include_inactive=False):
    """Every type with its built-in and custom fields — what all collateral forms render."""
    from loans.models import CollateralType, CustomField
    CollateralType.ensure_builtin()
    types = CollateralType.objects.all()
    if not include_inactive:
        types = types.filter(is_active=True)
    fields = list(CustomField.objects.filter(entity="collateral", is_active=True)
                  .prefetch_related("products").order_by("order", "id"))
    out = []
    for t in types:
        out.append({
            "id": t.id, "key": t.key, "label": t.label, "is_builtin": t.is_builtin, "is_active": t.is_active,
            "order": t.order,
            "forced_sale_pct": t.forced_sale_pct, "lending_pct": t.lending_pct,
            "serial_label": serial_label(t.key),
            "fields": [f for f in type_fields(t.key) if f["field"] != "serial_number"],
            # Fields set up for this type (any product), and fields for every type.
            "custom_field_ids": [f.id for f in fields if f.collateral_type in ("", t.key)],
        })
    return out


def check_member_collateral(data, collateral_type, *, partial=False):
    """
    A client's own collateral item: built-in fields of its type go to `details`,
    the lender's fields (product-wide ones only) to `custom_fields`. Values are
    type-checked; nothing beyond the name is required at registration.
    Returns (details, custom, errors).
    """
    errors = {}
    details_in = data.get("details") or {}
    if not isinstance(details_in, dict):
        return {}, {}, {"details": "Send {field: value}."}
    details = {}
    for f in type_fields(collateral_type):
        key = f["field"]
        if key == "serial_number" or key not in details_in:
            continue
        v = details_in.get(key)
        if isinstance(v, str):
            v = v.strip()
        if v in (None, ""):
            continue
        if key in NUMBER_FIELDS:
            try:
                v = int(str(v).replace(",", ""))
            except ValueError:
                errors[f"details.{key}"] = f"{f['label']} must be a whole number."
                continue
        elif key in DATE_FIELDS:
            try:
                v = datetime.strptime(str(v)[:10], "%Y-%m-%d").date().isoformat()
            except ValueError:
                errors[f"details.{key}"] = f"{f['label']} must be a date."
                continue
        else:
            v = str(v)[:200]
        details[key] = v
    defs = definitions("collateral", None, collateral_type)
    custom, custom_errors = clean_values("collateral", data.get("custom_fields"), defs,
                                         partial=partial, client_level=True)
    errors.update({f"custom_fields.{k}": v for k, v in custom_errors.items()})
    return details, custom, errors
