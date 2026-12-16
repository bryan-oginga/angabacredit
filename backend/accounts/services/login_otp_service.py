"""
LoginOTPService — second-factor step for the web/admin portal login
(accounts.api.views.login.LoginView), covering both the super-admin
(public schema) and tenant-staff (non-member role) logins.

Mirrors PasswordResetService's cache-based OTP pattern (Redis, no
migration/cleanup job needed), with one difference: LoginView already
runs inside the correct schema (APITenantMiddleware resolves it from the
request's domain before the view runs), so — unlike the mobile
password-reset flow — there's no cross-schema phone search here. The
already-authenticated `user` is passed in directly.

Keyed by an opaque login_ref (not the user id) so the client only ever
holds a short-lived, single-use reference — never anything that reveals
which account is mid-login.
"""
import logging
import secrets

from django.core.cache import cache
from django.contrib.auth.hashers import make_password, check_password
from django.db import connection

logger = logging.getLogger("accounts.login_otp")

OTP_TTL_SECONDS = 600  # 10 minutes — same window as password-reset OTP
MAX_ATTEMPTS = 5
RESEND_COOLDOWN_SECONDS = 60   # a repeat login within this reuses the pending code
MAX_SENDS_PER_HOUR = 5         # per account — caps SMS cost and code spam


def _cache_key(login_ref):
    return f"login_otp:{login_ref}"


def _user_key(kind, user):
    return f"login_otp_{kind}:{connection.schema_name}:{user.pk}"


class LoginOTPRequired(Exception):
    """
    Raised by TenantTokenObtainPairSerializer.validate() in place of
    returning tokens, when the authenticated user's role requires a
    second factor. Carries the login_ref the client must submit to
    accounts.api.views.login.LoginOTPVerifyView, and whether it needs two
    codes (one from email, one from SMS) or one.
    """
    def __init__(self, login_ref, dual=False):
        self.login_ref = login_ref
        self.dual = dual
        super().__init__("OTP verification required")


class LoginOTPDeliveryError(Exception):
    """The login code couldn't be delivered — LoginView answers 503."""


class LoginOTPRateLimited(Exception):
    """Too many codes sent for this account recently — LoginView answers 429."""


class LoginOTPService:

    @staticmethod
    def wants_dual(user) -> bool:
        """
        Platform (public-schema) logins with both an email and a phone on
        file get a separate code on each channel and must enter both — so a
        stolen password plus ONE compromised channel (inbox, or a SIM swap)
        is not enough. Tenant staff keep one code on either channel.
        PLATFORM_LOGIN_DUAL_OTP=0 in the env turns it off (e.g. SMS outage).
        """
        import os
        from django_tenants.utils import get_public_schema_name
        return (
            connection.schema_name == get_public_schema_name()
            and os.getenv("PLATFORM_LOGIN_DUAL_OTP", "1") != "0"
            and bool(getattr(user, "email", None))
            and bool(getattr(user, "phone_number", None))
        )

    @classmethod
    def pending_is_dual(cls, login_ref) -> bool:
        entry = cache.get(_cache_key(login_ref)) or {}
        return "code_hashes" in entry

    @classmethod
    def request_otp(cls, user) -> str:
        """
        Generates + sends a code (or a code per channel, see wants_dual),
        returns the opaque login_ref for it.

        A repeat request within RESEND_COOLDOWN_SECONDS returns the code
        already pending instead of sending another — a browser password
        manager auto-submitting the login form must not fire a fresh SMS on
        every page load. More than MAX_SENDS_PER_HOUR raises
        LoginOTPRateLimited.

        Single mode: email and SMS carry the same code as separate
        dispatches, so either channel failing never stops the other; raises
        LoginOTPDeliveryError only if both fail. Dual mode: both channels
        must deliver, or LoginOTPDeliveryError.
        """
        last_ref = cache.get(_user_key("last", user))
        if last_ref and cache.get(_cache_key(last_ref)):
            logger.info(f"[LoginOTP] Code already pending — user={user.pk}, not resending")
            return last_ref

        sends = cache.get(_user_key("sends", user)) or 0
        if sends >= MAX_SENDS_PER_HOUR:
            logger.warning(f"[LoginOTP] Send cap reached — user={user.pk} schema={connection.schema_name}")
            raise LoginOTPRateLimited("Too many login codes requested.")

        dual = cls.wants_dual(user)
        login_ref = secrets.token_urlsafe(24)
        codes = {
            "email": f"{secrets.randbelow(1_000_000):06d}",
            "sms": f"{secrets.randbelow(1_000_000):06d}",
        }
        if not dual:
            codes["sms"] = codes["email"]

        entry = {"user_id": user.pk, "schema": connection.schema_name, "attempts": 0}
        if dual:
            entry["code_hashes"] = {ch: make_password(c) for ch, c in codes.items()}
        else:
            entry["code_hash"] = make_password(codes["email"])
        cache.set(_cache_key(login_ref), entry, timeout=OTP_TTL_SECONDS)

        from notifications.services.dispatcher import NotificationDispatcher
        name = getattr(user, "first_name", None) or "there"
        channels = (
            # (label, recipient, send_sms) — one channel per dispatch: the
            # dispatcher sends email first and raises on failure, which in a
            # single combined call would skip the SMS entirely.
            ("email", {"email": getattr(user, "email", None), "phone_number": None, "name": name}, False),
            ("sms", {"email": None, "phone_number": getattr(user, "phone_number", None), "name": name}, True),
        )
        delivered = []
        for label, recipient, send_sms in channels:
            if not (recipient["email"] or recipient["phone_number"]):
                continue
            try:
                sent = NotificationDispatcher().trigger(
                    event="login_otp", recipient=recipient, context={"otp_code": codes[label]},
                    send_sms=send_sms,
                ) or {}
            except Exception as exc:
                logger.warning(f"[LoginOTP] {label} delivery failed — user={user.pk}: {exc}")
                continue
            # A channel can also be skipped without an error (SMS not
            # configured, notifications switched off) — count real sends only.
            if sent.get(label):
                delivered.append(label)

        if not delivered or (dual and len(delivered) < 2):
            cache.delete(_cache_key(login_ref))
            raise LoginOTPDeliveryError(f"Login code delivery incomplete (delivered={delivered}, dual={dual}).")

        cache.set(_user_key("last", user), login_ref, timeout=RESEND_COOLDOWN_SECONDS)
        # The hour runs from the FIRST code: re-setting the key on every send
        # restarted the hour each time, so codes spread over a working day
        # (log in, session expires, log in again) piled up into a lockout.
        # incr keeps the key's existing expiry.
        sends_key = _user_key("sends", user)
        if not cache.add(sends_key, 1, timeout=3600):
            try:
                cache.incr(sends_key)
            except ValueError:      # expired between add and incr
                cache.set(sends_key, 1, timeout=3600)
        logger.info(f"[LoginOTP] Code sent — user={user.pk} schema={connection.schema_name} "
                    f"via={delivered} dual={dual}")
        return login_ref

    @classmethod
    def verify_otp(cls, login_ref: str, code: str, sms_code: str = None):
        """
        Returns the authenticated GlobalUser on success (with the correct
        tenant schema already set on the connection). Raises ValueError
        with a user-facing message on any failure. A dual login needs
        `code` (the email one) and `sms_code`; one wrong code is one attempt.
        """
        key = _cache_key(login_ref)
        entry = cache.get(key)
        if not entry:
            raise ValueError("Invalid or expired code — please log in again.")

        if entry["attempts"] >= MAX_ATTEMPTS:
            cache.delete(key)
            # The password was already correct (a login_ref only exists
            # after that succeeded) — 5 wrong OTP guesses in a row on a
            # verified-password account is a strong signal of a
            # compromised password with no access to the actual phone/
            # email, not a typo.
            from lendpoint.common.security_alerts import SecurityAlertService
            SecurityAlertService.alert(
                "Login OTP brute-force lockout",
                f"user_id={entry['user_id']} schema={entry['schema']}",
                key=str(entry["user_id"]),
            )
            raise ValueError("Too many incorrect attempts — please log in again.")

        if "code_hashes" in entry:
            ok = (
                check_password(str(code or "").strip(), entry["code_hashes"]["email"])
                and check_password(str(sms_code or "").strip(), entry["code_hashes"]["sms"])
            )
            wrong_msg = "One or both codes are incorrect."
        else:
            ok = check_password(code, entry["code_hash"])
            wrong_msg = "Incorrect code."

        if not ok:
            entry["attempts"] += 1
            cache.set(key, entry, timeout=OTP_TTL_SECONDS)
            raise ValueError(wrong_msg)

        cache.delete(key)

        schema = entry["schema"]
        if schema and schema != connection.schema_name:
            from django_tenants.utils import get_tenant_model
            TenantModel = get_tenant_model()
            tenant = TenantModel.objects.get(schema_name=schema)
            connection.set_tenant(tenant)

        from accounts.models import GlobalUser
        try:
            user = GlobalUser.objects.get(pk=entry["user_id"])
        except GlobalUser.DoesNotExist:
            raise ValueError("Account no longer exists.")

        if not user.is_active:
            raise ValueError("This account has been deactivated.")
        tenant_user = getattr(user, "tenant_profile", None) if connection.schema_name != "public" else None
        blocked = tenant_user.sign_in_block_message() if tenant_user is not None else None
        if blocked:
            raise ValueError(blocked)

        logger.info(f"[LoginOTP] Verified — user={user.pk} schema={schema}")
        return user
