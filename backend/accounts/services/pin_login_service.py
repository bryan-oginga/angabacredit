"""
PIN sign-in for clients in the mobile app.

    New phone (or forgot PIN):  phone number → 6-digit SMS code → create PIN
    Every time after that:      PIN (on that phone only)

1. start(phone)               SMS a code to the registered number. Always the same
                              answer, so it can't be used to find out who is a client.
2. verify(ref, code)          Code right → this phone becomes a TrustedDevice
                              (accounts.models.TrustedDevice). The raw token goes to
                              the app's SecureStore. Same phone with several
                              lenders → the client picks one first.
3. set_pin(token, pin)        Allowed for a short while after step 2 (or after a
                              password sign-in, see enroll()). Weak PINs refused.
4. login(token, pin)          The everyday sign-in. The PIN alone is useless without
                              the device token, so nobody can guess PINs from
                              another phone. 3 wrong → 30 minutes locked
                              (TenantUser.check_pin, same PIN as USSD); a second
                              lockout revokes the phone's trust — back to step 1.

Each organization decides (Settings → Notifications, NotificationPreferences):
  code on (default)  the code is asked on a new phone and again after
                     client_login_code_after_days without signing in there
                     (login → "code_required" → reverify()); short breaks are PIN only.
  code off           phone number + PIN, no code (login_with_phone()). Weaker:
                     the PIN can be tried from any phone, limited by the lockout.
Forgot PIN always sends a code.

Clients only (GlobalUser.user_category business_member). Staff keep password +
OTP. Codes live in cache (Redis), like PasswordResetService and LoginOTPService.
"""
import logging
import secrets

from django.conf import settings
from django.contrib.auth.hashers import check_password, make_password
from django.core.cache import cache
from django.db import connection
from django.utils import timezone
from django_tenants.utils import get_tenant_model

from accounts.models import GlobalUser, TrustedDevice
from accounts.services import mobile_session

logger = logging.getLogger("accounts.pin_login")

CODE_TTL_SECONDS = 600            # 10 minutes
CODE_MAX_ATTEMPTS = 5
CODES_PER_PHONE_PER_HOUR = 5
PIN_LENGTH = 4
MEMBER_CATEGORY = "business_member"

SENT_MESSAGE = "If this number is registered with a lender on LendPoint, we've sent it a code."

# PINs people pick first. Plus every repeated digit and run (see weak_pin_reason).
COMMON_PINS = {"1212", "2580", "0852", "1122", "1313", "2323", "6969", "1004", "2000", "1010", "0007", "1984", "4321"}


class PinLoginError(Exception):
    """A refusal the app shows (and, by `code`, acts on)."""

    def __init__(self, message, code="invalid", status=400, **extra):
        super().__init__(message)
        self.message, self.code, self.status, self.extra = message, code, status, extra

    def as_response_data(self):
        return {"detail": self.message, "code": self.code, **self.extra}


def weak_pin_reason(pin, phone=""):
    """Why this PIN isn't allowed, or None."""
    pin = str(pin or "")
    if len(pin) != PIN_LENGTH or not pin.isdigit():
        return f"Your PIN must be {PIN_LENGTH} digits."
    if len(set(pin)) == 1:
        return "Don't use the same digit four times. Pick a PIN that's harder to guess."
    digits = [int(d) for d in pin]
    steps = {b - a for a, b in zip(digits, digits[1:])}
    if steps in ({1}, {-1}):
        return "Don't use a run of numbers like 1234. Pick a PIN that's harder to guess."
    if pin in COMMON_PINS:
        return "That PIN is too common. Pick a PIN that's harder to guess."
    phone_digits = "".join(ch for ch in str(phone or "") if ch.isdigit())
    if phone_digits and pin == phone_digits[-PIN_LENGTH:]:
        return "Don't use the last digits of your phone number."
    return None


def mask_phone(phone):
    """'+254712345678' → '+254 •••• 678' (shown on the app's "Continue as" button)."""
    from settings.models.localization_settings import COUNTRIES
    digits = "".join(ch for ch in str(phone or "") if ch.isdigit())
    if len(digits) < 7:
        return ""
    code = next((m["phone_code"].lstrip("+") for m in sorted(COUNTRIES.values(), key=lambda m: -len(m["phone_code"]))
                 if digits.startswith(m["phone_code"].lstrip("+"))), "")
    return f"+{code} •••• {digits[-3:]}" if code else f"•••• {digits[-3:]}"


def _code_key(ref):
    return f"pin_login_code:{ref}"


def _enter(schema):
    tenant = get_tenant_model().objects.get(schema_name=schema)
    connection.set_tenant(tenant)
    return tenant


def _member_accounts(phone):
    return [
        u for u in GlobalUser.objects.find_candidates_for_identity_login(phone)
        if u.is_active and u.user_category == MEMBER_CATEGORY
    ]


def _tenant_user(user):
    from tenant_accounts.models import TenantUser
    try:
        return user.tenant_profile
    except TenantUser.DoesNotExist:
        return None


def _code_policy():
    """(code_required, after_days) for the current tenant."""
    from settings.models.notification_prefferences import NotificationPreferences
    prefs = NotificationPreferences.for_tenant()
    return prefs.client_login_code_required, prefs.client_login_code_after_days


def _dev_skip_sms():
    """Local dev with the login code off (settings/dev.py LOGIN_OTP_DISABLED):
    no SMS — the code goes back in the response and the app fills it in."""
    return settings.DEBUG and getattr(settings, "LOGIN_OTP_DISABLED", False)


def _with_dev_code(data, code):
    if _dev_skip_sms() and code:
        data["dev_code"] = code
    return data


def _send_code(user, ref, user_ids, **extra):
    code = f"{secrets.randbelow(1_000_000):06d}"
    cache.set(_code_key(ref), {"code_hash": make_password(code), "attempts": 0,
                               "user_ids": user_ids, **extra}, timeout=CODE_TTL_SECONDS)
    if settings.DEBUG:
        # Local development only: SMS often isn't set up, so the code is in the server log.
        logger.warning("[PinLogin][DEV] Sign-in code for %s: %s", user.phone_number, code)
    if _dev_skip_sms():
        return code
    _enter(user.tenant_schema)
    from notifications.services.dispatcher import NotificationDispatcher
    try:
        NotificationDispatcher().trigger(
            event="pin_login_otp",
            recipient={"phone_number": user.phone_number, "email": None, "name": user.first_name or ""},
            context={"otp_code": code},
            send_sms=True,
            push=False,
        )
    except Exception:
        # A misconfigured SMS provider must not crash sign-in with a 500.
        logger.exception("[PinLogin] Sending the code failed — user=%s schema=%s", user.pk, user.tenant_schema)
        if not settings.DEBUG:
            cache.delete(_code_key(ref))
            raise PinLoginError(
                "We couldn't text your code right now. Please try again shortly, "
                "or sign in with your password.",
                "sms_failed", 503,
            )
        return
    logger.info("[PinLogin] Code sent — user=%s schema=%s", user.pk, user.tenant_schema)


def _rate_limit(user):
    count_key = f"pin_login_count:{user.phone_number}"
    sent = cache.get(count_key, 0)
    if sent >= CODES_PER_PHONE_PER_HOUR:
        raise PinLoginError("Too many codes requested. Please wait an hour and try again.",
                            code="rate_limited", status=429)
    cache.set(count_key, sent + 1, timeout=3600)


def _lock_error(tu):
    minutes = max(1, int((tu.pin_locked_until - timezone.now()).total_seconds() // 60) + 1)
    return PinLoginError(f"Too many wrong PINs. Try again in {minutes} minute{'s' if minutes != 1 else ''}.",
                         code="locked", status=423, retry_in_minutes=minutes)


RESET_MESSAGE = "Too many wrong PINs. Confirm your phone number with a code to set a new PIN."


def _checked(request, user):
    """Enter the client's tenant and apply the app's sign-in rules; returns (tenant, serializer)."""
    tenant = _enter(user.tenant_schema)
    serializer = mobile_session.login_serializer(request)
    error = mobile_session.access_error(serializer, user, tenant, "MOBILE")
    if error:
        raise PinLoginError(error, code="access_denied", status=403)
    return tenant, serializer


class PinLoginService:

    # ── 1. Send a code ────────────────────────────────────────────────
    @classmethod
    def start(cls, phone, forgot=False):
        """
        {"ref", "next": "code"|"pin"}. "pin": this client's organization has the
        code switched off and they have a PIN → straight to phone + PIN
        (login_with_phone). Forgot PIN always sends a code.
        """
        phone = str(phone or "").strip()
        if not phone:
            raise PinLoginError("Enter your phone number.")
        ref = secrets.token_urlsafe(24)
        accounts = _member_accounts(phone)
        if not accounts:
            # Same answer as a real send: this must not reveal who is a client.
            logger.info("[PinLogin] Code requested for an unknown number")
            return {"ref": ref, "next": "code", "message": SENT_MESSAGE}

        user = accounts[0]
        if not forgot and len(accounts) == 1:
            _enter(user.tenant_schema)
            required, _ = _code_policy()
            tu = _tenant_user(user)
            if not required and tu and tu.has_pin and not tu.pin_needs_reset:
                return {"ref": ref, "next": "pin", "message": "Enter your PIN."}

        _rate_limit(user)
        code = _send_code(user, ref, [u.pk for u in accounts])
        return _with_dev_code({"ref": ref, "next": "code", "message": SENT_MESSAGE}, code)

    # ── 1b. A trusted phone due for a fresh code (long break) ──────────
    @classmethod
    def reverify(cls, device_token):
        """Text a code to the phone this device belongs to — no number to retype."""
        device = TrustedDevice.lookup(device_token)
        if device is None:
            raise PinLoginError("Please verify your phone number again.", code="device_unknown", status=401)
        user = device.user
        _rate_limit(user)
        ref = secrets.token_urlsafe(24)
        code = _send_code(user, ref, [user.pk], replace_device_id=device.pk)
        return _with_dev_code({"ref": ref, "phone_masked": mask_phone(user.phone_number)}, code)

    # ── 2. Check the code, trust this phone ───────────────────────────
    @classmethod
    def verify(cls, request, ref, code, schema=None, label=""):
        entry = cache.get(_code_key(ref)) if ref else None
        if not entry:
            raise PinLoginError("That code has expired. Request a new one.", code="code_expired")
        if entry["attempts"] >= CODE_MAX_ATTEMPTS:
            cache.delete(_code_key(ref))
            raise PinLoginError("Too many wrong codes. Request a new one.", code="code_expired")
        if not check_password(str(code or "").strip(), entry["code_hash"]):
            entry["attempts"] += 1
            cache.set(_code_key(ref), entry, timeout=CODE_TTL_SECONDS)
            raise PinLoginError("That code isn't right. Check the SMS and try again.", code="wrong_code")

        accounts = list(GlobalUser.objects.filter(pk__in=entry["user_ids"], is_active=True))
        if schema:
            accounts = [u for u in accounts if u.tenant_schema == schema]
        if not accounts:
            raise PinLoginError("That code has expired. Request a new one.", code="code_expired")
        if len(accounts) > 1:
            # Keep the code: the client answers with a schema and the same code.
            tenants = get_tenant_model().objects.filter(schema_name__in=[u.tenant_schema for u in accounts])
            return {"choose_organization": True,
                    "organizations": [{"schema_name": t.schema_name, "organization_name": t.organization_name}
                                      for t in tenants]}

        user = accounts[0]
        tenant, _ = _checked(request, user)
        cache.delete(_code_key(ref))
        if entry.get("replace_device_id"):
            TrustedDevice.objects.filter(pk=entry["replace_device_id"], user=user).update(revoked_at=timezone.now())
        device, raw = TrustedDevice.issue(user, label=label)
        tu = _tenant_user(user)
        logger.info("[PinLogin] Phone trusted — user=%s device=%s", user.pk, device.pk)
        return {
            "device_token": raw,
            "pin_set": bool(tu and tu.has_pin and not tu.pin_needs_reset),
            "organization_name": tenant.organization_name,
            "first_name": user.first_name or (tu.first_name if tu else ""),
            "phone_masked": mask_phone(user.phone_number),
        }

    # ── Password users moving to a PIN (no SMS: the password proved it) ──
    @classmethod
    def enroll(cls, user, label=""):
        if user.user_category != MEMBER_CATEGORY:
            raise PinLoginError("PIN sign-in is for clients. Staff sign in with their password.",
                                code="not_a_client", status=403)
        device, raw = TrustedDevice.issue(user, label=label)
        return {"device_token": raw, "phone_masked": mask_phone(user.phone_number)}

    # ── 3. Create (or replace) the PIN ────────────────────────────────
    @classmethod
    def set_pin(cls, request, device_token, pin):
        device = TrustedDevice.lookup(device_token)
        if device is None:
            raise PinLoginError("Please verify your phone number again.", code="device_unknown", status=401)
        if not device.may_set_pin:
            raise PinLoginError("For your security, confirm your phone number with a new code first.",
                                code="verify_again", status=403)
        user = device.user
        _, serializer = _checked(request, user)
        reason = weak_pin_reason(pin, user.phone_number)
        if reason:
            raise PinLoginError(reason, code="weak_pin")
        tu = _tenant_user(user)
        if tu is None:
            raise PinLoginError("Account configuration error. Contact your institution.", code="access_denied", status=403)
        tu.set_pin(str(pin))
        device.may_set_pin_until = None
        device.last_used_at = timezone.now()
        device.save(update_fields=["may_set_pin_until", "last_used_at"])
        logger.info("[PinLogin] PIN set — user=%s device=%s", user.pk, device.pk)
        return mobile_session.issue_session(serializer, user, "MOBILE", method="pin_set")

    # ── 4. Everyday sign-in ───────────────────────────────────────────
    @classmethod
    def login(cls, request, device_token, pin):
        device = TrustedDevice.lookup(device_token)
        if device is None:
            raise PinLoginError("Please verify your phone number again.", code="device_unknown", status=401)
        user = device.user
        if not user.is_active:
            raise PinLoginError("Please verify your phone number again.", code="device_unknown", status=401)
        _, serializer = _checked(request, user)
        tu = _tenant_user(user)
        if tu is None or not tu.has_pin:
            raise PinLoginError("Create your PIN to continue.", code="pin_not_set", status=403)

        def reset_required():
            TrustedDevice.revoke_all_for(user)
            serializer._log_attempt("login", success=False, user=user, metadata={"reason": "pin_reset_required"})
            return PinLoginError("Too many wrong PINs. Confirm your phone number with a code to set a new PIN.",
                                 code="reset_required", status=403)

        if tu.pin_needs_reset:
            raise reset_required()
        required, after_days = _code_policy()
        last_seen = device.last_used_at or device.created_at
        if required and last_seen < timezone.now() - timezone.timedelta(days=after_days):
            raise PinLoginError("It's been a while. For your security, confirm it's you with a code.",
                                code="code_required", status=403)
        if tu.is_pin_locked():
            minutes = max(1, int((tu.pin_locked_until - timezone.now()).total_seconds() // 60) + 1)
            raise PinLoginError(f"Too many wrong PINs. Try again in {minutes} minute{'s' if minutes != 1 else ''}.",
                                code="locked", status=423, retry_in_minutes=minutes)

        if not tu.check_pin(str(pin or "")):
            tu.refresh_from_db(fields=["pin_attempts", "pin_locked_until", "pin_lockouts"])
            serializer._log_attempt("login", success=False, user=user, metadata={"reason": "wrong_pin"})
            if tu.pin_needs_reset:
                raise reset_required()
            if tu.is_pin_locked():
                raise PinLoginError(f"Too many wrong PINs. Try again in {tu.PIN_LOCK_MINUTES} minutes.",
                                    code="locked", status=423, retry_in_minutes=tu.PIN_LOCK_MINUTES)
            left = tu.PIN_MAX_ATTEMPTS - tu.pin_attempts
            raise PinLoginError(f"Wrong PIN. {left} attempt{'s' if left != 1 else ''} left.",
                                code="wrong_pin", status=401, attempts_left=left)

        device.last_used_at = timezone.now()
        device.save(update_fields=["last_used_at"])
        return mobile_session.issue_session(serializer, user, "MOBILE", method="pin")

    # ── Code off: phone number + PIN ──────────────────────────────────
    @classmethod
    def login_with_phone(cls, request, phone, pin, label=""):
        """
        For organizations with the sign-in code switched off: phone + PIN trusts
        this phone straight away. Refused with "code_required" when the
        organization asks for a code after all.
        """
        accounts = _member_accounts(str(phone or "").strip())
        if len(accounts) > 1:
            # Several lenders: the code flow lets the client pick one.
            raise PinLoginError("Confirm it's you with a code.", code="code_required", status=403)
        if not accounts:
            raise PinLoginError("Wrong phone number or PIN.", code="wrong_pin", status=401)
        user = accounts[0]
        _, serializer = _checked(request, user)
        required, _ = _code_policy()
        if required:
            raise PinLoginError("Confirm it's you with a code.", code="code_required", status=403)
        tu = _tenant_user(user)
        if tu is None or not tu.has_pin:
            raise PinLoginError("Wrong phone number or PIN.", code="wrong_pin", status=401)
        if tu.pin_needs_reset:
            raise PinLoginError(RESET_MESSAGE, code="reset_required", status=403)
        if tu.is_pin_locked():
            raise _lock_error(tu)
        if not tu.check_pin(str(pin or "")):
            tu.refresh_from_db(fields=["pin_attempts", "pin_locked_until", "pin_lockouts"])
            serializer._log_attempt("login", success=False, user=user, metadata={"reason": "wrong_pin"})
            if tu.pin_needs_reset:
                raise PinLoginError(RESET_MESSAGE, code="reset_required", status=403)
            if tu.is_pin_locked():
                raise _lock_error(tu)
            left = tu.PIN_MAX_ATTEMPTS - tu.pin_attempts
            raise PinLoginError(f"Wrong phone number or PIN. {left} attempt{'s' if left != 1 else ''} left.",
                                code="wrong_pin", status=401, attempts_left=left)

        device, raw = TrustedDevice.issue(user, label=label, pin_window_minutes=0)
        device.may_set_pin_until = None
        device.last_used_at = timezone.now()
        device.save(update_fields=["may_set_pin_until", "last_used_at"])
        session = mobile_session.issue_session(serializer, user, "MOBILE", method="phone_pin")
        tenant = get_tenant_model().objects.get(schema_name=user.tenant_schema)
        return {**session, "device": {
            "device_token": raw, "first_name": user.first_name or tu.first_name,
            "organization_name": tenant.organization_name, "phone_masked": mask_phone(user.phone_number),
        }}
