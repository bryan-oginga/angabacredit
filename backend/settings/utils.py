from zoneinfo import ZoneInfo

from django.utils import timezone as dj_timezone


def get_tenant_timezone_name(default: str = "Africa/Nairobi") -> str:
    """
    Return the configured timezone name for the CURRENT schema
    (LocalizationSettings.timezone). Must be called after the tenant schema
    is already set (connection.set_tenant() / schema_context()) — works
    equally from an HTTP request, a Celery task, or a webhook callback,
    none of which necessarily ran through APITenantMiddleware.
    """
    from settings.models.localization_settings import LocalizationSettings

    try:
        tz_name = LocalizationSettings.objects.values_list("timezone", flat=True).first()
    except Exception:
        tz_name = None
    return tz_name or default


def tenant_localdate(dt=None):
    """
    Return the calendar date of `dt` (default: now) in the current tenant's
    configured local timezone.

    Use this instead of `timezone.now().date()` / `some_datetime.date()`
    whenever a disbursement date, due date, or repayment-schedule start date
    is derived from a UTC-aware datetime. `.date()` on a UTC-aware datetime
    returns the UTC calendar day, which is a day behind the tenant's actual
    local day for any disbursement made in the early-morning hours — that
    off-by-one silently propagates into due_date and the whole repayment
    schedule.
    """
    dt = dt or dj_timezone.now()
    return dj_timezone.localtime(dt, timezone=ZoneInfo(get_tenant_timezone_name())).date()


def ensure_localization_settings(client=None):
    """
    The current schema's LocalizationSettings row, created on first use in
    the market of the workspace owner's phone (a +256 signup starts on UGX,
    Kampala time and +256 phones) rather than always Kenya. Rows saved
    before countries existed get their country from their currency. `client` defaults
    to connection.tenant; without a phone it falls back to Kenya.
    """
    from django.db import connection
    from settings.models.localization_settings import (
        LocalizationSettings, localization_defaults, country_for_phone,
    )
    client = client or getattr(connection, "tenant", None)
    iso = country_for_phone(getattr(client, "phone_number", None))
    loc, _ = LocalizationSettings.objects.get_or_create(id=1, defaults=localization_defaults(iso))
    return loc


def _public_schema():
    from django.db import connection
    from django_tenants.utils import get_public_schema_name
    return connection.schema_name == get_public_schema_name()


def tenant_currency_code(default: str = "KES") -> str:
    """The current tenant's ISO currency code (e.g. "KES", "UGX") for messages."""
    if _public_schema():
        return default
    from settings.models.localization_settings import LocalizationSettings
    try:
        return LocalizationSettings.objects.values_list("currency_code", flat=True).first() or default
    except Exception:
        return default


def tenant_currency_symbol(default: str = "KSh") -> str:
    """The current tenant's currency symbol (e.g. "KSh", "USh", "FBu")."""
    if _public_schema():
        return default
    from settings.models.localization_settings import LocalizationSettings
    try:
        loc = LocalizationSettings.objects.first()
    except Exception:
        loc = None
    return loc.currency_symbol if loc else default


def counts_due_date():
    """GovernanceSettings.count_due_date for the current tenant (False if unset)."""
    try:
        from settings.models.governance_settings import GovernanceSettings
        gov = GovernanceSettings.objects.only("count_due_date").first()
        return bool(gov and gov.count_due_date)
    except Exception:
        return False


def days_past_due(due, today=None, inclusive=None):
    """Whole days a due date is behind `today` (0 if not yet past). With the organisation's
    "count the due date" setting, the due date itself is day 1: due 26 Nov → 7 on 2 Dec."""
    if not due:
        return 0
    today = today or tenant_localdate()
    if due >= today:
        return 0
    if inclusive is None:
        inclusive = counts_due_date()
    return (today - due).days + (1 if inclusive else 0)

