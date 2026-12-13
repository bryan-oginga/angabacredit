"""
Activity log writer — "who did what, when", in plain language.

Two ways in:

  1. Watched models (WATCHED below): saving or deleting one writes a row
     automatically, with before → after values for the fields that matter.
     Secrets (M-Pesa keys, passwords, PINs) are recorded as "changed", never
     their values.
  2. log_event(...) for things that aren't a single model edit — logins,
     loan events (mirrored from LoanAuditLog), reconciliation, exports,
     imports.

The person is taken from the current request (ActivityContextMiddleware);
with no request — Celery jobs, M-Pesa callbacks — it's "System". Logging
never breaks the action being logged: every write runs in its own savepoint
and failures are only logged.

Wrap bulk work in `with suppressed():` and write one summary event instead.
"""
import contextvars
import logging
from contextlib import contextmanager
from datetime import date, datetime
from decimal import Decimal

from django.apps import apps
from django.db import connection, models, transaction
from django.db.models.signals import post_delete, post_save, pre_save
from settings.utils import tenant_currency_code as _cur

logger = logging.getLogger("tenantaudit.activity")

_request = contextvars.ContextVar("activity_request", default=None)
_suppressed = contextvars.ContextVar("activity_suppressed", default=False)

SECRET_HINTS = ("secret", "password", "passkey", "token", "pin_", "credential", "api_key", "consumer_key", "private")
ALWAYS_SKIP = {"id", "created_at", "updated_at", "created_by"}
MASK = "••••••"


class ActivityContextMiddleware:
    """Makes the current request (and so the person) visible to model signals."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        token = _request.set(request)
        try:
            return self.get_response(request)
        finally:
            _request.reset(token)


@contextmanager
def suppressed():
    token = _suppressed.set(True)
    try:
        yield
    finally:
        _suppressed.reset(token)


@contextmanager
def acting_as(request):
    """For code that runs outside the middleware but on someone's behalf."""
    token = _request.set(request)
    try:
        yield
    finally:
        _request.reset(token)


def _in_tenant():
    from django_tenants.utils import get_public_schema_name
    return connection.schema_name != get_public_schema_name()


def _client_ip(request):
    xff = request.META.get("HTTP_X_FORWARDED_FOR")
    return (xff.split(",")[0].strip() if xff else request.META.get("REMOTE_ADDR")) or None


def describe_user(user):
    """(tenant_user_id, name, role) for a GlobalUser."""
    try:
        tu = user.tenant_profile
    except Exception:
        tu = None
    if tu is not None:
        return tu.pk, (tu.full_name or getattr(user, "email", "") or "Unknown")[:150], tu.get_role_display()
    return None, (getattr(user, "email", "") or "Unknown")[:150], "Platform admin"


def current_actor():
    """(actor_id, name, role, ip) for whoever is acting now."""
    request = _request.get()
    if request is None:
        return None, "System", "", None
    ip = _client_ip(request)
    user = getattr(request, "user", None)
    if user is None or not getattr(user, "is_authenticated", False):
        path = getattr(request, "path", "") or ""
        name = "M-Pesa" if any(k in path for k in ("mpesa", "c2b", "b2c", "stk")) else "System"
        return None, name, "", ip
    actor_id, name, role = describe_user(user)
    return actor_id, name, role, ip


def log_event(area, action, summary, *, object_type="", object_id="", object_label="", changes=None,
              member_id=None, loan_id=None, actor=None):
    """
    Write one activity row. actor: optional (actor_id, name, role) to use
    instead of the current request's person — e.g. a login attempt.
    """
    if _suppressed.get() or not _in_tenant():
        return None
    try:
        from tenantaudit.models.activity_log import ActivityLog
        actor_id, name, role, ip = current_actor()
        if actor is not None:
            actor_id, name, role = actor
        with transaction.atomic():
            return ActivityLog.objects.create(
                actor_id=actor_id, actor_name=name, actor_role=role or "", ip_address=ip,
                area=area, action=action[:40], summary=summary[:2000], changes=changes or [],
                object_type=object_type[:60], object_id=str(object_id or "")[:64], object_label=(object_label or "")[:255],
                member_id=member_id, loan_id=loan_id,
            )
    except Exception:
        logger.exception("[Activity] could not record: %s", summary[:120])
        return None


# ─────────────────────────────────────────────────────────────────────────────
# Watched models
# ─────────────────────────────────────────────────────────────────────────────

def _safe(fn, obj, default=None):
    try:
        return fn(obj)
    except Exception:
        return default


class Watch:
    """
    area:      ActivityLog.Area value, or a callable(obj) returning one
    noun:      what to call it in a sentence ("client", "loan product")
    label:     callable(obj) → how to name this record
    fields:    {field_name: "Label"}; None = every concrete field (minus skip)
    create / delete: log those too (False for singletons made on first read)
    member / loan:   callable(obj) → member id / loan id, for record history
    log_if:    callable(obj) → False to ignore this record entirely
    """

    def __init__(self, area, noun, label=str, fields=None, skip=(), create=True, delete=True,
                 member=None, loan=None, log_if=None, create_summary=None, system_creates=True):
        self.area, self.noun, self.label = area, noun, label
        self.fields, self.skip = fields, set(skip) | ALWAYS_SKIP
        self.create, self.delete = create, delete
        self.member, self.loan = member, loan
        self.log_if, self.create_summary = log_if, create_summary
        self.system_creates = system_creates

    def area_for(self, obj):
        return self.area(obj) if callable(self.area) else self.area

    def noun_for(self, obj):
        return self.noun(obj) if callable(self.noun) else self.noun

    def tracked(self, model):
        out = []
        for f in model._meta.concrete_fields:
            if self.fields is not None:
                if f.name in self.fields:
                    out.append(f)
            elif f.name not in self.skip and not f.auto_created:
                out.append(f)
        return out

    def field_label(self, f):
        if self.fields and self.fields.get(f.name):
            return self.fields[f.name]
        return str(f.verbose_name).replace("_", " ").capitalize()


def _is_secret(field):
    name = field.name.lower()
    return "encrypted" in type(field).__name__.lower() or any(h in name for h in SECRET_HINTS)


def _display(field, value):
    if value is None or value == "":
        return "—"
    if field.is_relation and field.many_to_one:
        obj = field.related_model._base_manager.filter(pk=value).first()
        return str(obj) if obj is not None else f"#{value}"
    if field.choices:
        return str(dict(field.flatchoices).get(value, value))
    if isinstance(value, bool):
        return "Yes" if value else "No"
    if isinstance(value, Decimal):
        return f"{value:,.2f}"
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(field, models.FileField):
        return str(value).rsplit("/", 1)[-1]
    return str(value)


def _norm(value):
    """Empty file / empty string / None all mean "nothing"; a file compares by name."""
    if hasattr(value, "name") and not isinstance(value, str) and hasattr(value, "storage"):
        value = value.name
    return None if value == "" else value


def _diff(spec, field, old, new):
    """→ list of change dicts (a JSON field can produce several)."""
    old, new = _norm(old), _norm(new)
    if old == new:
        return []
    label = spec.field_label(field)
    if isinstance(old, dict) or isinstance(new, dict):
        old, new = old or {}, new or {}
        return [{"field": f"{field.name}.{k}", "label": f"{label}: {k.replace('_', ' ')}",
                 "old": _display(field, old.get(k)) if not isinstance(old.get(k), (dict, list)) else "…",
                 "new": _display(field, new.get(k)) if not isinstance(new.get(k), (dict, list)) else "…"}
                for k in sorted(set(old) | set(new)) if old.get(k) != new.get(k)]
    if _is_secret(field):
        return [{"field": field.name, "label": label, "old": MASK if old else "—", "new": MASK if new else "—",
                 "masked": True}]
    return [{"field": field.name, "label": label, "old": _display(field, old), "new": _display(field, new)}]


def _record_refs(spec, obj):
    return (_safe(spec.member, obj) if spec.member else None,
            _safe(spec.loan, obj) if spec.loan else None)


def _on_pre_save(sender, instance, raw=False, update_fields=None, **kwargs):
    spec = WATCHED_BY_MODEL.get(sender)
    if spec is None or raw or instance.pk is None or _suppressed.get() or not _in_tenant():
        return
    fields = spec.tracked(sender)
    if update_fields is not None:
        wanted = set(update_fields)
        fields = [f for f in fields if f.name in wanted or f.attname in wanted]
    if not fields:
        return
    try:
        instance._activity_old = sender._base_manager.filter(pk=instance.pk).values(*[f.attname for f in fields]).first()
        instance._activity_fields = fields
    except Exception:
        logger.exception("[Activity] could not read previous values for %s", sender.__name__)


def _on_post_save(sender, instance, created=False, raw=False, **kwargs):
    spec = WATCHED_BY_MODEL.get(sender)
    if spec is None or raw or _suppressed.get() or not _in_tenant():
        return
    if spec.log_if and not _safe(spec.log_if, instance, True):
        return
    member_id, loan_id = _record_refs(spec, instance)
    label = _safe(spec.label, instance, "") or ""
    common = dict(object_type=sender.__name__, object_id=instance.pk, object_label=label,
                  member_id=member_id, loan_id=loan_id)
    if created:
        if not spec.create:
            return
        if not spec.system_creates and current_actor()[0] is None:
            return
        summary = (_safe(spec.create_summary, instance) if spec.create_summary else None) or             f"Added {spec.noun_for(instance)} {label}".strip()
        log_event(spec.area_for(instance), "create", summary, **common)
        return

    old = getattr(instance, "_activity_old", None)
    fields = getattr(instance, "_activity_fields", None)
    instance._activity_old = instance._activity_fields = None
    if not old or not fields:
        return
    changes = []
    for f in fields:
        changes += _diff(spec, f, old.get(f.attname), getattr(instance, f.attname, None))
    if not changes:
        return
    target = f"{spec.noun_for(instance)} {label}".strip()
    if len(changes) == 1 and not changes[0].get("masked"):
        c = changes[0]
        summary = f"Changed {c['label'].lower()} on {target} from {c['old']} to {c['new']}"
    else:
        names = ", ".join(c["label"].lower() for c in changes[:4]) + ("…" if len(changes) > 4 else "")
        summary = f"Updated {target}: {names}"
    log_event(spec.area_for(instance), "update", summary, changes=changes, **common)


def _on_post_delete(sender, instance, **kwargs):
    spec = WATCHED_BY_MODEL.get(sender)
    if spec is None or not spec.delete or _suppressed.get() or not _in_tenant():
        return
    if spec.log_if and not _safe(spec.log_if, instance, True):
        return
    member_id, loan_id = _record_refs(spec, instance)
    label = _safe(spec.label, instance, "") or f"#{instance.pk}"
    log_event(spec.area_for(instance), "delete", f"Deleted {spec.noun_for(instance)} {label}".strip(),
              object_type=sender.__name__, object_id=instance.pk, object_label=label,
              member_id=member_id, loan_id=loan_id)


# ── What's watched ───────────────────────────────────────────────────────────

def _person(tu):
    return (tu.full_name or "").strip() or getattr(tu, "phone_number", "") or f"#{tu.pk}"


def _member_label(m):
    return f"{_person(m.tenant_user)} ({m.membership_number})"


def _tenant_user_member_id(tu):
    profile = getattr(tu, "member_profile", None)
    return profile.pk if profile is not None else None


def _loan_label(loan):
    return f"{loan.application_ref} — {_person(loan.applicant.tenant_user)}"


def _loan_created(loan):
    return (f"Created loan {loan.application_ref} for {_person(loan.applicant.tenant_user)} "
            f"— {_cur()} {loan.principal_amount:,.2f} ({loan.loan_product})")


def _setting(name):
    return lambda obj: name


WATCHED = {
    "members.Member": Watch(
        "client", "client", _member_label,
        fields={"id_number": "ID number", "loan_limit": "Loan limit", "credit_score": "Credit score",
                "is_activated": "Activated", "is_kyc_verified": "KYC verified",
                "registration_fee_paid": "Registration fee paid", "rollover_eligible": "Rollover eligible",
                "overdue_strategy": "Overdue strategy", "city": "City", "town": "Town", "landmark": "Landmark",
                "identification_document": "ID document", "id_document_front": "ID (front)",
                "id_document_back": "ID (back)", "kra_pin": "KRA PIN document",
                "business_licence": "Business licence", "financial_statement": "Financial statement",
                "referred_by": "Referred by", "referred_by_staff": "Brought in by (staff)"},
        member=lambda m: m.pk,
    ),
    "tenant_accounts.TenantUser": Watch(
        lambda tu: "client" if tu.role == "member" else "staff",
        lambda tu: "client" if tu.role == "member" else "staff member", lambda tu: f"{_person(tu)}" + (f" ({tu.get_role_display()})" if tu.role != "member" else ""),
        fields={"first_name": "First name", "middle_name": "Middle name", "last_name": "Last name",
                "phone_number": "Phone number", "email": "Email", "role": "Role", "branch": "Branch",
                "is_active": "Active", "otp_login_enabled": "Two-step login"},
        # A client's own create/delete is logged on the Member record.
        log_if=lambda tu: tu.role != "member" or getattr(tu, "_activity_old", None) is not None,
        member=_tenant_user_member_id,
        create_summary=lambda tu: f"Added staff member {_person(tu)} as {tu.get_role_display()}",
    ),
    "staff.Staff": Watch(
        "staff", "staff member", lambda s: _person(s.tenant_user),
        fields={"job_title": "Job title", "department": "Department", "is_suspended": "Suspended"},
        create=False, delete=False,
    ),
    "loans.LoanApplication": Watch(
        "loan", "loan", _loan_label,
        fields={"principal_amount": "Amount", "loan_product": "Product", "interest_rate": "Interest rate",
                "term_override": "Term", "branch": "Branch", "assigned_officer": "Loan officer",
                "penalty_waived": "Penalty waived", "processing_fee": "Processing fee",
                "legal_fee_rate": "Legal fee rate"},
        loan=lambda l: l.pk, member=lambda l: l.applicant_id, create_summary=_loan_created,
    ),
    "loans.LoanProduct": Watch("product", "loan product", lambda p: p.name),
    "branch.Branch": Watch("branch", "branch", lambda b: b.name),
    "expenses.Expense": Watch(
        "accounting", "expense",
        lambda e: f"{e.category} — {_cur()} {e.amount:,.2f} ({e.incurred_on})", skip={"recorded_by"},
    ),
    "expenses.ExpenseCategory": Watch("accounting", "expense category", lambda c: c.name),
    "staff.MonthlyCollectionTarget": Watch("staff", "collection target"),
    "finance.Account": Watch("accounting", "account", lambda a: f"{a.code} {a.name}", system_creates=False),
    "finance.LedgerSettings": Watch("accounting", "setting", _setting("double-entry books"), delete=False),
    "finance.ReconciliationSettings": Watch("reconciliation", "setting", _setting("approval rule"),
                                            create=False, delete=False),
    "settings.OrganizationProfile": Watch("settings", "setting", _setting("organisation profile"), create=False),
    "settings.FinancialSettings": Watch("settings", "setting", _setting("financial settings"), create=False),
    "settings.GovernanceSettings": Watch("settings", "setting", _setting("governance settings"), create=False),
    "settings.LocalizationSettings": Watch("settings", "setting", _setting("localisation settings"), create=False),
    "settings.NotificationPreferences": Watch("settings", "setting", _setting("notification preferences"), create=False),
    "settings.NotificationEventPreference": Watch("settings", "notification", create=False),
    "settings.TenantFeatures": Watch("settings", "setting", _setting("plan features"), create=False, delete=False,
                                     fields={"features": "Feature", "labels": "Label"}),
    "integrations.TenantMpesaConfig": Watch("integration", "M-Pesa setup", _setting(""), skip={"tenant"}),
    "integrations.SMSConfig": Watch("integration", "SMS setup", _setting(""), skip={"tenant"}),
    "integrations.USSDProviderConfig": Watch("integration", "USSD setup", _setting(""), skip={"tenant"}),
    "integrations.TenantKcbBuniConfig": Watch("integration", "KCB Buni setup", _setting(""), skip={"tenant"}),
}

WATCHED_BY_MODEL = {}


# ── Event mirrors: readable logs other parts of the system already write ─────

def _on_loan_audit(sender, instance, created=False, raw=False, **kwargs):
    if not created or raw:
        return
    loan = instance.loan
    actor = None
    if current_actor()[0] is None and instance.performed_by:
        actor = (None, instance.performed_by[:150], "")
    summary = instance.description or instance.get_event_type_display()
    cur = _cur() if instance.amount is not None else ""
    if instance.amount is not None and cur not in summary:
        summary = f"{summary} ({cur} {instance.amount:,.2f})"
    log_event("loan", instance.event_type, summary, object_type="LoanApplication", object_id=loan.pk,
              object_label=_safe(_loan_label, loan, ""), loan_id=loan.pk, member_id=loan.applicant_id, actor=actor)


def _on_recon_pre_save(sender, instance, **kwargs):
    instance._activity_status = (sender._base_manager.filter(pk=instance.pk).values_list("status", flat=True).first()
                                 if instance.pk else None)


def _on_recon_action(sender, instance, created=False, raw=False, **kwargs):
    if raw:
        return
    previous = getattr(instance, "_activity_status", None)
    what = f"{instance.get_kind_display().lower()} — {_cur()} {instance.amount:,.2f}"
    member = instance.to_member_id or instance.from_member_id
    loan = instance.to_loan_id
    # A new request is logged by reconciliation_service (only when it waits
    # for approval); here: the outcome.
    if created or instance.status == previous or instance.status not in ("done", "rejected"):
        return
    if instance.status == "done":
        approved = instance.decided_by_id and instance.decided_by_id != instance.requested_by_id
        who = f" (requested by {instance.requested_by.full_name}, approved)" if approved and instance.requested_by else ""
        summary = f"{instance.get_kind_display()} — {_cur()} {instance.amount:,.2f}{who}. {instance.result} Reason: {instance.reason}"
    else:
        summary = f"Turned down: {what}" + (f". {instance.decision_note}" if instance.decision_note else "")
    action = instance.status
    log_event("reconciliation", action, summary, object_type="ReconciliationAction", object_id=instance.pk,
              object_label=f"#{instance.pk}", member_id=member, loan_id=loan)


def _on_journal(sender, instance, created=False, raw=False, **kwargs):
    if not created or raw or instance.source_type not in ("manual", "transfer", "capital"):
        return
    verb = "Reversed journal" if instance.reversal_of_id else "Posted journal"
    log_event("accounting", "journal", f"{verb}: {instance.memo}", object_type="JournalEntry",
              object_id=instance.pk, object_label=instance.reference or f"#{instance.pk}")


def connect():
    """Called once from TenantauditConfig.ready()."""
    for key, spec in WATCHED.items():
        try:
            model = apps.get_model(key)
        except LookupError:
            logger.warning("[Activity] watched model %s not found", key)
            continue
        WATCHED_BY_MODEL[model] = spec
        pre_save.connect(_on_pre_save, sender=model, dispatch_uid=f"activity_pre_{key}")
        post_save.connect(_on_post_save, sender=model, dispatch_uid=f"activity_post_{key}")
        post_delete.connect(_on_post_delete, sender=model, dispatch_uid=f"activity_del_{key}")

    post_save.connect(_on_loan_audit, sender=apps.get_model("loans.LoanAuditLog"), dispatch_uid="activity_loan_audit")
    recon = apps.get_model("finance.ReconciliationAction")
    pre_save.connect(_on_recon_pre_save, sender=recon, dispatch_uid="activity_recon_pre")
    post_save.connect(_on_recon_action, sender=recon, dispatch_uid="activity_recon_post")
    post_save.connect(_on_journal, sender=apps.get_model("finance.JournalEntry"), dispatch_uid="activity_journal")
