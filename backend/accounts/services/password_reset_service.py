"""
PasswordResetService — phone-based OTP password reset for the mobile app.

Same tenant-agnostic search as IdentityLoginView: the app has no schema
to send, so the phone is looked up in GlobalUser (the shared identity
table) across every tenant. OTP state lives in cache (Redis), same as
LoginOTPService — short-lived, no migration or cleanup job.

Phone-only on purpose: members aren't required to have an email, so an
email-based flow would leave many with no way to reset at all. The web's
email+link reset (PasswordResetRequestView/ConfirmView) is untouched.
"""
import logging
import secrets

from django.core.cache import cache
from django.contrib.auth.hashers import make_password, check_password
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.db import connection
from django_tenants.utils import get_tenant_model

logger = logging.getLogger("accounts.password_reset")

OTP_TTL_SECONDS = 600  # 10 minutes
MAX_ATTEMPTS = 5

GENERIC_MESSAGE = "If this phone number is registered, a reset code has been sent."


def _cache_key(schema, user_id):
    return f"pwreset_otp:{schema}:{user_id}"


def _find_unique_candidate(phone_number):
    """
    The single active account matching this phone across all tenants,
    None if there's none, or ValidationError if the phone is registered
    with more than one lender (the app can't tell which one to reset).
    """
    from accounts.models import GlobalUser

    candidates = [
        c for c in GlobalUser.objects.find_candidates_for_identity_login(phone_number)
        if c.is_active
    ]
    if not candidates:
        return None
    if len(candidates) > 1:
        raise ValidationError(
            "This phone number is linked to more than one organization. Contact your institution to reset your password."
        )
    return candidates[0]


def _enter_tenant(user):
    TenantModel = get_tenant_model()
    connection.set_tenant(TenantModel.objects.get(schema_name=user.tenant_schema))


class PasswordResetService:

    @classmethod
    def request_reset(cls, phone_number: str) -> dict:
        user = _find_unique_candidate(phone_number)
        if user is None:
            # Same response whether or not the phone is registered — this
            # endpoint must not reveal who has an account.
            return {"message": GENERIC_MESSAGE}

        _enter_tenant(user)

        code = f"{secrets.randbelow(1_000_000):06d}"
        cache.set(
            _cache_key(user.tenant_schema, user.pk),
            {"code_hash": make_password(code), "attempts": 0},
            timeout=OTP_TTL_SECONDS,
        )

        from notifications.services.dispatcher import NotificationDispatcher
        # SMS always; email too when the client has one on file (members are
        # phone-first, so many don't).
        NotificationDispatcher().trigger(
            event="password_reset_otp",
            recipient={
                "phone_number": user.phone_number,
                "email": getattr(user, "email", None) or None,
                "name": getattr(user, "first_name", "") or "",
            },
            context={"otp_code": code},
            send_sms=True,
        )

        logger.info(f"[PasswordReset] OTP requested — user={user.pk} schema={user.tenant_schema}")
        return {"message": GENERIC_MESSAGE}

    @classmethod
    def confirm_reset(cls, phone_number: str, code: str, new_password: str):
        user = _find_unique_candidate(phone_number)
        if user is None:
            raise ValidationError("Invalid or expired code.")

        _enter_tenant(user)

        key = _cache_key(user.tenant_schema, user.pk)
        entry = cache.get(key)
        if not entry:
            raise ValidationError("Invalid or expired code. Request a new one.")

        if entry["attempts"] >= MAX_ATTEMPTS:
            cache.delete(key)
            raise ValidationError("Too many incorrect attempts. Request a new code.")

        if not check_password(code, entry["code_hash"]):
            entry["attempts"] += 1
            cache.set(key, entry, timeout=OTP_TTL_SECONDS)
            raise ValidationError("Incorrect code.")

        validate_password(new_password, user=user)

        cache.delete(key)
        user.set_password(new_password)
        user.save()
        # Proved they own the phone — lift any "too many tries" pause now.
        from accounts.services.lockout import clear_login_lockouts
        clear_login_lockouts(user)

        logger.info(f"[PasswordReset] Confirmed — user={user.pk} schema={user.tenant_schema}")
