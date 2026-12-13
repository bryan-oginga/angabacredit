import logging

from axes.signals import user_locked_out
from django.contrib.auth.signals import user_login_failed
from django.dispatch import receiver

logger = logging.getLogger("security.alerts")


@receiver(user_locked_out)
def alert_on_lockout(sender, request, username, ip_address, **kwargs):
    """
    django-axes' own lockout event carried no visibility beyond the log
    line it already writes — a locked-out brute-force attempt against
    /super-admin/ (or any authenticate() caller) was only ever seen by
    someone who happened to grep the logs. Reuses SecurityAlertService
    (used elsewhere for forged C2B callbacks/OTP lockouts) rather than
    adding a second alerting mechanism.

    Deliberately swallows any failure here (missing/broken alert module,
    SMS provider down, etc.) — this fires from inside axes' own
    login-failure handling, itself inside authenticate()'s call stack, so
    an exception here would turn a clean lockout response into a 500 on
    the caller's actual login attempt.
    """
    try:
        from lendpoint.common.security_alerts import SecurityAlertService

        SecurityAlertService.alert(
            event="account_lockout",
            detail=f"username={username} ip={ip_address}",
            key=f"{username}:{ip_address}",
        )
    except Exception:
        logger.exception(
            "Failed to send lockout alert for username=%s ip=%s", username, ip_address,
        )

    # A second lockout from the same IP → ban it instead of another 1-hour
    # cooloff (publicaudit/services/ip_ban.py).
    try:
        from publicaudit.services.ip_ban import note_lockout
        note_lockout(ip_address, username)
    except Exception:
        logger.exception("IP-ban escalation failed for lockout ip=%s", ip_address)


@receiver(user_login_failed)
def track_username_spray(sender, credentials, request=None, **kwargs):
    """One IP failing logins for many different emails → ban (ip_ban.py)."""
    if request is None:
        return
    try:
        from lendpoint.common.client_ip import get_client_ip
        from publicaudit.services.ip_ban import note_failed_login

        username = credentials.get("email") or credentials.get("username") or ""
        note_failed_login(get_client_ip(request), username)
    except Exception:
        logger.exception("IP-ban spray tracking failed")
