"""
Email conversations with leads and clients, from the admin portal — written
there, sent from the system, replies captured back into the same thread, and
delivered / opened / clicked / bounced shown on every message. Replaces
copy-pasting drafts into Gmail (asked for 2026-12-07).

Sending: Brevo, From CONVERSATION_FROM_EMAIL (default: PLATFORM_NAME
<DEFAULT_FROM_EMAIL>, Angaba's support@ address), Reply-To reply+<token>@CONVERSATION_INBOUND_DOMAIN.
Tracking: Brevo's transactional webhook → apply_brevo_event().
Replies: Brevo Inbound Parsing on CONVERSATION_INBOUND_DOMAIN (MX records
point it at Brevo) → handle_inbound() files the reply under the conversation
whose token it was sent to, and texts the operator.

Until CONVERSATION_INBOUND_DOMAIN is set, Reply-To is CONVERSATION_REPLY_TO
(or the From address), so replies land in a normal mailbox instead of
bouncing.
"""
import html
import logging
import os
import re

from django.core.cache import cache
from django.db import transaction
from django.utils import timezone

from communications.models import EmailMessage

logger = logging.getLogger("communications")

SIGNATURE = "Brian\nLendPoint · WhatsApp 0799 043 853"
ALERT_PHONE = "0799043853"

_TOKEN_RE = re.compile(r"reply\+([A-Za-z0-9]{8,32})@", re.IGNORECASE)
_URL_RE = re.compile(r"(https?://[^\s<]+)")


# ── Settings ──────────────────────────────────────────────────────────────────

def _env(name, default=""):
    return (os.getenv(name) or default).strip()


def sender():
    from django.conf import settings
    return (_env("CONVERSATION_FROM_NAME", settings.PLATFORM_NAME),
            _env("CONVERSATION_FROM_EMAIL", settings.DEFAULT_FROM_EMAIL))


def reply_to_for(message: EmailMessage) -> str:
    domain = _env("CONVERSATION_INBOUND_DOMAIN")
    if domain:
        return f"reply+{message.reply_token}@{domain}"
    return _env("CONVERSATION_REPLY_TO") or sender()[1]


# ── Who a conversation is with ────────────────────────────────────────────────

def resolve_party(lead=None, client=None):
    """(lead, client) with whichever was missing filled in where linked."""
    from leads.models import Lead
    if client is not None and lead is None:
        lead = Lead.objects.filter(client=client).first()
    if lead is not None and client is None:
        client = lead.client
    return lead, client


def party_email(lead=None, client=None):
    if lead is not None and lead.email:
        return lead.email
    if client is not None:
        return client.organization_email
    return ""


def party_names(lead=None, client=None):
    """(first name, organization name, workspace url) for templates."""
    first = ""
    org = ""
    url = ""
    if client is not None:
        first = (client.first_name or "").strip().split(" ")[0].title()
        org = client.organization_name or ""
        url = f"https://{client.subdomain}.lendpoint.africa"
    if lead is not None:
        first = first or (lead.contact_name or "").strip().split(" ")[0].title()
        org = org or lead.organization_name or ""
        if not url and lead.subdomain:
            url = f"https://{lead.subdomain}.lendpoint.africa"
    return first or "there", org or "your organisation", url or "https://www.lendpoint.africa"


# ── Quick templates (fill-in follow-ups, no copy-paste) ───────────────────────

QUICK_TEMPLATES = [
    {
        "key": "cant_login",
        "label": "Can't log in",
        "subject": "Getting into your {org} workspace",
        "body": (
            "Hi {first},\n\n"
            "I noticed you had trouble logging in to {org}. Sorry about that.\n\n"
            "Go to {url}, tap \"Forgot password\" and set a new password. You'll be straight in.\n\n"
            "Prefer a hand? Reply here or WhatsApp me and I'll walk you through it in 5 minutes."
        ),
    },
    {
        "key": "not_logged_in",
        "label": "Hasn't logged in yet",
        "subject": "Your {org} workspace is waiting",
        "body": (
            "Hi {first},\n\n"
            "Your LendPoint workspace for {org} is ready at {url}. Your login details are in our "
            "welcome email (check spam if you can't see it).\n\n"
            "Can't find it? Tap \"Forgot password\" on the login page and you'll be in within a minute.\n\n"
            "Happy to show you around on a quick call. Just reply with a good time."
        ),
    },
    {
        "key": "trial_ending",
        "label": "Trial ending",
        "subject": "Your {org} trial",
        "body": (
            "Hi {first},\n\n"
            "Your LendPoint trial for {org} ends soon. How has it gone so far?\n\n"
            "If you'd like more time to try it properly, reply and I'll extend it. "
            "Or if you're ready to continue, I can help you pick the right plan."
        ),
    },
    {
        "key": "check_in",
        "label": "Check-in",
        "subject": "How is {org} going?",
        "body": (
            "Hi {first},\n\n"
            "Just checking in. How are you finding LendPoint so far? "
            "Anything you're stuck on or would like set up?\n\n"
            "Reply here and I'll sort it out."
        ),
    },
]


def render_quick_templates(lead=None, client=None):
    first, org, url = party_names(lead, client)
    values = {"first": first, "org": org, "url": url}
    return [
        {"key": t["key"], "label": t["label"],
         "subject": t["subject"].format(**values), "body": t["body"].format(**values)}
        for t in QUICK_TEMPLATES
    ]


# ── Body → HTML ───────────────────────────────────────────────────────────────

def text_to_html(text: str) -> str:
    """Plain text (as typed in the admin) → a simple personal-looking email."""
    paragraphs = re.split(r"\n\s*\n", (text or "").strip())
    out = []
    for p in paragraphs:
        safe = html.escape(p).replace("\n", "<br>")
        safe = _URL_RE.sub(r'<a href="\1" style="color:#194335">\1</a>', safe)
        out.append(f'<p style="margin:0 0 14px">{safe}</p>')
    return (
        '<div style="font-family:Arial,Helvetica,sans-serif;font-size:15px;line-height:1.55;color:#1f2a24">'
        + "".join(out) + "</div>"
    )


def with_signature(body: str) -> str:
    body = (body or "").rstrip()
    if SIGNATURE.split("\n")[1] in body:
        return body
    return f"{body}\n\n{SIGNATURE}"


# ── Send ──────────────────────────────────────────────────────────────────────

def send_email(*, subject, body, lead=None, client=None, to_email="", sent_by=None,
               template_key="", in_reply_to=None):
    """Send one email in a conversation. Returns the EmailMessage (status sent/failed)."""
    lead, client = resolve_party(lead, client)
    to_email = (to_email or party_email(lead, client) or "").strip()
    if not to_email:
        raise ValueError("No email address for this lead/client.")
    if not (subject or "").strip() or not (body or "").strip():
        raise ValueError("Subject and message are required.")

    from_name, from_email = sender()
    full_body = with_signature(body)
    msg = EmailMessage.objects.create(
        lead=lead, client=client, direction=EmailMessage.Direction.OUT,
        status=EmailMessage.Status.SENDING, from_email=from_email, from_name=from_name,
        to_email=to_email, subject=subject.strip()[:255], body_text=full_body,
        body_html=text_to_html(full_body), sent_by=sent_by, template_key=template_key or "",
        in_reply_to=in_reply_to,
    )

    from publicaudit.services import delivery_log
    log = dict(channel="email", recipient=to_email, subject=msg.subject, provider="brevo",
               sender=f"{from_name} <{from_email}>")

    if not os.getenv("BREVO_API_KEY"):
        # Local dev: nothing is sent; behave as sent so the UI can be tried.
        msg.status = EmailMessage.Status.SENT
        msg.message_id = f"<dev-{msg.pk}@localhost>"
        msg.save(update_fields=["status", "message_id"])
        logger.warning("[Conversation][DEV — not sent] to=%s subject=%s", to_email, msg.subject)
        _note_on_lead(lead, f"Email sent: {msg.subject}", sent_by)
        return msg

    try:
        from sib_api_v3_sdk.models.send_smtp_email import SendSmtpEmail
        from notifications.services.email_service import EmailService

        headers = {"X-LP-Message": str(msg.pk)}
        if in_reply_to is not None and in_reply_to.message_id:
            headers["In-Reply-To"] = in_reply_to.message_id
            headers["References"] = in_reply_to.message_id
        email = SendSmtpEmail(
            to=[{"email": to_email}],
            sender={"email": from_email, "name": from_name},
            reply_to={"email": reply_to_for(msg), "name": from_name},
            subject=msg.subject,
            html_content=msg.body_html,
            text_content=full_body,
            headers=headers,
            tags=["conversation"],
        )
        response = EmailService().client.send_transac_email(email)
        msg.message_id = (getattr(response, "message_id", "") or "")[:255]
        msg.status = EmailMessage.Status.SENT
        msg.save(update_fields=["message_id", "status"])
        delivery_log.record(status="accepted", response=response, **log)
    except Exception as exc:
        from notifications.services.email_service import _brevo_error
        msg.status = EmailMessage.Status.FAILED
        msg.error = _brevo_error(exc)[:2000]
        msg.save(update_fields=["status", "error"])
        delivery_log.record(status="failed", error=msg.error, **log)
        logger.error("[Conversation] Send failed to %s: %s", to_email, msg.error)
        return msg

    _note_on_lead(lead, f"Email sent: {msg.subject}", sent_by)
    return msg


def _note_on_lead(lead, text, author=None):
    if lead is None:
        return
    try:
        from leads.models import LeadEvent
        LeadEvent.objects.create(lead=lead, kind=LeadEvent.Kind.SYSTEM, body=text[:500], author=author)
    except Exception:
        logger.exception("[Conversation] Could not add lead event")


# ── Brevo delivery events ─────────────────────────────────────────────────────

_PROGRESS = {
    EmailMessage.Status.SENDING: 0, EmailMessage.Status.SENT: 1, EmailMessage.Status.DELIVERED: 2,
    EmailMessage.Status.OPENED: 3, EmailMessage.Status.CLICKED: 4,
}
_OPEN_EVENTS = {"opened", "unique_opened", "proxy_open", "unique_proxy_open"}
_BOUNCE_EVENTS = {"hard_bounce", "soft_bounce", "blocked", "invalid_email", "error"}


def _norm_id(value):
    return (value or "").strip().strip("<>").lower()


def _find_by_message_id(message_id):
    norm = _norm_id(message_id)
    if not norm:
        return None
    return (EmailMessage.objects.filter(direction=EmailMessage.Direction.OUT, message_id__iexact=f"<{norm}>").first()
            or EmailMessage.objects.filter(direction=EmailMessage.Direction.OUT, message_id__iexact=norm).first())


def _advance(msg, status):
    if _PROGRESS.get(status, 0) > _PROGRESS.get(msg.status, -1):
        msg.status = status


def apply_brevo_event(payload: dict) -> bool:
    """One Brevo transactional webhook event. True if it matched a conversation email."""
    event = (payload.get("event") or "").lower()
    msg = _find_by_message_id(payload.get("message-id") or payload.get("message_id"))
    if msg is None:
        return False
    now = timezone.now()
    fields = {"status"}
    if event == "delivered":
        msg.delivered_at = msg.delivered_at or now
        fields.add("delivered_at")
        _advance(msg, EmailMessage.Status.DELIVERED)
    elif event in _OPEN_EVENTS:
        if event in {"opened", "proxy_open"} or not msg.open_count:
            msg.open_count += 1
        msg.opened_at = msg.opened_at or now
        msg.last_opened_at = now
        msg.delivered_at = msg.delivered_at or now
        fields |= {"open_count", "opened_at", "last_opened_at", "delivered_at"}
        _advance(msg, EmailMessage.Status.OPENED)
    elif event == "click":
        msg.clicked_at = msg.clicked_at or now
        msg.opened_at = msg.opened_at or now
        fields |= {"clicked_at", "opened_at"}
        _advance(msg, EmailMessage.Status.CLICKED)
    elif event in _BOUNCE_EVENTS:
        if msg.status not in (EmailMessage.Status.OPENED, EmailMessage.Status.CLICKED):
            msg.status = EmailMessage.Status.BOUNCED
            msg.bounced_at = now
            msg.error = (payload.get("reason") or event)[:2000]
            fields |= {"bounced_at", "error"}
    elif event in {"spam", "complaint"}:
        msg.status = EmailMessage.Status.SPAM
    elif event in {"request", "sent", "deferred"}:
        _advance(msg, EmailMessage.Status.SENT)
    else:
        return True
    msg.save(update_fields=list(fields))
    return True


# ── Inbound replies (Brevo Inbound Parsing) ───────────────────────────────────

def _strip_html(raw):
    text = re.sub(r"<(style|script)[^>]*>.*?</\1>", " ", raw or "", flags=re.S | re.I)
    text = re.sub(r"<br\s*/?>|</p>", "\n", text, flags=re.I)
    text = re.sub(r"<[^>]+>", " ", text)
    return html.unescape(re.sub(r"[ \t]+", " ", text)).strip()


def _addresses(item):
    out = []
    for key in ("Recipients", "To", "Cc"):
        for r in item.get(key) or []:
            out.append(r.get("Address") if isinstance(r, dict) else str(r))
    return [a for a in out if a]


def handle_inbound(payload: dict) -> int:
    """Brevo Inbound Parsing webhook body ({"items": [...]}). Returns replies stored."""
    from leads.models import Lead
    from clients.models import Client

    stored = 0
    for item in payload.get("items") or []:
        message_id = (item.get("MessageId") or "")[:255]
        if message_id and EmailMessage.objects.filter(direction=EmailMessage.Direction.IN,
                                                      message_id=message_id).exists():
            continue  # Brevo retried

        sender_info = item.get("From") or {}
        from_email = (sender_info.get("Address") or "").strip().lower()
        from_name = (sender_info.get("Name") or "").strip()

        parent = None
        for address in _addresses(item):
            m = _TOKEN_RE.search(address)
            if m:
                parent = EmailMessage.objects.filter(reply_token=m.group(1),
                                                     direction=EmailMessage.Direction.OUT).first()
                if parent:
                    break
        if parent is None and item.get("InReplyTo"):
            parent = _find_by_message_id(item.get("InReplyTo"))

        lead = parent.lead if parent else None
        client = parent.client if parent else None
        if lead is None and client is None and from_email:
            lead = Lead.objects.filter(email__iexact=from_email).first()
            client = Client.objects.filter(organization_email__iexact=from_email).first()
            lead, client = resolve_party(lead, client)

        body = (item.get("ExtractedMarkdownMessage") or item.get("RawTextBody")
                or _strip_html(item.get("RawHtmlBody")) or "").strip()

        with transaction.atomic():
            reply = EmailMessage.objects.create(
                lead=lead, client=client, direction=EmailMessage.Direction.IN,
                status=EmailMessage.Status.RECEIVED, from_email=from_email, from_name=from_name[:255],
                to_email=(_addresses(item) or [""])[0][:255], subject=(item.get("Subject") or "")[:255],
                body_text=body[:50000], message_id=message_id, in_reply_to=parent,
                attachment_count=len(item.get("Attachments") or []), reply_token="",
            )
        stored += 1
        who = from_name or from_email
        _note_on_lead(lead, f"Email reply from {who}: {reply.subject}")
        _alert_operator(reply, who, client or lead)
    return stored


def _alert_operator(reply, who, party):
    """Text the operator about a reply — at most one SMS per sender per 10 min."""
    key = f"conversation:reply_sms:{reply.from_email}"
    if not cache.add(key, 1, timeout=600):
        return
    org = getattr(party, "organization_name", "") or ""
    preview = re.sub(r"\s+", " ", reply.body_text)[:70]
    text = f"New email reply from {who}{f' ({org})' if org else ''}: {preview}"
    try:
        from django_tenants.utils import get_public_schema_name, schema_context
        from notifications.services.sms_service import SMSService
        with schema_context(get_public_schema_name()):
            SMSService().send_raw(phone_number=ALERT_PHONE, message=text[:300])
    except Exception:
        logger.exception("[Conversation] Reply SMS alert failed")
