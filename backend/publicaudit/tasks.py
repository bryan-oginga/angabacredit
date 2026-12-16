"""
Weekly IP-ban summary SMS — Sundays 22:00 EAT (CELERY_BEAT_SCHEDULE).

Scanner bans don't SMS when they happen (publicaudit/services/ip_ban.py);
this one message covers the whole week instead.
"""
from django.conf import settings
import logging
from collections import Counter
from datetime import timedelta

from celery import shared_task
from django.db.models import Q, Sum
from django.utils import timezone

logger = logging.getLogger("security.ip_ban")

REASON_LABELS = {
    "scanner": "scanner bots",
    "repeated_lockout": "repeated lockouts",
    "username_spray": "username sprays",
    "signup_abuse": "fake sign-ups",
    "manual": "manual",
}


def build_weekly_summary(now=None):
    """The SMS text for bans placed in the 7 days before `now`."""
    from django_tenants.utils import get_public_schema_name, schema_context
    from publicaudit.models import BannedIP

    now = now or timezone.now()
    since = now - timedelta(days=7)
    with schema_context(get_public_schema_name()):
        week = BannedIP.objects.filter(created_at__gte=since)
        by_reason = Counter(week.values_list("reason", flat=True))
        blocked = week.aggregate(n=Sum("blocked_requests"))["n"] or 0
        active = BannedIP.objects.filter(Q(expires_at__isnull=True) | Q(expires_at__gt=now)).count()

    total = sum(by_reason.values())
    if not total:
        parts = "no new bans"
    else:
        parts = f"{total} IPs banned (" + ", ".join(
            f"{n} {REASON_LABELS.get(r, r)}" for r, n in by_reason.most_common()) + ")"
    return (f"Weekly ban summary {since:%d %b}-{now:%d %b}: {parts}; "
            f"{blocked} requests blocked since; {active} bans active. "
            "Details: manage.py list_banned_ips")


@shared_task(name="publicaudit.weekly_ban_summary")
def weekly_ban_summary():
    from django_tenants.utils import get_public_schema_name, schema_context
    from lendpoint.common.security_alerts import ALERT_PHONE
    from notifications.services.sms_service import SMSService

    message = build_weekly_summary()
    logger.warning("[IPBan] %s", message)
    try:
        with schema_context(get_public_schema_name()):
            SMSService().send_raw(phone_number=ALERT_PHONE, message=f"[{settings.PLATFORM_NAME} SECURITY] {message}"[:300])
    except Exception:
        logger.exception("[IPBan] Weekly summary SMS failed")
    return message


@shared_task(name="publicaudit.prune_delivery_log")
def prune_delivery_log(days=90):
    """DeliveryLog grows with every SMS/email — keep 90 days, enough for any support question."""
    from datetime import timedelta
    from django.utils import timezone
    from publicaudit.models import DeliveryLog, SecurityAlert
    cutoff = timezone.now() - timedelta(days=days)
    deleted = DeliveryLog.objects.filter(created_at__lt=cutoff).delete()[0]
    deleted += SecurityAlert.objects.filter(created_at__lt=cutoff, resolved_at__isnull=False).delete()[0]
    return {"deleted": deleted}
