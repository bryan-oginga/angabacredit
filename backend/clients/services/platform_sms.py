"""
Count of, and cap on, SMS a client sends on LendPoint's own SMS account.

A client with their own SMS gateway (integrations.SMSConfig) pays for their
own messages and is never capped, unless Client.sms_billing is "monthly".
Everyone else sends on the platform account. Paying Kenyan clients are billed
for every unit (billing.sms_billing), so for them the cap isn't a free
allowance but a limit on how much they can run up:

  - trial:  PLATFORM_SMS_TRIAL_LIMIT units for the whole trial (default 50)
  - paying, billed for SMS, with their own sender ID: no cap (limit None)
  - other paying: PLATFORM_SMS_MONTHLY_LIMIT units a month (default 500)
  - Client.platform_sms_limit, set from the admin panel, replaces any of these.

Units are SMS segments (a 200-character message is 2). Sign-in codes, OTPs
and staff passwords always go out — capping them would lock people out — but
still count. At 80% the client's admins get a warning; at the cap, a notice
telling them to add their own SMS account. Each is sent once per period.
"""
import logging
from dataclasses import dataclass

from django.conf import settings
from django.db import connection, transaction
from django.db.models import F
from django.utils import timezone
from django_tenants.utils import get_public_schema_name

logger = logging.getLogger("clients.platform_sms")

WARN_AT = 0.8


class PlatformSMSLimitReached(Exception):
    """This client has used its SMS allowance on LendPoint's account."""

    def __init__(self, allowance):
        self.allowance = allowance
        super().__init__(
            f"SMS limit reached: {allowance.used}/{allowance.limit} units on LendPoint's SMS account "
            f"({allowance.period_label}). Contact LendPoint to raise it, or add your own SMS account under Integrations."
        )


@dataclass
class Allowance:
    client_id: int
    trial: bool
    period: str
    limit: int | None   # None = no cap
    used: int

    @property
    def remaining(self):
        return None if self.limit is None else max(0, self.limit - self.used)

    @property
    def period_label(self):
        return "free trial allowance" if self.trial else f"monthly limit for {self.period}"

    def as_dict(self):
        return {"on_platform": True, "trial": self.trial, "period": self.period,
                "period_label": self.period_label, "limit": self.limit,
                "used": self.used, "remaining": self.remaining}


def trial_limit():
    return int(getattr(settings, "PLATFORM_SMS_TRIAL_LIMIT", 50))


def monthly_limit():
    return int(getattr(settings, "PLATFORM_SMS_MONTHLY_LIMIT", 500))


def is_trial(client):
    sub = getattr(client, "subscription", None)
    try:
        if sub is not None:
            return bool(sub.is_trial)
    except Exception:
        pass
    # No subscription yet: a fresh signup on its trial.
    return bool(client.trial_ends_at)


def current_client():
    """The Client for the current tenant schema, or None in the public schema."""
    schema = connection.schema_name
    if schema == get_public_schema_name():
        return None
    from clients.models import Client
    return Client.objects.select_related("subscription").filter(schema_name=schema).first()


def allowance_for(client):
    from clients.models import PlatformSMSUsage
    trial = is_trial(client)
    period = "trial" if trial else timezone.localdate().strftime("%Y-%m")
    if client.sms_billing == client.SMSBilling.WALLET and not trial:
        limit = 0   # they pay for their own SMS: nothing but codes on our account
    elif client.platform_sms_limit is not None:
        limit = client.platform_sms_limit
    else:
        limit = default_limit(client)
    used = (PlatformSMSUsage.objects.filter(client=client, period=period)
            .values_list("units", flat=True).first()) or 0
    return Allowance(client.pk, trial, period, limit, used)


def _uncapped(client):
    """Sends under its own sender ID and pays for every SMS (so never a trial or a USD client)."""
    from billing.sms_billing import is_billable
    return bool(client.sms_sender_id) and is_billable(client)


def default_limit(client):
    """The limit with no custom one set; None = no cap."""
    if is_trial(client):
        return trial_limit()
    return None if _uncapped(client) else monthly_limit()


def current_allowance():
    """Allowance for the current tenant, or None when they use their own SMS account."""
    if _has_own_gateway():
        return None
    client = current_client()
    return allowance_for(client) if client else None


def _has_own_gateway():
    if connection.schema_name == get_public_schema_name():
        return True
    from integrations.models.sms_configs import SMSConfig
    return SMSConfig.objects.exists() and not billed_monthly()


def billed_monthly():
    """Set to "Bill monthly": send on LendPoint's account even if they have a gateway saved."""
    client = current_client()
    return client is not None and client.sms_billing == client.SMSBilling.MONTHLY


def current_sender_id():
    """This client's sender ID on LendPoint's SMS account, or ""."""
    client = current_client()
    return client.sms_sender_id if client is not None else ""


def consume(units, essential=False):
    """
    Reserve `units` on the current tenant's platform allowance before an SMS
    goes out. Raises PlatformSMSLimitReached when it doesn't fit (unless
    essential). Returns the reservation to pass to refund() if sending
    fails, or None when nothing is counted (public schema / no client).
    """
    from clients.models import PlatformSMSUsage

    client = current_client()
    if client is None:
        return None
    allowance = allowance_for(client)
    units = max(1, int(units))

    PlatformSMSUsage.objects.get_or_create(client=client, period=allowance.period)
    qs = PlatformSMSUsage.objects.filter(client=client, period=allowance.period)
    # One conditional UPDATE, so parallel senders can't overshoot the cap.
    if essential or allowance.limit is None:
        qs.update(units=F("units") + units)
    elif not qs.filter(units__lte=allowance.limit - units).update(units=F("units") + units):
        allowance.used = qs.values_list("units", flat=True).first() or 0
        _notify_once(client, allowance, "limit_reached")
        raise PlatformSMSLimitReached(allowance)

    used = qs.values_list("units", flat=True).first() or 0
    allowance.used = used
    if allowance.limit is None:
        pass   # no cap to warn about
    elif used >= allowance.limit:
        _notify_once(client, allowance, "limit_reached")
    elif used >= allowance.limit * WARN_AT:
        _notify_once(client, allowance, "warning")
    return (client.pk, allowance.period, units)


def refund(reservation):
    """Give back units reserved for an SMS the gateway didn't accept."""
    if not reservation:
        return
    from clients.models import PlatformSMSUsage
    client_id, period, units = reservation
    PlatformSMSUsage.objects.filter(client_id=client_id, period=period, units__gte=units) \
        .update(units=F("units") - units)


def _notify_once(client, allowance, kind):
    from clients.models import PlatformSMSUsage
    if client.sms_billing == client.SMSBilling.WALLET:
        return   # a code went out on our account; they have no limit to hear about
    field = "limit_reached_at" if kind == "limit_reached" else "warned_at"
    claimed = PlatformSMSUsage.objects.filter(
        client=client, period=allowance.period, **{f"{field}__isnull": True},
    ).update(**{field: timezone.now()})
    if not claimed:
        return
    logger.warning("[PlatformSMS] %s for %s: %s/%s (%s)", kind, client.schema_name,
                   allowance.used, allowance.limit, allowance.period)
    try:
        from clients.tasks.platform_sms_limit import notify_platform_sms_limit
        schema = client.schema_name
        payload = {**allowance.as_dict(), "kind": kind}
        transaction.on_commit(lambda: notify_platform_sms_limit.delay(client.pk, schema, payload))
    except Exception:
        logger.exception("[PlatformSMS] could not queue the %s notice for %s", kind, client.schema_name)
