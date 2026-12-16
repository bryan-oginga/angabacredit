import re

from django.template import Context, Template
from django.template.loader import render_to_string
from django.utils.html import escape
from django.conf import settings
from notifications.template_map import TEMPLATE_MAP

_HTML_TAG_RE = re.compile(r"<[a-zA-Z!/][^>]*>")


def _render_template_string(body, context):
    return Template(body).render(Context(context)) if body else ""


def _wrap_plain_email_body(rendered_body):
    """
    Admin-authored custom email bodies (MessageTemplate.email_body,
    NotificationEventPreference.custom_email_body) are plain text with
    {{ placeholders }} — business admins shouldn't need to hand-write HTML.
    Sent as-is, raw newlines get dropped by the email client since it's
    delivered as html_content, collapsing the message into one line.

    Wrap plain text in a minimal styled shell and turn newlines into <br>.
    Skipped if the body already contains real markup, so a tenant who
    deliberately wrote HTML isn't double-escaped.
    """
    if not rendered_body or _HTML_TAG_RE.search(rendered_body):
        return rendered_body
    return (
        '<div style="font-family: Arial, Helvetica, sans-serif; font-size: 14px; '
        'line-height: 1.6; color: #1f2933;">'
        + escape(rendered_body).replace("\n", "<br>")
        + "</div>"
    )


def platform_url():
    """This system's own site, e.g. https://angabalokolumcredit.com (email icons live under /static/)."""
    return f"https://{settings.BASE_DOMAIN}"


def platform_context():
    """What every notification template may use for the system's own name and site."""
    return {"platform_name": settings.PLATFORM_NAME, "platform_url": platform_url()}


def _wrap_branded_layout(body, subject, brand=None):
    """
    Platform-edited bodies (MessageTemplate) are just the message — a few
    paragraphs. Sent bare they arrive as unstyled HTML, so put them in the
    platform email layout (wordmark, card, footer). Skipped when the body is
    already a full document, so a template written with its own layout keeps it.
    Tables alone don't count: body fragments use them for alignment.
    """
    if not body or re.search(r"<html|<body", body, re.I):
        return body
    from django.utils import timezone
    from django.utils.safestring import mark_safe
    return render_to_string("shared/emails/_branded_layout.html", {
        "body": mark_safe(body),
        "subject": subject,
        "platform_name": settings.PLATFORM_NAME,
        "platform_url": platform_url(),
        "year": timezone.now().year,
        "brand": brand,
    })


def _load_db_template(event_key):
    """
    Admin-editable override, checked before the file-based TEMPLATE_MAP so a
    template edited in the platform admin portal takes effect immediately —
    no deploy required. Returns None if no active row exists for this key.
    """
    try:
        from communications.models import MessageTemplate
        return MessageTemplate.objects.filter(event_key=event_key, is_active=True).first()
    except Exception:
        # Table may not exist yet in schemas that haven't migrated (or the
        # app isn't installed there) — fall back to file templates silently.
        return None


def _load_tenant_event_override(event_key):
    """
    The tenant's own per-event customization (Organization → Notifications
    self-service page) — only meaningful for "tenant"-scope events, since
    that's the only self-service preference model that exists. Returns None
    for shared/system events, unknown event_keys, or when the app/table
    isn't available yet (schemas mid-migration).
    """
    if TEMPLATE_MAP.get(event_key, {}).get("scope") != "tenant":
        return None
    try:
        from settings.models.notification_event_preference import NotificationEventPreference
        return NotificationEventPreference.for_event(event_key)
    except Exception:
        return None


def _payment_context():
    try:
        from integrations.models.payment_provider import PaymentProvider
        primary = PaymentProvider.primary()
    except Exception:
        primary = None
    if not primary:
        return {"payment_instructions": ""}
    return {"payment_instructions": primary.instructions(),
            "payment_needs_account": primary.account_type == "paybill"}


def load_notification_templates(event_key, context=None):
    """
    Loads email + SMS templates for a given notification event, composing
    overrides in priority order:
      1. File-based defaults (notifications/template_map.py) — the fallback.
      2. Global admin-editable override (communications.MessageTemplate) —
         platform-level, wholesale (email+sms+subject together). Currently
         only ever set for "shared"-scope events; some of those (e.g.
         dormant_re_engagement) have no file template at all and rely on
         this being checked first.
      3. The tenant's own per-event customization (NotificationEventPreference)
         — only for "tenant"-scope events, applied independently per
         channel, so a tenant can customize just the SMS wording for an
         event and keep the default email, or vice versa.
    Returns: (email_body, sms_body, subject)
    """
    context = {**platform_context(), **(context or {})}
    # A lender's emails to its own clients and staff carry its name, logo and
    # contacts instead of the platform's (shared/emails/_branded_layout.html).
    config = TEMPLATE_MAP.get(event_key, {})
    if "brand" not in context and (config.get("scope") == "tenant" or config.get("tenant_branded")):
        from notifications.services.branding import tenant_brand
        context["brand"] = tenant_brand()
    # Money in a lender's messages is in its own currency (Settings →
    # Localization): "{{ currency }} {{ amount_due }}" → "UGX 50,000".
    if "currency" not in context and config.get("scope") == "tenant":
        from settings.utils import tenant_currency_code
        context["currency"] = tenant_currency_code()
    # The lender's primary payment provider (Settings → Integrations →
    # Payments), e.g. "MTN MoMo merchant code 123456" — quoted instead of the
    # M-Pesa paybill in reminders when set.
    if "payment_instructions" not in context and config.get("scope") == "tenant":
        context.update(_payment_context())

    db_template = _load_db_template(event_key)
    if db_template is not None:
        sms_body = _render_template_string(db_template.sms_body, context)
        subject = db_template.default_subject or f"{settings.PLATFORM_NAME} Notification"
        email_body = _wrap_plain_email_body(_render_template_string(db_template.email_body, context))
        # Platform templates go out from the platform, so they get its layout;
        # tenant-scope events are sent as the tenant and stay unbranded.
        if TEMPLATE_MAP.get(event_key, {}).get("scope") != "tenant":
            email_body = _wrap_branded_layout(email_body, subject, context.get("brand"))
    else:
        if event_key not in TEMPLATE_MAP:
            raise ValueError(f"Unknown event_key: {event_key}")

        template_config = TEMPLATE_MAP[event_key]

        # ✅ Render email template
        email_body = render_to_string(template_config["email_template"], context)

        # Render SMS template (optional — some events are email-only)
        sms_template = template_config.get("sms_template")
        sms_body = render_to_string(sms_template, context) if sms_template else ""

        # ✅ Use default subject (or allow override later)
        subject = template_config.get("default_subject", f"{settings.PLATFORM_NAME} Notification")

    event_pref = _load_tenant_event_override(event_key)
    if event_pref is not None:
        if event_pref.use_custom_email and event_pref.custom_email_body:
            email_body = _wrap_plain_email_body(_render_template_string(event_pref.custom_email_body, context))
            subject = event_pref.custom_email_subject or subject
        if event_pref.use_custom_sms and event_pref.custom_sms_body:
            sms_body = _render_template_string(event_pref.custom_sms_body, context)

    return email_body, sms_body, subject
