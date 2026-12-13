"""
Automatic IP bans (added after the 2026-11-19 attack).

Three triggers, each bans the IP across the whole platform:

  1. Scanner: a request for /.env*, /.git, keys, .php, backups, phpMyAdmin
     etc. Nothing legitimate asks for these on a Django app.
     -> banned IP_BAN_SCANNER_DAYS.
  2. Repeated lockout: the same IP locked out by axes IP_BAN_LOCKOUT_LIMIT
     times within 24h (instead of just sitting out the 1-hour cooloff).
     -> banned IP_BAN_ABUSE_DAYS.
  3. Username spray: failed logins for IP_BAN_SPRAY_USERNAMES different
     usernames from one IP within an hour.
     -> banned IP_BAN_ABUSE_DAYS.
  4. Signup abuse (lendpoint.common.abuse_guard): 3 refused trial signups /
     member registrations in an hour (throwaway emails, curl, honeypot).
     -> banned IP_BAN_SIGNUP_ABUSE_DAYS (30).

Triggers 2 and 3 only count email-style usernames (staff/admin logins).
Members log in with phone/ID numbers from mobile data, where thousands
share one carrier-NAT IP — counting their typos would ban a whole carrier
address. Attackers go for admin emails, which this still catches.

Never banned: loopback/private/Docker addresses, Safaricom's callback
ranges, and anything in IP_BAN_ALLOWLIST (env, comma-separated, CIDR ok).

SMS: only triggers 2 and 3 (someone actually trying to log in) SMS the
operator at once. Scanner bans are bots sweeping IP ranges, dozens a day —
they're only counted in the Sunday 22:00 weekly summary
(publicaudit.tasks.weekly_ban_summary), so they don't run up the SMS bill.

Bans live in the BannedIP table (survives restarts) with a Redis cache in
front so checking a request costs one cache read.
"""
import ipaddress
import logging
import os
from datetime import timedelta

from django.conf import settings
from django.core.cache import cache
from django.utils import timezone

logger = logging.getLogger("security.ip_ban")

_CACHE_PREFIX = "ipban:"
_NOT_BANNED_TTL = 300
# Ban reasons that SMS the operator straight away: a human going after logins.
SMS_REASONS = {"repeated_lockout", "username_spray", "signup_abuse"}


def _setting(name, default):
    return getattr(settings, name, default)


def _allowlist():
    from integrations.utils.mpesa_helpers import SAFARICOM_CALLBACK_RANGES

    nets = list(SAFARICOM_CALLBACK_RANGES)
    raw = os.getenv("IP_BAN_ALLOWLIST", "") or ",".join(_setting("IP_BAN_ALLOWLIST", []))
    # The server's own public address, always: a request it makes to itself
    # (e.g. a curl of a scanner path while testing) banned it on 2026-12-04.
    raw = ",".join([raw, *_setting("SERVER_PUBLIC_IPS", [])])
    for item in raw.split(","):
        item = item.strip()
        if item:
            try:
                nets.append(ipaddress.ip_network(item, strict=False))
            except ValueError:
                logger.warning("[IPBan] Bad IP_BAN_ALLOWLIST entry: %s", item)
    return nets + _db_allowlist()


ALLOWLIST_CACHE_KEY = f"{_CACHE_PREFIX}allowlist"


def _db_allowlist():
    """AllowedIP rows (set from the admin Support desk), cached for a minute."""
    raw = cache.get(ALLOWLIST_CACHE_KEY)
    if raw is None:
        from publicaudit.models import AllowedIP
        try:
            raw = _public(lambda: list(AllowedIP.objects.values_list("network", flat=True)))
        except Exception:
            logger.exception("[IPBan] Could not read the allowlist table")
            return []
        cache.set(ALLOWLIST_CACHE_KEY, raw, timeout=60)
    nets = []
    for item in raw:
        try:
            nets.append(ipaddress.ip_network(item, strict=False))
        except ValueError:
            pass
    return nets


def is_protected(ip: str) -> bool:
    """True for addresses that must never be banned."""
    try:
        addr = ipaddress.ip_address(ip)
    except ValueError:
        return True  # unparseable: don't ban what we can't identify
    if addr.is_loopback or addr.is_private or addr.is_link_local or addr.is_unspecified:
        return True
    return any(addr in net for net in _allowlist())


def _public(fn):
    """Run fn in the public schema (the ban table lives there)."""
    from django_tenants.utils import get_public_schema_name, schema_context
    with schema_context(get_public_schema_name()):
        return fn()


def is_banned(ip: str) -> bool:
    if not ip:
        return False
    cached = cache.get(_CACHE_PREFIX + ip)
    if cached is not None:
        return cached == 1

    from publicaudit.models import BannedIP
    from django.db.models import Q

    now = timezone.now()
    ban = _public(lambda: BannedIP.objects.filter(ip_address=ip)
                  .filter(Q(expires_at__isnull=True) | Q(expires_at__gt=now)).first())
    if ban:
        ttl = int((ban.expires_at - now).total_seconds()) if ban.expires_at else 86400
        cache.set(_CACHE_PREFIX + ip, 1, timeout=max(ttl, 1))
        return True
    cache.set(_CACHE_PREFIX + ip, 0, timeout=_NOT_BANNED_TTL)
    return False


def record_blocked(ip: str):
    from django.db.models import F
    from publicaudit.models import BannedIP
    try:
        _public(lambda: BannedIP.objects.filter(ip_address=ip)
                .update(blocked_requests=F("blocked_requests") + 1))
    except Exception:
        pass


def ban(ip: str, reason: str, detail: str = "", days=None) -> bool:
    """Ban ip. Returns True if a new ban was placed (False if protected/already banned)."""
    if not ip or is_protected(ip):
        if ip:
            logger.warning("[IPBan] Would ban protected IP %s (%s: %s) — skipped", ip, reason, detail)
        return False

    from publicaudit.models import BannedIP

    if days is None:
        days = _setting("IP_BAN_ABUSE_DAYS", 3)
    now = timezone.now()
    expires = now + timedelta(days=days) if days else None

    def _write():
        existing = BannedIP.objects.filter(ip_address=ip).first()
        if existing and (existing.expires_at is None or existing.expires_at > now):
            return False
        BannedIP.objects.update_or_create(
            ip_address=ip,
            defaults={"reason": reason, "detail": detail[:2000], "expires_at": expires,
                      "blocked_requests": 0, "created_at": now},
        )
        return True

    created = _public(_write)
    cache.set(_CACHE_PREFIX + ip, 1, timeout=int(days * 86400) if days else 86400)
    if not created:
        return False

    logger.warning("[IPBan] BANNED %s for %s days — %s: %s", ip, days or "∞", reason, detail)
    if reason not in SMS_REASONS:
        return True  # bot scanners: weekly summary only (see module docstring)
    from lendpoint.common.security_alerts import SecurityAlertService
    until = expires.strftime("%d %b") if expires else "permanent"
    SecurityAlertService.alert(
        "auto_ban",
        f"ip={ip} reason={reason} until={until} {detail[:80]} | unban: manage.py unban_ip {ip}",
        key=ip,
    )
    return True


def unban(ip: str) -> bool:
    from publicaudit.models import BannedIP
    deleted, _ = _public(lambda: BannedIP.objects.filter(ip_address=ip).delete())
    cache.delete(_CACHE_PREFIX + ip)
    cache.delete(f"{_CACHE_PREFIX}lockouts:{ip}")
    cache.delete(f"{_CACHE_PREFIX}users:{ip}")
    return bool(deleted)


# ── Escalation counters (fed by accounts/signals.py) ─────────────────────────

def _is_staff_username(username) -> bool:
    return isinstance(username, str) and "@" in username


def note_lockout(ip: str, username: str):
    """axes locked this IP out for a username. Second time in 24h → ban."""
    if not ip or not _is_staff_username(username) or is_protected(ip):
        return
    # axes fires user_locked_out again on every attempt made while the
    # account is already locked — one impatient extra click 12s after the
    # first lockout used to count as the "second lockout" and ban a real
    # client's office IP for 3 days (Basiima, 2026-12-02). Only a fresh
    # lockout, after the previous one for that username has cooled off,
    # counts toward the ban.
    now = timezone.now().timestamp()
    cooloff = settings.AXES_COOLOFF_TIME.total_seconds() if getattr(settings, "AXES_COOLOFF_TIME", None) else 3600
    key = f"{_CACHE_PREFIX}lockouts:{ip}"
    seen = [e for e in (cache.get(key) or []) if isinstance(e, (list, tuple))]
    if any(u == username and now - ts < cooloff for u, ts in seen):
        return
    seen.append((username, now))
    cache.set(key, seen, timeout=86400)
    if len(seen) >= _setting("IP_BAN_LOCKOUT_LIMIT", 2):
        users = sorted({u for u, _ in seen})
        ban(ip, "repeated_lockout", f"{len(seen)} lockouts in 24h: {', '.join(users)[:150]}")


def note_failed_login(ip: str, username: str):
    """A failed login. Many distinct usernames from one IP within an hour → ban."""
    if not ip or not _is_staff_username(username) or is_protected(ip):
        return
    key = f"{_CACHE_PREFIX}users:{ip}"
    users = set(cache.get(key) or [])
    users.add(username.strip().lower())
    cache.set(key, list(users), timeout=3600)
    if len(users) >= _setting("IP_BAN_SPRAY_USERNAMES", 6):
        ban(ip, "username_spray", f"{len(users)} usernames in 1h: {', '.join(sorted(users))[:150]}")
