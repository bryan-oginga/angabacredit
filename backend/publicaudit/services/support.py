"""
Support desk (admin portal → Support): the login/lockout/ban fixes that
used to need SSH + manage.py — look a person up across every tenant, see
why they can't get in, and fix it.

Every function here runs from a public-schema admin request; anything
tenant-side is done inside schema_context(<their tenant>).
"""
import logging
from datetime import timedelta

from django.conf import settings
from django.core.cache import cache
from django.db.models import Q
from django.utils import timezone
from django_tenants.utils import schema_context

from publicaudit.services import ip_ban

logger = logging.getLogger("security.support")

MAX_RESULTS = 20


# ── Lookup ───────────────────────────────────────────────────────────────────

def _cooloff():
    value = getattr(settings, "AXES_COOLOFF_TIME", None)
    return value if isinstance(value, timedelta) else timedelta(hours=1)


def _identifiers(user):
    """The strings axes may have recorded as this person's username."""
    return [v for v in (user.email, user.phone_number) if v]


def _attempts(user):
    """axes failure rows for this person, newest first, with a live 'locked' flag."""
    from axes.models import AccessAttempt
    ids = _identifiers(user)
    if not ids:
        return []
    q = Q()
    for v in ids:
        q |= Q(username__iexact=v)
    limit = getattr(settings, "AXES_FAILURE_LIMIT", 5)
    since = timezone.now() - _cooloff()
    return [
        {
            "ip": a.ip_address,
            "failures": a.failures_since_start,
            "last_attempt": a.attempt_time,
            "locked": a.failures_since_start >= limit and a.attempt_time >= since,
            "unlocks_at": (a.attempt_time + _cooloff()) if a.failures_since_start >= limit else None,
        }
        for a in AccessAttempt.objects.filter(q).order_by("-attempt_time")[:20]
    ]


def _recent_ips(user, attempts):
    from axes.models import AccessLog
    ips = [a["ip"] for a in attempts if a["ip"]]
    ids = _identifiers(user)
    if ids:
        q = Q()
        for v in ids:
            q |= Q(username__iexact=v)
        ips += list(AccessLog.objects.filter(q).order_by("-attempt_time")
                    .values_list("ip_address", flat=True)[:10])
    seen, out = set(), []
    for ip in ips:
        if ip and ip not in seen:
            seen.add(ip)
            out.append(ip)
    return out


def _bans_for(user, ips):
    from publicaudit.models import BannedIP
    now = timezone.now()
    q = Q(ip_address__in=ips)
    if user.email:
        q |= Q(detail__icontains=user.email)
    return [
        _ban_dict(b) for b in BannedIP.objects.filter(q).filter(Q(expires_at__isnull=True) | Q(expires_at__gt=now))
    ]


def _ban_dict(b):
    return {
        "ip": b.ip_address, "reason": b.reason, "reason_label": b.get_reason_display(),
        "detail": b.detail, "created_at": b.created_at, "expires_at": b.expires_at,
        "blocked_requests": b.blocked_requests,
    }


def _code_limits(user):
    """Which short-lived code limits are currently set for this person (Redis)."""
    from accounts.services.pin_login_service import CODES_PER_PHONE_PER_HOUR
    out = {}
    sends = cache.get(f"login_otp_sends:{user.tenant_schema}:{user.pk}")
    if sends:
        out["login_codes_sent_this_hour"] = sends
    if cache.get(f"login_otp_last:{user.tenant_schema}:{user.pk}"):
        out["login_code_resend_cooldown"] = True
    if user.phone_number:
        pin = cache.get(f"pin_login_count:{user.phone_number}") or 0
        if pin:
            out["app_codes_sent_this_hour"] = pin
            out["app_codes_limit_hit"] = pin >= CODES_PER_PHONE_PER_HOUR
    if cache.get(f"pwreset_otp:{user.tenant_schema}:{user.pk}"):
        out["app_password_reset_code_pending"] = True
    return out


def _client_for(schema):
    from clients.models import Client
    return Client.objects.filter(schema_name=schema).only(
        "id", "schema_name", "organization_name", "subdomain", "status").first()


def _profile(user, client):
    """TenantUser view of this person inside their tenant, or None."""
    from tenant_accounts.models.tenant_user import TenantUser
    if not client:
        return None
    with schema_context(client.schema_name):
        tu = TenantUser.objects.filter(user_id=user.pk).first()
        if not tu:
            return None
        now = timezone.now()
        return {
            "tenant_user_id": tu.pk,
            "name": tu.full_name,
            "role": tu.role,
            "role_display": tu.get_role_display(),
            "is_active": tu.is_active,
            "pin_locked": bool(tu.pin_locked_until and tu.pin_locked_until > now) or tu.pin_needs_reset,
            "pin_locked_until": tu.pin_locked_until if tu.pin_locked_until and tu.pin_locked_until > now else None,
            "pin_needs_reset": tu.pin_needs_reset,
        }


def lookup(query: str):
    """Everyone matching an email or phone, across all tenants, with their access state."""
    from accounts.models import GlobalUser

    query = (query or "").strip()
    if len(query) < 3:
        return []
    users = list(GlobalUser.objects.find_candidates_for_identity_login(query).order_by("-last_login")[:MAX_RESULTS])
    if not users and "@" not in query:
        # Partial phone/email fragments, so "646521" still finds +256770646521.
        users = list(GlobalUser.objects.filter(tenant_schema__isnull=False)
                     .filter(Q(phone_number__icontains=query) | Q(email__icontains=query))
                     .order_by("-last_login")[:MAX_RESULTS])

    results = []
    for u in users:
        client = _client_for(u.tenant_schema)
        attempts = _attempts(u)
        ips = _recent_ips(u, attempts)
        results.append({
            "id": u.pk,
            "email": u.email,
            "phone_number": u.phone_number,
            "first_name": u.first_name,
            "last_name": u.last_name,
            "is_active": u.is_active,
            "last_login": u.last_login,
            "date_joined": u.date_joined,
            "must_change_password": u.must_change_password,
            "client": {
                "id": client.id, "name": client.organization_name, "schema": client.schema_name,
                "subdomain": client.subdomain, "status": client.status,
            } if client else None,
            "profile": _profile(u, client),
            "attempts": attempts,
            "locked": any(a["locked"] for a in attempts),
            "recent_ips": ips,
            "bans": _bans_for(u, ips),
            "code_limits": _code_limits(u),
            "deliveries": deliveries_for(u),
        })
    return results


def get_user(user_id):
    from accounts.models import GlobalUser
    return GlobalUser.objects.filter(pk=user_id, tenant_schema__isnull=False).first()


# ── Actions ──────────────────────────────────────────────────────────────────

def unlock(user):
    """
    Clear everything that stops this person signing in: axes failures, the
    IP bans their lockouts caused, the app PIN lock. Returns what was done.
    """
    from axes.models import AccessAttempt
    from publicaudit.models import BannedIP

    attempts = _attempts(user)
    ips = _recent_ips(user, attempts)

    q = Q()
    for v in _identifiers(user):
        q |= Q(username__iexact=v)
    cleared = AccessAttempt.objects.filter(q).delete()[0] if q else 0

    # Only bans this person's own lockouts caused, never a scanner ban that
    # happens to share an office IP.
    unbanned = []
    own = Q(reason__in=[BannedIP.Reason.REPEATED_LOCKOUT, BannedIP.Reason.USERNAME_SPRAY])
    match = Q(ip_address__in=ips)
    if user.email:
        match |= Q(detail__icontains=user.email)
    for b in BannedIP.objects.filter(own & match):
        if ip_ban.unban(b.ip_address):
            unbanned.append(b.ip_address)

    pin_cleared = False
    client = _client_for(user.tenant_schema)
    if client:
        from tenant_accounts.models.tenant_user import TenantUser
        with schema_context(client.schema_name):
            tu = TenantUser.objects.filter(user_id=user.pk).first()
            if tu and (tu.pin_attempts or tu.pin_locked_until or tu.pin_lockouts):
                tu.pin_attempts, tu.pin_locked_until, tu.pin_lockouts = 0, None, 0
                tu.save(update_fields=["pin_attempts", "pin_locked_until", "pin_lockouts"])
                pin_cleared = True

    return {"attempts_cleared": cleared, "unbanned_ips": unbanned, "pin_lock_cleared": pin_cleared}


def clear_codes(user):
    """Drop the per-hour code caps and pending codes so they can request a fresh one."""
    keys = [
        f"login_otp_sends:{user.tenant_schema}:{user.pk}",
        f"login_otp_last:{user.tenant_schema}:{user.pk}",
        f"pwreset_otp:{user.tenant_schema}:{user.pk}",
    ]
    if user.phone_number:
        keys.append(f"pin_login_count:{user.phone_number}")
    cache.delete_many(keys)
    return {"cleared": len(keys)}


class SupportError(Exception):
    pass


def _staff_profile(user):
    from tenant_accounts.models.tenant_user import TenantUser
    client = _client_for(user.tenant_schema)
    if not client:
        raise SupportError("This account's organisation no longer exists.")
    return client, TenantUser


def resend_credentials(user):
    """New password by email + SMS (staff only), after unlocking them."""
    from staff.services.credentials import send_new_credentials

    client, TenantUser = _staff_profile(user)
    unlocked = unlock(user)
    with schema_context(client.schema_name):
        tu = TenantUser.objects.filter(user_id=user.pk).select_related("user").first()
        if tu is None:
            raise SupportError("No profile for this person in their organisation.")
        if tu.role == "member":
            raise SupportError("Clients sign in to the app with a PIN — use Unlock, then they reset the PIN in the app.")
        sent = send_new_credentials(tu)
    return {**sent, **unlocked}


def reset_link(user, send_email=False):
    """A one-use reset link for their own portal; optionally emailed to them too."""
    from accounts.api.views.password import build_reset_url, send_reset_link_email
    from staff.utils.tenant_login_url import build_tenant_login_url

    client, _ = _staff_profile(user)
    with schema_context(client.schema_name):
        origin = build_tenant_login_url().rsplit("/login", 1)[0]
        url = build_reset_url(user, origin)
        emailed = False
        if send_email:
            if not user.email:
                raise SupportError("This person has no email on file — copy the link and send it on WhatsApp.")
            send_reset_link_email(user, url)
            emailed = True
    return {"reset_url": url, "emailed": emailed,
            "expires_minutes": settings.PASSWORD_RESET_TIMEOUT // 60}


# ── Lists for the Security tabs ──────────────────────────────────────────────

def lockouts(hours=24):
    """axes failure rows from the last `hours`, locked ones first."""
    from axes.models import AccessAttempt
    limit = getattr(settings, "AXES_FAILURE_LIMIT", 5)
    now = timezone.now()
    rows = AccessAttempt.objects.filter(attempt_time__gte=now - timedelta(hours=hours)).order_by("-attempt_time")[:200]
    out = []
    for a in rows:
        locked = a.failures_since_start >= limit and a.attempt_time >= now - _cooloff()
        out.append({
            "id": a.pk, "username": a.username, "ip": a.ip_address, "failures": a.failures_since_start,
            "last_attempt": a.attempt_time, "locked": locked,
            "unlocks_at": a.attempt_time + _cooloff() if locked else None,
            "user_agent": (a.user_agent or "")[:200],
        })
    out.sort(key=lambda r: (not r["locked"],))
    return out


def clear_attempt(attempt_id):
    from axes.models import AccessAttempt
    return AccessAttempt.objects.filter(pk=attempt_id).delete()[0]


def bans(include_expired=False):
    from publicaudit.models import BannedIP
    qs = BannedIP.objects.all()
    if not include_expired:
        qs = qs.filter(Q(expires_at__isnull=True) | Q(expires_at__gt=timezone.now()))
    return [_ban_dict(b) for b in qs.order_by("-created_at")[:500]]


# ── Delivery log ─────────────────────────────────────────────────────────────

def _delivery_dict(d, names=None):
    return {
        "id": d.id, "channel": d.channel, "status": d.status, "status_label": d.get_status_display(),
        "recipient": d.recipient, "subject": d.subject, "preview": d.preview, "provider": d.provider,
        "sender": d.sender, "provider_ref": d.provider_ref, "error": d.error, "created_at": d.created_at,
        "schema": d.schema_name,
        "organization": (names or {}).get(d.schema_name) if d.schema_name else f"{settings.PLATFORM_NAME} (platform)",
    }


def _org_names(schemas):
    from clients.models import Client
    schemas = {s for s in schemas if s}
    return dict(Client.objects.filter(schema_name__in=schemas).values_list("schema_name", "organization_name"))


def deliveries_for(user, limit=8):
    from publicaudit.models import DeliveryLog
    targets = {v for v in (user.email, user.phone_number) if v}
    if user.phone_number:
        targets.add(user.phone_number.lstrip("+"))
    if not targets:
        return []
    rows = list(DeliveryLog.objects.filter(recipient__in=targets)[:limit])
    names = _org_names(r.schema_name for r in rows)
    return [_delivery_dict(r, names) for r in rows]


def deliveries(q="", channel="", status="", schema="", limit=50, offset=0):
    from publicaudit.models import DeliveryLog
    qs = DeliveryLog.objects.all()
    if q:
        digits = "".join(ch for ch in q if ch.isdigit())
        match = Q(recipient__icontains=q.strip()) | Q(subject__icontains=q.strip()) | Q(provider_ref=q.strip())
        if len(digits) >= 6:
            match |= Q(recipient__contains=digits[-9:])  # 0770646521 ↔ +256770646521
        qs = qs.filter(match)
    if channel:
        qs = qs.filter(channel=channel)
    if status:
        qs = qs.filter(status=status)
    if schema:
        qs = qs.filter(schema_name="" if schema == "public" else schema)
    total = qs.count()
    rows = list(qs[offset:offset + limit])
    names = _org_names(r.schema_name for r in rows)
    since = timezone.now() - timedelta(hours=24)
    recent = DeliveryLog.objects.filter(created_at__gte=since)
    summary = {
        "sms_24h": recent.filter(channel="sms").count(),
        "sms_failed_24h": recent.filter(channel="sms", status="failed").count(),
        "email_24h": recent.filter(channel="email").count(),
        "email_failed_24h": recent.filter(channel="email", status="failed").count(),
    }
    return {"results": [_delivery_dict(r, names) for r in rows], "count": total, "summary": summary}


TEST_SMS = f"{settings.PLATFORM_NAME} test message: if you can read this, our SMS reaches your number. No reply needed."


def _latest_delivery(channel, recipient_hint):
    from publicaudit.models import DeliveryLog
    row = DeliveryLog.objects.filter(channel=channel, recipient__contains=recipient_hint).first()
    return _delivery_dict(row, _org_names([row.schema_name])) if row else None


def send_test_sms(phone, schema=""):
    """Send a test SMS — through a tenant's sender when schema is given, else the platform's."""
    from django_tenants.utils import get_public_schema_name
    from notifications.services.sms_service import SMSService

    target = schema or get_public_schema_name()
    error = None
    with schema_context(target):
        try:
            SMSService().send_raw(phone, TEST_SMS, essential=True)
        except Exception as exc:
            error = str(exc) or exc.__class__.__name__
    digits = "".join(ch for ch in phone if ch.isdigit())[-9:]
    return {"ok": error is None, "error": error, "delivery": _latest_delivery("sms", digits)}


def send_test_email(email):
    from notifications.services.email_service import EmailService
    error = None
    try:
        EmailService().send_raw(
            subject=f"{settings.PLATFORM_NAME} test email",
            body=f"<p>This is a test from {settings.PLATFORM_NAME} support. If you can read it, our emails reach this inbox "
                 "(check that it didn't land in Spam).</p>",
            to_email=email,
        )
    except Exception as exc:
        error = str(exc) or exc.__class__.__name__
    return {"ok": error is None, "error": error, "delivery": _latest_delivery("email", email)}
