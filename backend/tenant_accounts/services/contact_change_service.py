"""
ContactChangeService — verified phone/email changes for any TenantUser.

phone_number/email on TenantUser are denormalized copies of the shared
GlobalUser identity (see TenantUser._sync_auth_user). Editing them directly
through the generic update endpoint would silently change someone's login
identity across every tenant they belong to, with no proof they actually
control the new contact. This service requires that proof: an OTP sent to
the NEW phone/email, confirmed before the change is ever written.

OTP state lives in cache (Redis), not the DB — it's short-lived, tenant
+ field scoped, and needs no migration or cleanup job.
"""
import logging
import secrets

from django.core.cache import cache
from django.contrib.auth.hashers import make_password, check_password
from django.core.exceptions import ValidationError

logger = logging.getLogger("tenant_accounts.contact_change")

OTP_TTL_SECONDS = 600  # 10 minutes
MAX_ATTEMPTS = 5

FIELD_CHOICES = {"phone_number", "email"}


def _cache_key(tenant_user, field):
    from django.db import connection
    return f"contact_otp:{connection.schema_name}:{tenant_user.pk}:{field}"


def _mask(value: str, field: str) -> str:
    if field == "email":
        name, _, domain = value.partition("@")
        if len(name) <= 2:
            return f"{name[0]}***@{domain}" if name else value
        return f"{name[:2]}***@{domain}"
    digits = value[-3:]
    return f"{'*' * max(len(value) - 3, 0)}{digits}"


class ContactChangeService:

    @classmethod
    def request_change(cls, tenant_user, field: str, new_value: str) -> dict:
        new_value, current_value = cls._validate(tenant_user, field, new_value)

        # Adding a FIRST email (none on file): applied straight away, no code.
        # Nobody loses access and staff usually add it with the client present;
        # the client keeps receiving everything by SMS either way. Changing an
        # existing email — or any phone change — still needs the code, since
        # those addresses receive passwords and reset codes (an unverified
        # change would let someone redirect them).
        if field == "email" and not current_value:
            tenant_user.email = new_value
            tenant_user.save()  # triggers _sync_auth_user + tenant_index update
            logger.info(f"[ContactChange] First email added without OTP — tenant_user={tenant_user.pk}")
            return {"applied": True, "masked_target": _mask(new_value, field)}

        code = f"{secrets.randbelow(1_000_000):06d}"
        cache.set(
            _cache_key(tenant_user, field),
            {"code_hash": make_password(code), "new_value": new_value, "attempts": 0},
            timeout=OTP_TTL_SECONDS,
        )

        cls._send_otp(tenant_user, field, new_value, code)

        logger.info(
            f"[ContactChange] OTP requested — tenant_user={tenant_user.pk} field={field}"
        )
        return {"masked_target": _mask(new_value, field), "expires_in": OTP_TTL_SECONDS}

    @staticmethod
    def _validate(tenant_user, field, new_value):
        """(new_value stripped, current value) — raises if the change can't be made."""
        if field not in FIELD_CHOICES:
            raise ValidationError(f"Unsupported field '{field}'.")

        new_value = (new_value or "").strip()
        if not new_value:
            raise ValidationError(f"Enter the new {field.replace('_', ' ')}.")
        current_value = getattr(tenant_user, field)
        if new_value == current_value:
            raise ValidationError(f"That's already the current {field.replace('_', ' ')}.")

        from django.db import connection
        from accounts.models.global_user import GlobalUser
        conflict = GlobalUser.objects.filter(
            tenant_schema=connection.schema_name, **{field: new_value}
        ).exclude(pk=tenant_user.user_id).exists()
        if conflict:
            raise ValidationError(
                f"This {field.replace('_', ' ')} is already registered to a different account."
            )
        if field == "email":
            from django.core.validators import validate_email
            validate_email(new_value)
        return new_value, current_value

    @classmethod
    def admin_change(cls, tenant_user, field: str, new_value: str) -> str:
        """
        Business admin corrects a client's phone/email WITHOUT a code — for a
        number typed wrong at registration, or a client who no longer has the
        old line. The code exists so a login can't be redirected unnoticed;
        here the admin answers for it instead (the view restricts this to
        business_admin and writes an audit entry). Returns the old value.
        """
        new_value, current_value = cls._validate(tenant_user, field, new_value)
        cache.delete(_cache_key(tenant_user, field))  # drop any code still pending
        setattr(tenant_user, field, new_value)
        tenant_user.save()  # triggers _sync_auth_user + tenant_index update
        logger.info(f"[ContactChange] Admin override — tenant_user={tenant_user.pk} field={field}")
        return current_value

    @classmethod
    def confirm_change(cls, tenant_user, field: str, code: str):
        if field not in FIELD_CHOICES:
            raise ValidationError(f"Unsupported field '{field}'.")

        key = _cache_key(tenant_user, field)
        entry = cache.get(key)
        if not entry:
            raise ValidationError("No pending verification found, or it expired — request a new code.")

        if entry["attempts"] >= MAX_ATTEMPTS:
            cache.delete(key)
            raise ValidationError("Too many incorrect attempts. Request a new code.")

        if not check_password(code, entry["code_hash"]):
            entry["attempts"] += 1
            cache.set(key, entry, timeout=OTP_TTL_SECONDS)
            raise ValidationError("Incorrect code.")

        cache.delete(key)
        setattr(tenant_user, field, entry["new_value"])
        tenant_user.save()  # triggers _sync_auth_user + tenant_index update

        logger.info(
            f"[ContactChange] Confirmed — tenant_user={tenant_user.pk} field={field}"
        )
        return tenant_user

    @staticmethod
    def _send_otp(tenant_user, field, new_value, code):
        from notifications.services.dispatcher import NotificationDispatcher

        recipient = {"name": tenant_user.first_name}
        recipient["email" if field == "email" else "phone_number"] = new_value

        NotificationDispatcher().trigger(
            event="contact_change_otp",
            recipient=recipient,
            context={
                "first_name": tenant_user.first_name,
                "otp_code": code,
                "field_label": "email address" if field == "email" else "phone number",
            },
        )
