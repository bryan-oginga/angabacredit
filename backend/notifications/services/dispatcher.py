import logging
from django.db import connection
from django_tenants.utils import get_public_schema_name
from notifications.services.email_service import EmailService
from notifications.services.sms_service import SMSService
from notifications.services.template_loader import load_notification_templates
from notifications.services.recipient_resolver import RecipientResolver
from notifications.template_map import TEMPLATE_MAP

logger = logging.getLogger(__name__)

# Delivery mechanism for an active verification flow — never gated by the
# per-event preference, since disabling its only channel would silently
# break that feature rather than just changing a preference. staff_credentials
# is the only way a newly created (or reset) staff member learns their login,
# so it must always go out regardless of the tenant's per-event preferences.
# loan_quote: sent only when staff press "Email" on the Loan Calculator.
_NON_CONFIGURABLE_EVENTS = {"contact_change_otp", "staff_credentials", "loan_quote", "disbursement_otp", "admin_added"}

# Sign-in and security codes ignore even the organization's master Email/SMS
# switches: a tenant turning off client messages must not lock its own staff out.
# member_credentials_resent: only ever sent when staff press "Send new password" for that client,
# so the organisation's master switches (which stop automatic client messages) don't block it.
_ALWAYS_SEND_EVENTS = {"login_otp", "password_reset_otp", "pin_login_otp", "contact_change_otp", "staff_credentials",
                       "email_verification", "disbursement_otp", "admin_added", "member_credentials_resent"}

# Sent even when the tenant has used up its SMS allowance on LendPoint's
# account (clients.services.platform_sms) — codes and passwords someone needs
# to sign in. They still count toward the allowance.
_ESSENTIAL_SMS_EVENTS = _ALWAYS_SEND_EVENTS | {"member_activation", "member_credentials_resent"}


# Client-facing loan events that should also land in the client's in-app
# inbox (and as a phone push from the mobile app). Their callers pass only
# contact details, no user_id, so the dispatcher looks the client up by phone.
# event key → (InAppNotification.event_type, short title)
MEMBER_IN_APP_EVENTS = {
    "loan_disbursement":             ("loan_disbursed", "Disbursement"),
    "loan_topup":                    ("loan_disbursed", "Top-up"),
    "loan_repayment_received":       ("loan_repayment", "Payment received"),
    "loan_fully_repaid":             ("loan_repayment", "Fully repaid"),
    "loan_repayment_reminder":       ("loan_overdue",   "Instalment due soon"),
    "loan_repayment_reminder_today": ("loan_overdue",   "Instalment due today"),
    "loan_missed_payment":           ("loan_overdue",   "Missed instalment"),
    "loan_overdue":                  ("loan_overdue",   "Instalment overdue"),
    "loan_penalty_applied":          ("loan_overdue",   "Late fee"),
}


def _member_user_id(phone, email):
    """The client's login user id in the current tenant schema, or None."""
    if connection.schema_name == get_public_schema_name() or not (phone or email):
        return None
    try:
        from tenant_accounts.models import TenantUser
        qs = TenantUser.objects.filter(role="member")
        match = qs.filter(phone_number=phone).first() if phone else None
        if match is None and email:
            match = qs.filter(email__iexact=email).first()
        return match.user_id if match else None
    except Exception:
        logger.warning("[InApp] Could not resolve member for in-app notification", exc_info=True)
        return None


class NotificationDispatcher:
    @staticmethod
    def _channel_flags(event=None):
        """
        Returns (email_allowed, sms_allowed) from the tenant's
        OrganizationSettings → NotificationPreferences master switches,
        ANDed with the per-event NotificationEventPreference when `event`
        is a configurable "tenant"-scope event (settings.Organization →
        Notifications self-service page).

        Shared/system sends (running in the public schema, e.g. billing
        reminders, platform marketing) have no tenant preferences to read
        and are never gated here.
        """
        if connection.schema_name == get_public_schema_name() or event in _ALWAYS_SEND_EVENTS:
            return True, True

        try:
            from settings.models.notification_prefferences import NotificationPreferences
            prefs = NotificationPreferences.for_tenant()
            email_allowed, sms_allowed = prefs.email_enabled, prefs.sms_enabled
        except Exception:
            logger.exception("Failed to load NotificationPreferences — defaulting to enabled")
            email_allowed, sms_allowed = True, True

        is_tenant_scope_event = (
            event is not None
            and event not in _NON_CONFIGURABLE_EVENTS
            and TEMPLATE_MAP.get(event, {}).get("scope") == "tenant"
        )
        if is_tenant_scope_event:
            try:
                from settings.models.notification_event_preference import NotificationEventPreference
                event_prefs = NotificationEventPreference.for_event(event)
                email_allowed = email_allowed and event_prefs.email_enabled
                sms_allowed = sms_allowed and event_prefs.sms_enabled
            except Exception:
                logger.exception(
                    f"[{event}] Failed to load NotificationEventPreference — ignoring per-event gate"
                )

        return email_allowed, sms_allowed

    @staticmethod
    def _log(event, reference_id, status, email=None, phone=None, error=None,
              recipient=None, sent_by=None, metadata=None):
        """
        Persist a delivery-log row for a send attempt. Best-effort: a
        logging failure must never take down the notification flow itself.

        notifications.NotificationLog lives in TENANT_APPS — its table only
        exists inside tenant schemas. Every "shared"-scope event (trial
        expiry, suspend/reactivate, billing reminders, manual platform
        sends) dispatches from the PUBLIC schema, where that table doesn't
        exist — writing there silently failed. Route public-schema sends to
        communications.PlatformNotificationLog instead, which lives in the
        public schema for exactly this reason.
        """
        try:
            log_metadata = dict(metadata or {})
            if error:
                log_metadata["error"] = error

            if connection.schema_name == get_public_schema_name():
                from communications.models import PlatformNotificationLog
                from clients.models.client import Client

                PlatformNotificationLog.objects.create(
                    event=event,
                    client=recipient if isinstance(recipient, Client) else None,
                    channel="email" if email else "sms",
                    status=status,
                    recipient_email=email,
                    recipient_phone=phone,
                    error=error,
                    sent_by=sent_by,
                    metadata=log_metadata or None,
                )
            else:
                from notifications.models.notification_log import NotificationLog
                NotificationLog.objects.create(
                    event=event,
                    reference_id=reference_id,
                    recipient_email=email,
                    recipient_phone=phone,
                    status=status,
                    metadata=log_metadata or None,
                )
        except Exception:
            logger.exception(f"[{event}] Failed to write NotificationLog (status={status})")

    def trigger(self, event, recipient, context=None, attachments=None,
                user_id=None, push=True, title=None, data=None, priority="normal",
                sent_by=None, log_metadata=None, send_sms=True):
        """
        Dispatch notifications for a given event.
        - Email + SMS (existing, unchanged)
        - WebSocket push to browser (new)
        - InAppNotification saved to DB (new)

        Args:
            event       : template_map key e.g. "loan_applied"
            recipient   : email/phone/model instance (existing behaviour)
            context     : template context dict
            attachments : email attachments
            user_id     : int — who receives the in-app notification
            push        : bool — whether to push via WebSocket (default True)
            title       : override notification title (falls back to subject)
            data        : dict — deep-link payload e.g. {"loan_id": 42}
            priority    : "low" | "normal" | "high"
            sent_by     : GlobalUser — set for admin-initiated manual/campaign sends,
                          recorded on the delivery log row. None for system triggers.
            log_metadata: dict — extra data persisted on the delivery log row
                          (e.g. {"threshold": 30} for dormant re-engagement
                          debouncing). Merged with an "error" key on failure.
            send_sms    : bool — set False to suppress the SMS channel for this
                          call while still sending email/in-app/push (e.g. a
                          per-installment repayment receipt where only the
                          final "loan closed" event should text the member).

        Returns {"email": bool, "sms": bool} — which channels actually sent.
        A channel skipped (no address, disabled in settings, SMS not
        configured) is False. Existing callers ignore the return value.
        """
        context     = context     or {}
        attachments = attachments or []
        reference_id = str(
            context.get("loan_ref") or context.get("member_ref") or user_id or ""
        )

        try:
            # 1️⃣ Load templates
            email_body, sms_body, subject = load_notification_templates(event, context)

            # 2️⃣ Resolve recipient
            resolved       = RecipientResolver.resolve(recipient)
            email_to_send  = resolved["email"]
            phone_to_send  = resolved["phone"]
            recipient_name = resolved["name"]

            from lendpoint.common.masking import mask_email, mask_phone
            logger.info(
                f"[{event}] Resolved recipient → "
                f"name={recipient_name}, email={mask_email(email_to_send)}, phone={mask_phone(phone_to_send)}"
            )

            email_allowed, sms_allowed = self._channel_flags(event)

            # 3️⃣ Send email
            # A failing email provider must not stop the SMS below — e.g. the
            # activation message carrying a client's password. The error is
            # kept and re-raised only if no channel succeeded (so Celery can
            # retry without re-sending anything that already went out).
            email_sent = False
            email_error = None
            if not email_to_send:
                logger.warning(f"[{event}] No valid email for {recipient_name}")
            elif not email_allowed:
                logger.info(f"[{event}] Email suppressed for {recipient_name} — email notifications disabled in organization settings")
            else:
                try:
                    EmailService().send_raw(
                        subject=subject,
                        body=email_body,
                        to_email=email_to_send,
                        attachments=attachments,
                    )
                    email_sent = True
                    logger.info(f"[{event}] Email sent to {email_to_send}")
                    self._log(event, reference_id, "sent", email=email_to_send, recipient=recipient,
                              sent_by=sent_by, metadata=log_metadata)
                except Exception as exc:
                    email_error = exc
                    logger.error(f"[{event}] Email failed for {email_to_send}: {exc}", exc_info=True)
                    self._log(event, reference_id, "failed", email=email_to_send, error=str(exc),
                              recipient=recipient, sent_by=sent_by, metadata=log_metadata)

            # 4️⃣ Send SMS
            sms_sent = False
            if not send_sms:
                logger.info(f"[{event}] SMS suppressed for {recipient_name} — caller opted out (send_sms=False)")
            elif not phone_to_send:
                logger.warning(f"[{event}] No valid phone for {recipient_name}")
            elif not sms_allowed:
                logger.info(f"[{event}] SMS suppressed for {recipient_name} — SMS notifications disabled in organization settings")
            else:
                try:
                    SMSService().send_raw(phone_number=phone_to_send, message=sms_body,
                                          essential=event in _ESSENTIAL_SMS_EVENTS)
                    sms_sent = True
                    logger.info(f"[{event}] SMS sent to {phone_to_send}")
                    self._log(event, reference_id, "sent", phone=phone_to_send, recipient=recipient,
                              sent_by=sent_by, metadata=log_metadata)
                except Exception as sms_exc:
                    from integrations.exceptions import IntegrationNotConfigured
                    from clients.services.platform_sms import PlatformSMSLimitReached
                    if isinstance(sms_exc, PlatformSMSLimitReached):
                        # Used up their allowance on LendPoint's SMS account —
                        # expected, not an error, and retrying won't help.
                        logger.warning(f"[{event}] SMS not sent — {sms_exc}")
                        self._log(event, reference_id, "failed", phone=phone_to_send,
                                  error="SMS limit reached", recipient=recipient,
                                  sent_by=sent_by, metadata=log_metadata)
                    elif isinstance(sms_exc, IntegrationNotConfigured):
                        logger.warning(
                            f"[{event}] SMS skipped — no SMSConfig configured for tenant "
                            f"'{connection.schema_name}' | phone={phone_to_send}"
                        )
                        from django.conf import settings as dj_settings
                        if dj_settings.DEBUG:
                            # Local dev: show what would have been sent (OTP
                            # codes, passwords) so phone testing can continue.
                            logger.warning(f"[DEV SMS — not sent] to={phone_to_send} | {sms_body}")
                    else:
                        logger.error(
                            f"[{event}] SMS failed | tenant='{connection.schema_name}' "
                            f"| phone={phone_to_send} | error={sms_exc}",
                            exc_info=True,
                        )
                        from django.conf import settings as dj_settings
                        if dj_settings.DEBUG:
                            # Local dev (e.g. a placeholder SMS config): show
                            # what would have been sent.
                            logger.warning(f"[DEV SMS — not sent] to={phone_to_send} | {sms_body}")
                        self._log(
                            event, reference_id, "failed",
                            phone=phone_to_send, error=str(sms_exc),
                            recipient=recipient, sent_by=sent_by, metadata=log_metadata,
                        )
                        # Only re-raise (→ Celery autoretry) when nothing has
                        # succeeded yet for this trigger() call. If email
                        # already went out, retrying would re-send it — a
                        # worse outcome than one channel silently failing.
                        if not email_sent:
                            raise

            if email_error is not None and not email_sent and not sms_sent:
                raise email_error

            # 5️⃣ In-app notification + WebSocket push (+ phone push via Expo)
            in_app_event, in_app_title = event, None
            in_app_body, in_app_data = sms_body, data
            if user_id is None and push and event in MEMBER_IN_APP_EVENTS:
                user_id = _member_user_id(phone_to_send, email_to_send)
                in_app_event, in_app_title = MEMBER_IN_APP_EVENTS[event]
                # A one-liner that fits the inbox (the SMS text is long and
                # signed); loan_ref lets the app open that loan on tap.
                from notifications.in_app_messages import in_app_message
                in_app_body = in_app_message(event, context, sms_body)
                if (context or {}).get("loan_ref"):
                    in_app_data = {**(data or {}), "loan_ref": str(context["loan_ref"])}
            if push and user_id:
                from notifications.services.push_service import push_notification
                push_notification(
                    event_type = in_app_event,
                    user_id    = user_id,
                    title      = title or in_app_title or subject,
                    message    = in_app_body,
                    data       = in_app_data,
                    priority   = priority,
                )

            return {"email": email_sent, "sms": sms_sent}

        except Exception as e:
            logger.exception(f"[{event}] Dispatch failed for {recipient}: {e}")
            raise