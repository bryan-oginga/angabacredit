"""
Records every email/SMS send attempt in publicaudit.DeliveryLog (public
schema), for the admin Support desk. Called from SMSService.send_raw and
EmailService.send_raw. Best-effort: never raises into the send path.
"""
import logging
import re

from django.db import connection

logger = logging.getLogger("notifications.delivery_log")

# Anything that looks like a secret: "Password: abc123", "code 482913", "PIN: 1234".
_SECRET_RE = re.compile(r"(?i)\b(password|passcode|pin|code|otp|token)\b(\s*(?:is|:|=)?\s*)(\S+)")
_DIGITS_RE = re.compile(r"\d")
_LINK_TOKEN_RE = re.compile(r"([?&](?:token|uid)=)[^&\s]+")


def redact(text: str, limit: int = 120) -> str:
    """Opening of a message with codes, passwords, digits and link tokens masked."""
    text = re.sub(r"\s+", " ", text or "").strip()
    text = _LINK_TOKEN_RE.sub(r"\1•••", text)
    text = _SECRET_RE.sub(lambda m: f"{m.group(1)}{m.group(2)}•••", text)
    text = _DIGITS_RE.sub("•", text)
    return text[:limit] + ("…" if len(text) > limit else "")


def _provider_ref(response) -> str:
    if response is None:
        return ""
    if isinstance(response, dict):
        for key in ("transaction_id", "message_id", "messageId", "msg_id", "id"):
            if response.get(key):
                return str(response[key])[:120]
        items = response.get("responses") or response.get("data")
        if isinstance(items, list) and items and isinstance(items[0], dict):
            return _provider_ref(items[0])
        return ""
    for attr in ("message_id", "messageId"):
        value = getattr(response, attr, None)
        if value:
            return str(value)[:120]
    return ""


def record(*, channel, status, recipient, subject="", body="", provider="", sender="", response=None, error=""):
    try:
        from django_tenants.utils import get_public_schema_name, schema_context
        from publicaudit.models import DeliveryLog

        schema = connection.schema_name or ""
        with schema_context(get_public_schema_name()):
            DeliveryLog.objects.create(
                channel=channel,
                status=status,
                schema_name="" if schema == get_public_schema_name() else schema,
                recipient=(recipient or "")[:255],
                subject=(subject or "")[:255],
                preview=redact(body) if channel == "sms" else "",
                provider=(provider or "")[:40],
                sender=(sender or "")[:255],
                provider_ref=_provider_ref(response),
                error=str(error or "")[:2000],
            )
    except Exception:
        logger.exception("[DeliveryLog] could not record %s to %s", channel, recipient)
