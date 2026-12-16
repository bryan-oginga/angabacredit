"""Customer inquiries: saving the website's contact form and emailing staff replies."""
import logging

from django.conf import settings
from django.utils import timezone
from django.utils.html import escape, linebreaks

from support.models import Inquiry, InquiryReply

logger = logging.getLogger(__name__)

LIMITS = {"name": 150, "email": 254, "phone": 40, "subject": 255, "message": 5000}


def create_from_contact_form(data, ip=None):
    """Saves a contact-form message in Angaba's workspace. Returns the Inquiry, or raises ValueError."""
    clean = {k: str(data.get(k) or "").strip()[:n] for k, n in LIMITS.items()}
    missing = [k for k in ("name", "email", "message") if not clean[k]]
    if missing:
        raise ValueError(f"Missing: {', '.join(missing)}")
    from django.core.validators import validate_email
    from django.core.exceptions import ValidationError
    try:
        validate_email(clean["email"])
    except ValidationError:
        raise ValueError("Invalid email address")

    from django_tenants.utils import schema_context
    with schema_context(settings.SINGLE_TENANT_SCHEMA):
        return Inquiry.objects.create(ip_address=ip or None, **clean)


def _reply_html(inquiry, body, staff_name):
    org = settings.PLATFORM_NAME
    asked = escape(inquiry.message).replace("\n", "<br>")
    when = timezone.localtime(inquiry.created_at).strftime("%d %b %Y, %H:%M")
    return f"""<div style="font-family:Arial,Helvetica,sans-serif;font-size:15px;line-height:1.6;color:#1f2937;max-width:640px">
<p>Dear {escape(inquiry.name)},</p>
{linebreaks(escape(body))}
<p>Kind regards,<br>{escape(staff_name or org)}<br>{escape(org)}<br>
<a href="mailto:{settings.SUPPORT_EMAIL}">{settings.SUPPORT_EMAIL}</a></p>
<hr style="border:none;border-top:1px solid #e5e7eb;margin:24px 0">
<p style="color:#6b7280;font-size:13px">On {when} you wrote:</p>
<blockquote style="margin:0;padding-left:12px;border-left:3px solid #e5e7eb;color:#6b7280;font-size:13px">{asked}</blockquote>
</div>"""


def send_reply(inquiry, body, user=None, staff_name=""):
    """Emails the reply to the customer and records it. Returns the InquiryReply (status sent or failed)."""
    from notifications.services.email_service import EmailService, _brevo_error

    subject = f"Re: {inquiry.subject}" if inquiry.subject else f"Your message to {settings.PLATFORM_NAME}"
    reply = InquiryReply(inquiry=inquiry, body=body, sent_by=user, sent_by_name=staff_name[:150])
    try:
        EmailService().send_raw(subject, _reply_html(inquiry, body, staff_name), inquiry.email)
    except Exception as exc:
        logger.exception("[Inquiry] Reply to %s failed", inquiry.email)
        reply.status = InquiryReply.Status.FAILED
        reply.error = _brevo_error(exc)[:2000]
    reply.save()
    if reply.status == InquiryReply.Status.SENT:
        inquiry.status = Inquiry.Status.REPLIED
        inquiry.last_reply_at = reply.created_at
        inquiry.save(update_fields=["status", "last_reply_at", "updated_at"])
    return reply
