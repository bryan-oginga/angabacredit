"""
Lifting login lockouts once someone proves who they are.

django-axes pauses a username for AXES_COOLOFF_TIME (1 hour) after
AXES_FAILURE_LIMIT wrong passwords. A password reset proves the person owns
the account's email or phone, so it should let them straight back in — before
this, a reset didn't touch the lockout and the new password kept "failing"
for the rest of the hour (Nyambura, 2026-12-06: reset twice, still locked out,
gave up).

Also forgets the IP-ban escalation's record of that lockout (publicaudit
ip_ban.note_lockout bans an IP after two fresh lockouts in a day), so a
person who struggled, reset and got in isn't one slip away from an IP ban.
"""
import logging

from django.core.cache import cache

logger = logging.getLogger("accounts")


def login_usernames(user):
    """Every username axes may have recorded for this user: email (web) and phone (app)."""
    names = {getattr(user, "email", None), getattr(user, "phone_number", None)}
    phone = getattr(user, "phone_number", None) or ""
    if phone.startswith("+"):
        names.add(phone[1:])
    return {n.strip() for n in names if n and str(n).strip()}


def clear_login_lockouts(user, ip: str = "") -> int:
    """Remove axes lockouts for user (all IPs). Never raises."""
    removed = 0
    try:
        from axes.utils import reset
        for name in login_usernames(user):
            removed += reset(username=name) or 0
            if name != name.lower():
                removed += reset(username=name.lower()) or 0
    except Exception:
        logger.exception("[Lockout] Could not clear axes lockouts for user=%s", getattr(user, "pk", "?"))

    if ip:
        try:
            from publicaudit.services.ip_ban import _CACHE_PREFIX
            key = f"{_CACHE_PREFIX}lockouts:{ip}"
            names = {n.lower() for n in login_usernames(user)}
            seen = [e for e in (cache.get(key) or [])
                    if not (isinstance(e, (list, tuple)) and str(e[0]).lower() in names)]
            cache.set(key, seen, timeout=86400)
        except Exception:
            logger.exception("[Lockout] Could not clear ip-ban lockout record")

    if removed:
        logger.info("[Lockout] Cleared %s lockout record(s) for user=%s after password reset",
                    removed, getattr(user, "pk", "?"))
    return removed
