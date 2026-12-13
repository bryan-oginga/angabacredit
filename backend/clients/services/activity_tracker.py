"""
"Last seen" tracking for the admin portal: when a tenant was last used,
by whom (admin / staff / client / investor) and through which channel
(web / mobile app / USSD).

Throttled per tenant + actor + channel (once per 5 minutes) through the
cache, so a busy tenant doesn't turn every request into a write, and a
client on USSD can't mask a staff login in the same window.
"""
import json
import logging
from datetime import timedelta

from django.core.cache import cache
from django.db.models.expressions import RawSQL
from django.utils import timezone

logger = logging.getLogger(__name__)

THROTTLE = timedelta(minutes=5)

WEB, MOBILE, USSD = "web", "mobile", "ussd"
ADMIN, STAFF, CLIENT, INVESTOR = "admin", "staff", "client", "investor"


def actor_for_role(role):
    if role == "business_admin":
        return ADMIN
    if role == "member":
        return CLIENT
    if role == "investor":
        return INVESTOR
    return STAFF


def record_activity(schema_name, *, actor, channel, user="", blocked=False):
    """
    Note a visit to this tenant. `blocked` means the workspace was
    suspended, so the visit got no further than the paywall. Never raises:
    activity tracking must not break login or a USSD session.
    """
    try:
        key = f"client-activity:{schema_name}:{actor}:{channel}"
        if not cache.add(key, 1, int(THROTTLE.total_seconds())):
            return

        from clients.models.client import Client

        now = timezone.now()
        entry = {f"{actor}:{channel}": {"at": now.isoformat(), "user": user, "blocked": bool(blocked)}}
        Client.objects.filter(schema_name=schema_name).update(
            last_activity_at=now,
            last_activity_actor=actor,
            last_activity_channel=channel,
            last_activity_user=(user or "")[:255],
            last_activity_blocked=bool(blocked),
            # Merge in place, so two pairs written at once don't overwrite each other.
            activity_breakdown=RawSQL(
                "COALESCE(activity_breakdown, '{}'::jsonb) || %s::jsonb", (json.dumps(entry),)
            ),
        )
    except Exception:
        logger.exception("Activity tracking failed for %s", schema_name)
