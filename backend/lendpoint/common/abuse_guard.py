"""
Guards for the public, unauthenticated "create something" endpoints:
trial signup (onboarding.PublicSignupView) and member self-registration
(members.PublicMemberRegistrationView).

Added after the 2026-12-03 attack. A curl script on 102.129.182.12,
102.129.182.226 and 47.131.227.54 cycled ~25 disposable-email providers
until some got through (example.com, crowdmail.io, fresh Gmail
addresses), opened 7 fake trial workspaces, logged into one and replayed
its token against other tenants, and created 5 fake clients in the demo
tenant. Per-IP throttles didn't stop it: it rotated IPs inside one /24.

What this adds:
  * scripted_client(): curl/wget/python-requests/etc. Both endpoints are
    only ever called by a browser (the mobile app registers through
    /auth/join/, not here), so a scripting user agent is refused.
  * email_problem(): disposable domains, reserved/test domains (example.com,
    .test, .invalid, ...) and domains with no mail server (MX lookup) —
    a workspace's temporary password goes to that inbox, so it must be real.
  * SubnetSignupThrottle / GlobalSignupThrottle / TenantRegistrationThrottle:
    limits per /24 (IPv4) or /48 (IPv6), platform-wide, and per tenant,
    so rotating addresses doesn't help.
  * note_rejection(): an IP refused SIGNUP_ABUSE_LIMIT times in an hour
    (bad emails, scripted clients) is banned platform-wide and the operator
    gets an SMS. Real people make one typo, not three throwaway inboxes.
"""
import ipaddress
import logging
import re

from django.conf import settings
from django.core.cache import cache
from rest_framework.throttling import SimpleRateThrottle

logger = logging.getLogger("security.abuse_guard")

# ── Scripted clients ─────────────────────────────────────────────────────────

_SCRIPTED_UA_RE = re.compile(
    r"curl|wget|python-requests|python-urllib|python/|aiohttp|httpx|httpie|"
    r"go-http-client|java/|okhttp|libwww|lwp::|postmanruntime|insomnia|"
    r"node-fetch|undici|axios/|scrapy|headlesschrome|phantomjs|nikto|sqlmap|"
    r"nuclei|zgrab|masscan|burp",
    re.IGNORECASE,
)


def scripted_client(request) -> bool:
    """True when the request didn't come from a browser."""
    ua = (request.META.get("HTTP_USER_AGENT") or "").strip()
    if not ua or not ua.lower().startswith("mozilla/"):
        return True
    return bool(_SCRIPTED_UA_RE.search(ua))


# ── Email domains ────────────────────────────────────────────────────────────

# RFC 2606 / 6761 reserved names: nobody receives mail there.
_RESERVED_DOMAINS = frozenset({"example.com", "example.net", "example.org", "example.edu"})
_RESERVED_TLDS = frozenset({"test", "example", "invalid", "localhost", "local", "internal", "lan", "home"})


def _domain(email: str) -> str:
    return (email or "").rsplit("@", 1)[-1].strip().lower().rstrip(".")


def _has_mail_server(domain: str) -> bool:
    """MX (or A, per RFC 5321 fallback) lookup. Fails open: a DNS outage
    must not block real signups, so only a definite "no such domain / no
    mail" answer returns False. Cached for a day."""
    if not getattr(settings, "SIGNUP_CHECK_MX", True):
        return True
    key = f"abuse:mx:{domain}"
    cached = cache.get(key)
    if cached is not None:
        return cached
    try:
        import dns.exception
        import dns.resolver
    except ImportError:
        return True
    resolver = dns.resolver.Resolver()
    resolver.lifetime = 3.0
    ok = True
    try:
        answers = resolver.resolve(domain, "MX")
        # A "null MX" (RFC 7505: "0 .") means the domain explicitly takes no mail.
        ok = any(str(r.exchange).rstrip(".") for r in answers)
    except (dns.resolver.NXDOMAIN, dns.resolver.NoNameservers):
        ok = False
    except dns.resolver.NoAnswer:
        try:
            resolver.resolve(domain, "A")
        except (dns.resolver.NXDOMAIN, dns.resolver.NoAnswer, dns.resolver.NoNameservers):
            ok = False
        except dns.exception.DNSException:
            return True
    except dns.exception.DNSException:
        return True  # timeout etc. — don't cache, don't block
    cache.set(key, ok, timeout=86400)
    return ok


def email_problem(email: str):
    """None if the address can receive mail; otherwise a reason code:
    'disposable', 'reserved' or 'no_mx'."""
    from lendpoint.common.disposable_email import is_disposable_email

    domain = _domain(email)
    if not domain or "." not in domain:
        return "reserved"
    if domain in _RESERVED_DOMAINS or domain.rsplit(".", 1)[-1] in _RESERVED_TLDS:
        return "reserved"
    if any(domain.endswith("." + d) for d in _RESERVED_DOMAINS):
        return "reserved"
    if is_disposable_email(email):
        return "disposable"
    if not _has_mail_server(domain):
        return "no_mx"
    return None


EMAIL_REJECTED_MESSAGE = (
    "Please use your work or personal email address — temporary or made-up "
    "email addresses can't be used here."
)


# ── Form tokens: the form must be loaded before it can be submitted ──────────
#
# The page fetches a signed, single-use token when the form opens (GET on the
# same endpoint) and sends it back with the submission. A script that just
# POSTs to the API — what the 2026-12-03 attacker did, ~60 times — has no
# token. A submission faster than FORM_MIN_SECONDS after the token was issued
# isn't a person filling in a form either.

FORM_MIN_SECONDS = 3
FORM_MAX_SECONDS = 6 * 3600
FORM_EXPIRED_MESSAGE = "This page has expired. Please refresh the page and try again."


def issue_form_token(purpose: str) -> str:
    import secrets
    import time
    from django.core import signing
    from django.db import connection
    payload = {"p": purpose, "s": connection.schema_name, "n": secrets.token_urlsafe(12), "t": time.time()}
    return signing.dumps(payload, salt="abuse_guard.form_token")


def _load_form_token(token):
    from django.core import signing
    return signing.loads(
        str(token), salt="abuse_guard.form_token",
        max_age=getattr(settings, "FORM_MAX_SECONDS", FORM_MAX_SECONDS),
    )


def _used_key(payload):
    return f"abuse:formtok:{payload.get('n')}"


def form_token_problem(token, purpose: str):
    """None if the token is valid and unused, else a reason code. Doesn't use
    it up — a person who fixes a typo resubmits the same form; call
    consume_form_token() once the thing is actually created."""
    import time
    from django.core import signing
    from django.db import connection
    if not token:
        return "no_form_token"
    try:
        payload = _load_form_token(token)
    except signing.SignatureExpired:
        return "expired_form_token"
    except signing.BadSignature:
        return "bad_form_token"
    if payload.get("p") != purpose or payload.get("s") != connection.schema_name:
        return "bad_form_token"
    if time.time() - float(payload.get("t", 0)) < getattr(settings, "FORM_MIN_SECONDS", FORM_MIN_SECONDS):
        return "too_fast"
    if cache.get(_used_key(payload)):
        return "reused_form_token"
    return None


def consume_form_token(token):
    """One token, one signup/registration."""
    try:
        cache.set(_used_key(_load_form_token(token)), 1, timeout=FORM_MAX_SECONDS)
    except Exception:
        pass


# ── Signups that got through but look fake → alert the operator ─────────────

_FAKE_WORDS = re.compile(
    r"\b(test|testing|probe|recon|fake|dummy|sample|example|asdf|qwerty|hack|hacker|pentest|"
    r"inj|injection|xss|sqli|payload|lorem|foo|bar|baz)\b",
    re.IGNORECASE,
)
_PLACEHOLDER_PHONES = re.compile(r"(12345678|23456789|87654321|0{6,}|1{6,}|(\d)\2{5,})")


def signup_suspicion(org_name="", first_name="", last_name="", email="", phone="") -> list[str]:
    """Reasons a signup that passed every check still looks fake (empty if
    none). Built from the 2026-11-19 and 2026-12-03 attackers: placeholder
    phones (+254712345678, +254700000003), "Probe"/"Recon"/"Test" names, and
    Unix timestamps in names/emails ("LP En 1796329309")."""
    reasons = []
    digits = re.sub(r"\D", "", phone or "")
    national = digits[-9:]
    if national and _PLACEHOLDER_PHONES.search(national):
        reasons.append(f"placeholder phone {phone}")
    names = f"{org_name} {first_name} {last_name}"
    hit = _FAKE_WORDS.search(names.replace(".", " ").replace("_", " "))
    if hit:
        reasons.append(f"test-like name '{hit.group(0)}'")
    local = (email or "").split("@")[0]
    if _FAKE_WORDS.search(re.sub(r"[._\-+\d]", " ", local)):
        reasons.append(f"test-like email {email}")
    if re.search(r"\d{9,}", f"{org_name} {local}"):
        reasons.append("long number (timestamp) in name/email")
    if first_name and last_name and first_name.strip().lower() == last_name.strip().lower():
        reasons.append("first name = last name")
    return reasons


# ── Escalation: repeated refusals → platform ban ─────────────────────────────

def note_rejection(ip: str, why: str, endpoint: str):
    """Count a refused public submission. SIGNUP_ABUSE_LIMIT (default 3)
    within an hour from one IP → ban it (SMS to the operator)."""
    from publicaudit.services import ip_ban

    if not ip or ip_ban.is_protected(ip):
        return
    key = f"abuse:rejections:{ip}"
    seen = list(cache.get(key) or [])
    seen.append(f"{endpoint}:{why}")
    cache.set(key, seen, timeout=3600)
    logger.warning("[AbuseGuard] %s refused %s (%s) — %d in the last hour", endpoint, ip, why, len(seen))
    # SMS the operator: one per attacker IP per 15 min (SecurityAlertService
    # cooldown). A ban below also SMSes and phones them.
    from lendpoint.common.security_alerts import SecurityAlertService
    SecurityAlertService.alert(
        "Fake signup blocked",
        f"{endpoint} ip={ip} reason={why} ({len(seen)} in the last hour)",
        key=ip,
    )
    if len(seen) >= getattr(settings, "SIGNUP_ABUSE_LIMIT", 3):
        ip_ban.ban(
            ip, "signup_abuse",
            f"{len(seen)} refused sign-ups in 1h: {', '.join(seen)[:150]}",
            days=getattr(settings, "IP_BAN_SIGNUP_ABUSE_DAYS", 30),
        )


# ── Throttles that address rotation can't dodge ─────────────────────────────

def ip_network_key(ip: str) -> str:
    """The /24 (IPv4) or /48 (IPv6) the address belongs to."""
    try:
        addr = ipaddress.ip_address(ip)
    except ValueError:
        return ip or "unknown"
    prefix = 24 if addr.version == 4 else 48
    return str(ipaddress.ip_network(f"{ip}/{prefix}", strict=False))


class _PostOnlyThrottle(SimpleRateThrottle):
    def allow_request(self, request, view):
        if request.method != "POST":
            return True
        return super().allow_request(request, view)


# Trial workspaces actually CREATED (not attempts — a typo-ed phone number
# must not use up an office's quota), per /24 per day and platform-wide per
# hour. Real volume is a handful a day; these only bite during a flood.
SIGNUP_SUBNET_PER_DAY = 2
SIGNUP_GLOBAL_PER_HOUR = 15


def _signup_keys(ip):
    return (
        (f"abuse:signups:net:{ip_network_key(ip or '')}", 86400,
         getattr(settings, "SIGNUP_SUBNET_PER_DAY", SIGNUP_SUBNET_PER_DAY)),
        ("abuse:signups:all", 3600,
         getattr(settings, "SIGNUP_GLOBAL_PER_HOUR", SIGNUP_GLOBAL_PER_HOUR)),
    )


def _counted(ip) -> bool:
    # Loopback/private/allowlisted addresses (tests, internal calls) never count.
    from publicaudit.services.ip_ban import is_protected
    return bool(ip) and not is_protected(ip)


def signup_quota_reached(ip) -> str | None:
    """'subnet' / 'global' when no more trials may open right now, else None."""
    if not _counted(ip):
        return None
    for (key, _ttl, limit), name in zip(_signup_keys(ip), ("subnet", "global")):
        if (cache.get(key) or 0) >= limit:
            return name
    return None


def record_signup(ip):
    if not _counted(ip):
        return
    for key, ttl, _limit in _signup_keys(ip):
        if cache.add(key, 1, timeout=ttl):
            continue
        try:
            cache.incr(key)
        except ValueError:
            cache.set(key, 1, timeout=ttl)


class SubnetRegistrationThrottle(_PostOnlyThrottle):
    """Member self-registrations per /24, across every tenant."""
    scope = "public_member_registration_subnet"

    def get_cache_key(self, request, view):
        from lendpoint.common.client_ip import get_client_ip
        return self.cache_format % {"scope": self.scope, "ident": ip_network_key(get_client_ip(request) or "")}


class TenantRegistrationThrottle(_PostOnlyThrottle):
    """Member self-registrations per tenant, from any address."""
    scope = "public_member_registration_tenant"

    def get_cache_key(self, request, view):
        from django.db import connection
        return self.cache_format % {"scope": self.scope, "ident": connection.schema_name}
