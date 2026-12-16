"""
Best-effort SMS alerting for security-relevant events — forged/rejected
M-Pesa callbacks, OTP brute-force lockouts, and (as more get wired in)
other signals of malicious probing rather than ordinary user error.

Always sent via the platform's own Intouch VAS/BRILIOTECH sender (forces
public-schema config — see SMSService._get_system_config), never a
tenant's own SMS account or billing: this alert is for the platform
operator, not tenant-facing, regardless of which tenant's schema the
triggering request happened in.

Deduped per (event, key) for COOLDOWN_SECONDS so a sustained attack can't
turn this into its own flood of SMS traffic — the first occurrence in a
window always alerts immediately; repeats within the window are logged
only. A real attack is rarely one request, and every one of those repeats
is already visible in the logs — the SMS's job is just to get a human
looking, once, promptly.
"""
import logging
import re

from django.conf import settings
from django.core.cache import cache

logger = logging.getLogger("security.alerts")

ALERT_PHONE = "0799043853"
COOLDOWN_SECONDS = 900  # 15 minutes per distinct (event, key)

# Serious enough to also PHONE the operator (lendpoint.common.security_call),
# since attacks tend to land overnight and an SMS doesn't wake anyone.
# Value = what the call says.
CALL_EVENTS = {
    "auto_ban": "An attacker's I P address was banned",
    "Signup quota reached": "A flood of sign ups was blocked",
    "Suspicious signup": "A suspicious new workspace was just created",
    "Login OTP brute-force lockout": "Someone with a correct password kept guessing a login code",
    "Disbursement OTP lockout": "Someone kept guessing a loan disbursement code",
    "C2B forged source": "A forged M-Pesa payment notification was blocked",
    "C2B shortcode mismatch": "An M-Pesa payment notification for the wrong paybill was blocked",
}


_IP_RE = re.compile(r"\bip=([0-9a-fA-F:.]+)")
_USER_RE = re.compile(r"\busername=([^\s|]+)")


def _record(event, detail, suppressed):
    """Keep the alert for the admin Support desk. Never raises."""
    try:
        import ipaddress
        from django_tenants.utils import schema_context, get_public_schema_name
        from publicaudit.models import SecurityAlert

        ip = (_IP_RE.search(detail) or [None, None])[1]
        try:
            ip = str(ipaddress.ip_address(ip)) if ip else None
        except ValueError:
            ip = None
        username = (_USER_RE.search(detail) or [None, ""])[1]
        with schema_context(get_public_schema_name()):
            SecurityAlert.objects.create(event=event[:60], detail=detail[:2000], ip=ip,
                                         username=username[:255], suppressed=suppressed)
    except Exception:
        logger.exception("[SecurityAlert] Failed to store alert event=%s", event)


class SecurityAlertService:

    @staticmethod
    def alert(event: str, detail: str, key: str = "", call: bool | None = None):
        """SMS the operator (and, for CALL_EVENTS or call=True, phone them)."""
        safe_event = event.replace(" ", "_")
        safe_key = key.replace(" ", "_")
        cache_key = f"security_alert_cooldown:{safe_event}:{safe_key}"
        if cache.get(cache_key):
            logger.warning("[SecurityAlert] (suppressed, in cooldown) %s | %s", event, detail)
            _record(event, detail, suppressed=True)
            return
        _record(event, detail, suppressed=False)
        # Set before sending — if the SMS call itself hangs/retries, we
        # don't want overlapping triggers to all queue up their own sends.
        cache.set(cache_key, True, timeout=COOLDOWN_SECONDS)

        logger.warning("[SecurityAlert] %s | %s", event, detail)

        try:
            from django_tenants.utils import schema_context, get_public_schema_name
            from notifications.services.sms_service import SMSService

            with schema_context(get_public_schema_name()):
                SMSService().send_raw(
                    phone_number=ALERT_PHONE,
                    message=f"[{settings.PLATFORM_NAME} SECURITY] {event}: {detail}"[:300],
                )
        except Exception:
            # Alerting must never be why the caller's own request handling
            # breaks — this fires from inside webhook/auth code paths that
            # must keep returning a normal response either way.
            logger.exception("[SecurityAlert] Failed to send alert SMS for event=%s", event)

        if call if call is not None else event in CALL_EVENTS:
            _call_in_background(event)


def _call_in_background(event):
    """Place the call off the request thread (the provider call can take seconds)."""
    try:
        import threading
        from lendpoint.common.security_call import call_configured, place_call
        if not call_configured():
            return
        what = CALL_EVENTS.get(event, event.replace("_", " "))
        spoken = f"{settings.PLATFORM_NAME} security alert. {what}. Check your S M S for details."
        threading.Thread(target=place_call, args=(spoken,), daemon=True).start()
    except Exception:
        logger.exception("[SecurityAlert] Failed to start alert call for event=%s", event)
