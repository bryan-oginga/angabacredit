import os
import base64
import logging
from sib_api_v3_sdk import ApiClient, Configuration
from sib_api_v3_sdk.api.transactional_emails_api import TransactionalEmailsApi
from sib_api_v3_sdk.models.send_smtp_email import SendSmtpEmail
from django.conf import settings as dj_settings
from django.db import connection
from django_tenants.utils import get_public_schema_name

logger = logging.getLogger(__name__)


def _get_tenant_sender():
    """
    Returns (sender_name, sender_email) from the current tenant's OrganizationProfile.
    Falls back to platform env vars when running in the public schema or on error.
    """
    default_email = dj_settings.DEFAULT_FROM_EMAIL
    default_name  = dj_settings.PLATFORM_NAME

    if connection.schema_name == get_public_schema_name():
        return default_name, default_email

    try:
        from settings.models.organization_profile import OrganizationProfile
        profile = OrganizationProfile.objects.filter(id=1).first()
        if not profile:
            return default_name, default_email

        # The trading name, else the organization name (notification_from_name is no longer used).
        sender_name  = (profile.trading_name or "").strip() or profile.organization_name or default_name
        sender_email = profile.notification_from_email or default_email
        return sender_name, sender_email
    except Exception:
        logger.exception("Failed to load OrganizationProfile for email sender — using platform defaults")
        return default_name, default_email


def _brevo_error(exc) -> str:
    """Brevo's ApiException carries the useful part in .body (JSON); fall back to str()."""
    body = getattr(exc, "body", None)
    status = getattr(exc, "status", None)
    if body:
        return f"HTTP {status}: {body}" if status else str(body)
    return str(exc)


class EmailService:
    def __init__(self):
        configuration = Configuration()
        configuration.api_key['api-key'] = os.getenv('BREVO_API_KEY')
        self.client = TransactionalEmailsApi(ApiClient(configuration))

    def send_raw(self, subject, body, to_email, attachments=None):
        # Local dev has no Brevo key: print the email to the server log
        # (docker logs lendpoint_web_dev) instead of failing, so codes and
        # passwords can still be read while testing. Production has the key.
        from django.conf import settings as dj_settings
        if dj_settings.DEBUG and not os.getenv('BREVO_API_KEY'):
            import re
            text = re.sub(r"<(style|script)[^>]*>.*?</\1>", " ", body or "", flags=re.S)
            text = re.sub(r"<[^>]+>", " ", text)
            text = re.sub(r"\s+", " ", text).strip()
            logger.warning(f"[DEV EMAIL — not sent] to={to_email} | subject={subject} | {text[:1200]}")
            from publicaudit.services import delivery_log
            delivery_log.record(channel="email", status="skipped", recipient=to_email, subject=subject,
                                provider="dev (no Brevo key)")
            return None

        sender_name, sender_email = _get_tenant_sender()

        email = SendSmtpEmail(
            to=[{"email": to_email}],
            sender={"email": sender_email, "name": sender_name},
            subject=subject,
            html_content=body,
        )

        if attachments:
            # Brevo's API expects attachment content as base64 text — raw PDF
            # bytes decoded as UTF-8 raises UnicodeDecodeError (PDFs aren't
            # valid UTF-8), which silently kills the whole send.
            email.attachment = [
                {
                    "name": filename,
                    "content": base64.b64encode(
                        content if isinstance(content, bytes) else content.encode()
                    ).decode("ascii"),
                }
                for filename, content, mime_type in attachments
            ]

        from publicaudit.services import delivery_log
        log = dict(channel="email", recipient=to_email, subject=subject, provider="brevo",
                   sender=f"{sender_name} <{sender_email}>")
        try:
            response = self.client.send_transac_email(email)
            delivery_log.record(status="accepted", response=response, **log)
            return response
        except Exception as e:
            logger.error(f"Failed to send email to {to_email}: {e}")
            delivery_log.record(status="failed", error=_brevo_error(e), **log)
            raise e
