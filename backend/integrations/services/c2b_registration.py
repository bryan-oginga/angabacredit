"""
Register a paybill's C2B confirmation/validation URLs with Safaricom.

Every paybill of a tenant registers the same per-tenant URLs
(/integrations/c2b/confirmation/<schema>/); the confirmation view tells
payments apart by BusinessShortCode. Safaricom accepts a shortcode's
registration once in production — "already registered" (500.003.1001)
counts as success, and changing a registered URL needs Safaricom support.
"""
from django.utils import timezone

from integrations.models.register_urls import TenantMpesaURLRegistration
from integrations.services.mpesa_service import MpesaClient

SUCCESS_CODES = {"0", "00000000"}
ALREADY_REGISTERED = "500.003.1001"


def _friendly_error(message, config):
    """Turn MpesaClient's raw HTTP errors into something staff can act on."""
    env = "Sandbox" if "sandbox." in (config.base_url or "") else "Live"
    if "oauth" in message and any(code in message for code in ("400", "401", "403")):
        return (
            f"Safaricom rejected this paybill's Consumer Key/Secret ({env}). Check they come "
            f"from the Daraja app for paybill {config.shortcode} and that the environment is right."
        )
    if "registerurl" in message and "401" in message:
        return f"Safaricom refused the token for paybill {config.shortcode} — the Daraja app may not be linked to this shortcode."
    return message


def register_paybill_urls(config, response_type="Completed", max_retries=3):
    """Register `config`'s URLs and record the outcome. Returns the
    TenantMpesaURLRegistration row (one per shortcode)."""
    try:
        response = MpesaClient(config=config).register_c2b_urls(max_retries=max_retries) or {}
    except Exception as exc:
        response = {"errorMessage": _friendly_error(str(exc), config)[:500]}
        # MpesaClient raises on "already registered" coming back as HTTP 500.
        if ALREADY_REGISTERED in str(exc):
            response["errorCode"] = ALREADY_REGISTERED

    code = response.get("ResponseCode", "") or ""
    error_code = response.get("errorCode", "") or ""
    ok = code in SUCCESS_CODES or error_code == ALREADY_REGISTERED

    registration, _ = TenantMpesaURLRegistration.objects.update_or_create(
        short_code=config.shortcode,
        defaults={
            "response_type": response_type,
            "confirmation_url": config.c2b_confirmation_url,
            "validation_url": config.c2b_validation_url,
            "originator_conversation_id": response.get("OriginatorCoversationID", "") or "",
            "response_code": (code or error_code)[:10],
            "response_description": response.get("ResponseDescription") or response.get("errorMessage", ""),
            "is_registered": ok,
            "registered_at": timezone.now() if ok else None,
        },
    )
    return registration
