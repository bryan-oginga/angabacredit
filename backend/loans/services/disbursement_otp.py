"""
One-time code before any payout that actually moves money: M-Pesa B2C, a
bank integration or Kopo Kopo, plus retries of those. Manual disbursements
only record money already paid out, so they don't need one.

Why: a stolen session (JWT) or a compromised admin password is enough to
call the disburse API. A code sent to the acting staff member's own phone
means the attacker also needs that phone.

The code is bound to one staff member, one loan, and exactly what is being
sent: method, source account, destination and amount. A code issued for
"KES 5,000 to 0712…" can't be replayed to send to a different number.

Contacts changed in the last 24 hours don't get codes (CONTACT_HOLD). That
covers the next move after a compromise: change the admin's phone to your
own, or add a new admin with your phone, and receive the codes there. The
real owner has a day to notice before such a contact can authorise a
payout.

Codes go by SMS first and by email only when SMS can't be delivered, so a
compromised inbox (the usual way into the account) doesn't also hand over
the payout code.

State lives in the cache (Redis), the same as LoginOTPService. Set
DISBURSEMENT_OTP=0 in the env to switch it off platform-wide, e.g. during an
SMS outage. There's deliberately no per-tenant switch: anyone holding a
compromised admin account could turn that off.
"""
import hashlib
import json
import logging
import os
import secrets
from dataclasses import dataclass, field
from datetime import timedelta

from django.contrib.auth.hashers import check_password, make_password
from django.core.cache import cache
from django.db import connection
from django.utils import timezone
from rest_framework import status
from rest_framework.response import Response

from lendpoint.common.masking import mask_email, mask_phone

logger = logging.getLogger("loans.disbursement_otp")

OTP_TTL_SECONDS = 600            # 10 minutes
MAX_ATTEMPTS = 5
RESEND_AFTER_SECONDS = 30
MAX_SENDS_PER_HOUR = 10          # per staff member
CONTACT_HOLD = timedelta(hours=24)

EVENT = "disbursement_otp"


def enabled() -> bool:
    return os.getenv("DISBURSEMENT_OTP", "1") != "0"


def _key(ref):
    return f"disb_otp:{connection.schema_name}:{ref}"


def _user_key(kind, tenant_user):
    return f"disb_otp_{kind}:{connection.schema_name}:{tenant_user.pk}"


def fingerprint(tenant_user, loan, action, details) -> str:
    """Hash of everything that decides where the money goes and how much."""
    raw = json.dumps({
        "schema": connection.schema_name, "user": tenant_user.pk, "loan": loan.pk,
        "action": action, "amount": str(loan.disbursement_amount), "details": details,
    }, sort_keys=True, default=str)
    return hashlib.sha256(raw.encode()).hexdigest()


def contact_hold_until(tenant_user):
    """
    When this staff member's contacts become trusted for payout codes, or
    None if they already are.

    A newly added staff account counts as a contact change, except for the
    organisation's first staff account (the owner who signed up), so a new
    lender can still disburse on day one.
    """
    now = timezone.now()
    changed = tenant_user.contact_changed_at
    if changed and changed + CONTACT_HOLD > now:
        return changed + CONTACT_HOLD
    created = tenant_user.created_at
    if created and created + CONTACT_HOLD > now:
        from tenant_accounts.models.tenant_user import TenantUser
        older_staff = (TenantUser.objects.exclude(role="member").exclude(pk=tenant_user.pk)
                       .filter(created_at__lt=created).exists())
        if older_staff:
            return created + CONTACT_HOLD
    return None


def _fail(code, detail, http=status.HTTP_400_BAD_REQUEST, **extra):
    return Response({"code": code, "detail": detail, **extra}, status=http)


@dataclass
class Gate:
    """What gate() decided. `response` set means: return it from the view."""
    response: Response = None
    verified: bool = False
    _restore: dict = field(default=None, repr=False)

    def restore(self):
        """
        Make the code usable again after the payout itself was refused (e.g.
        daily cap reached, bank account not set up). The staff member fixes
        that and confirms again without waiting for a new SMS. The code stays
        bound to the same loan, amount and destination.
        """
        if self._restore:
            ref, entry = self._restore
            cache.set(_key(ref), entry, timeout=OTP_TTL_SECONDS)
            cache.delete(_auth_key(entry["loan"]))


# ── Service-level enforcement ─────────────────────────────────────────────
# gate() runs in the views. So that a future endpoint, admin action or script
# that forgets to call it still can't move money, the functions that actually
# send also refuse to run without a fresh, single-use authorisation that only
# a verified code creates:
#   • banking.services.payouts.queue_payout and
#     integrations.services.kopokopo_payments.queue_payout call
#     consume_authorization();
#   • the M-Pesa B2C path calls consume_authorization() before queueing the
#     Celery task and hands it a ticket (issue_ticket); the task refuses to
#     call Safaricom without one (consume_ticket).
# Someone with a shell on the server can still do anything the server can,
# including calling Safaricom with the stored keys; no code check stops that.

AUTH_TTL_SECONDS = 120
TICKET_TTL_SECONDS = 24 * 3600

NOT_AUTHORISED = "This payout wasn't confirmed with a code. Send it again from the loan page."


def _auth_key(loan_pk):
    return f"disb_auth:{connection.schema_name}:{loan_pk}"


def _ticket_key(loan_pk):
    return f"disb_ticket:{connection.schema_name}:{loan_pk}"


def authorize(loan, tenant_user):
    """
    Record that `tenant_user` confirmed a payout for `loan` with a valid code.
    gate() calls it, and tests do. Nothing else should.
    """
    cache.set(_auth_key(loan.pk), {"user": getattr(tenant_user, "pk", None)}, timeout=AUTH_TTL_SECONDS)


def consume_authorization(loan):
    """
    Use up the authorisation for this loan's payout, or raise ValidationError.
    Call it right before anything that sends money.
    """
    from django.core.exceptions import ValidationError
    if not enabled():
        return
    key = _auth_key(loan.pk)
    entry = cache.get(key)
    cache.delete(key)
    user = None
    if entry and entry.get("user"):
        from tenant_accounts.models.tenant_user import TenantUser
        user = TenantUser.objects.filter(pk=entry["user"], is_active=True).first()
    if user is None or not user.has_module_perm("loans", "disburse"):
        logger.error("[DisbursementOTP] Payout for loan %s refused: no confirmed code (schema=%s)",
                     loan.pk, connection.schema_name)
        raise ValidationError(NOT_AUTHORISED)


def issue_ticket(loan):
    """Allow one M-Pesa B2C task run for this loan (see consume_ticket)."""
    cache.set(_ticket_key(loan.pk), True, timeout=TICKET_TTL_SECONDS)


def consume_ticket(loan_pk) -> bool:
    """In the B2C task, right before calling Safaricom: False means don't send."""
    if not enabled():
        return True
    key = _ticket_key(loan_pk)
    ok = bool(cache.get(key))
    cache.delete(key)
    return ok


def gate(request, loan, action, details, summary) -> Gate:
    """
    Call before the payout, once the cheap checks pass.

    `details`: dict of what is sent and where (method, source, destination).
    `summary`: e.g. "KES 5,000 to Jane Doe (0712 345 678)". It goes into the
    SMS, so the staff member sees what they're authorising.

    The request body carries otp_ref + otp_code to confirm, or otp_resend to
    get a new code.
    """
    if not enabled():
        return Gate(verified=False)

    tenant_user = getattr(request, "tenant_user", None) or getattr(request.user, "tenant_profile", None)
    if tenant_user is None or tenant_user.role == "member":
        return Gate(response=_fail("otp_unavailable", "Only staff accounts can send payouts.",
                                   status.HTTP_403_FORBIDDEN))

    hold = contact_hold_until(tenant_user)
    if hold:
        from settings.utils import get_tenant_timezone_name
        from zoneinfo import ZoneInfo
        local = hold.astimezone(ZoneInfo(get_tenant_timezone_name()))
        return Gate(response=_fail(
            "otp_contact_hold",
            "Your phone number or email changed in the last 24 hours, so this account can't send payouts "
            f"until {local:%d %b, %H:%M}. Another admin can send it, or record a manual disbursement.",
            status.HTTP_403_FORBIDDEN, hold_until=hold.isoformat(),
        ))

    fp = fingerprint(tenant_user, loan, action, details)
    data = request.data
    ref = str(data.get("otp_ref") or "").strip()
    code = str(data.get("otp_code") or "").strip()

    if ref and code:
        entry = cache.get(_key(ref))
        if not entry or entry.get("user") != tenant_user.pk:
            return Gate(response=_fail("otp_expired", "That code has expired. Send a new one."))
        if entry["fp"] != fp:
            cache.delete(_key(ref))
            return Gate(response=_fail(
                "otp_expired", "The payout details changed after the code was sent. Send a new code."))
        if entry["attempts"] >= MAX_ATTEMPTS:
            return Gate(response=_locked(ref, entry, tenant_user, loan))
        if not check_password(code, entry["code_hash"]):
            entry["attempts"] += 1
            if entry["attempts"] >= MAX_ATTEMPTS:
                return Gate(response=_locked(ref, entry, tenant_user, loan))
            cache.set(_key(ref), entry, timeout=OTP_TTL_SECONDS)
            left = MAX_ATTEMPTS - entry["attempts"]
            return Gate(response=_fail("otp_invalid", f"Incorrect code. {left} attempt{'s' if left != 1 else ''} left.",
                                       attempts_left=left))
        cache.delete(_key(ref))
        cache.delete(_user_key("last", tenant_user))
        logger.info("[DisbursementOTP] Verified, user=%s loan=%s action=%s", tenant_user.pk, loan.pk, action)
        authorize(loan, tenant_user)
        return Gate(verified=True, _restore=(ref, entry))

    return Gate(response=_challenge(tenant_user, loan, fp, summary,
                                    resend=str(data.get("otp_resend", "")).lower() in ("1", "true", "yes")))


def _locked(ref, entry, tenant_user, loan):
    cache.delete(_key(ref))
    from lendpoint.common.security_alerts import SecurityAlertService
    SecurityAlertService.alert(
        "Disbursement OTP lockout",
        f"schema={connection.schema_name} staff={tenant_user.pk} loan={loan.pk}: {MAX_ATTEMPTS} wrong codes",
        key=f"{connection.schema_name}:{tenant_user.pk}",
    )
    logger.warning("[DisbursementOTP] Locked after %s wrong codes, user=%s loan=%s",
                   MAX_ATTEMPTS, tenant_user.pk, loan.pk)
    return _fail("otp_locked", "Too many incorrect codes. Send a new code to try again.")


def _challenge(tenant_user, loan, fp, summary, resend=False):
    now = timezone.now().timestamp()
    last = cache.get(_user_key("last", tenant_user))
    if last:
        pending = cache.get(_key(last["ref"]))
        if pending and pending["fp"] == fp:
            wait = int(last["at"] + RESEND_AFTER_SECONDS - now)
            if not resend or wait > 0:
                # Same payout asked again (double click, or Resend pressed too
                # soon): keep the code already sent instead of texting another.
                return _required(last["ref"], pending["sent_to"], max(wait, 0), resent=False)
            cache.delete(_key(last["ref"]))

    sends = cache.get(_user_key("sends", tenant_user)) or 0
    if sends >= MAX_SENDS_PER_HOUR:
        return _fail("otp_rate_limited", "Too many codes sent in the last hour. Try again later.",
                     status.HTTP_429_TOO_MANY_REQUESTS)

    code = f"{secrets.randbelow(1_000_000):06d}"
    sent_to = _deliver(tenant_user, code, loan, summary)
    if not sent_to:
        return _fail("otp_delivery_failed",
                     "We couldn't send your confirmation code. Check the phone number on your profile and try again.",
                     status.HTTP_503_SERVICE_UNAVAILABLE)

    ref = secrets.token_urlsafe(24)
    cache.set(_key(ref), {"user": tenant_user.pk, "loan": loan.pk, "fp": fp, "attempts": 0,
                          "code_hash": make_password(code), "sent_to": sent_to}, timeout=OTP_TTL_SECONDS)
    cache.set(_user_key("last", tenant_user), {"ref": ref, "at": now}, timeout=OTP_TTL_SECONDS)
    cache.set(_user_key("sends", tenant_user), sends + 1, timeout=3600)
    logger.info("[DisbursementOTP] Code sent, user=%s loan=%s via=%s", tenant_user.pk, loan.pk, sent_to)
    return _required(ref, sent_to, RESEND_AFTER_SECONDS, resent=resend)


def _required(ref, sent_to, resend_in, resent):
    return Response({
        "code": "otp_required",
        "detail": f"Enter the code we sent to {sent_to}.",
        "otp_ref": ref, "sent_to": sent_to, "expires_in": OTP_TTL_SECONDS,
        "resend_in": resend_in, "resent": resent,
    }, status=status.HTTP_428_PRECONDITION_REQUIRED)


def _deliver(tenant_user, code, loan, summary):
    """SMS first. Email only if the SMS didn't go. Returns where it went, or ''."""
    from notifications.services.dispatcher import NotificationDispatcher

    context = {"otp_code": code, "first_name": tenant_user.first_name or "there",
               "summary": summary, "loan_ref": loan.application_ref}
    attempts = (
        ("sms", {"email": None, "phone_number": tenant_user.phone_number, "name": tenant_user.first_name},
         True, f"your phone {mask_phone(tenant_user.phone_number)}"),
        ("email", {"email": tenant_user.email, "phone_number": None, "name": tenant_user.first_name},
         False, f"your email {mask_email(tenant_user.email)}"),
    )
    for channel, recipient, send_sms, label in attempts:
        if not (recipient["email"] or recipient["phone_number"]):
            continue
        try:
            sent = NotificationDispatcher().trigger(
                event=EVENT, recipient=recipient, context=context, send_sms=send_sms, push=False,
            ) or {}
        except Exception as exc:
            logger.warning("[DisbursementOTP] %s delivery failed, user=%s: %s", channel, tenant_user.pk, exc)
            continue
        if sent.get(channel):
            return label
    return ""
