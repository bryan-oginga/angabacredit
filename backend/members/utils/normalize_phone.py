# members/utils/phone.py
import re

from django.db import connection
from django_tenants.utils import get_public_schema_name

_DEFAULT_DIAL_CODE = "256"  # Uganda — used when no tenant context is available


def _known_dial_codes() -> list:
    from settings.models.localization_settings import COUNTRIES
    # Longest first so e.g. "256" isn't shadowed by a shorter code's prefix.
    return sorted(
        {v["phone_code"].lstrip("+") for v in COUNTRIES.values()},
        key=len,
        reverse=True,
    )


def _national_lengths(dial_code: str) -> tuple:
    """Allowed digits after the dial code: (9,) for most countries, (10,) Nigeria, (8,) Botswana…"""
    from settings.models.localization_settings import phone_lengths
    return phone_lengths(dial_code)


def _tenant_dial_code() -> str:
    """
    Current tenant's configured E.164 dial code (digits only, no '+').
    Falls back to Kenya when running in the public schema (LocalizationSettings
    is a tenant-app model) or when the tenant hasn't configured one.
    """
    if connection.schema_name != get_public_schema_name():
        try:
            from settings.models.localization_settings import LocalizationSettings
            loc = LocalizationSettings.objects.first()
            if loc and loc.phone_country_code:
                return loc.phone_country_code.lstrip("+")
        except Exception:
            pass
    return _DEFAULT_DIAL_CODE


def normalize_phone(phone: str, dial_code: str = None) -> str:
    """
    Normalizes a phone number to E.164 format: +<dial_code><national digits>
    (9 for most countries; 10 for Nigeria, 8 for Botswana — see COUNTRIES).
    This is the SINGLE source of truth for phone normalization.
    Used by: serializers, USSD handlers, registration utils, tasks.

    Already-qualified numbers (e.g. 254712345678, +256701833183) are
    recognized against any supported African market's dial code regardless
    of tenant context — USSD gateways deliver `phoneNumber` already
    qualified, before the tenant schema is known.

    Bare local-format numbers (0712345678, 712345678) carry no country code,
    so they're expanded using the current tenant's configured
    LocalizationSettings.phone_country_code (defaults to Uganda +256 when
    there's no tenant context, e.g. the USSD global entry point), or with
    `dial_code` when the caller knows the country (e.g. the signup form's
    country picker, which runs in the public schema).
    """
    if not phone:
        return "Invalid phone number: empty"

    # Strip everything except digits and leading +
    cleaned = re.sub(r"[^\d+]", "", phone.strip()).lstrip("+")

    for code in _known_dial_codes():
        if cleaned.startswith(code) and len(cleaned) - len(code) in _national_lengths(code):
            return "+" + cleaned

    dial_code = (dial_code or "").lstrip("+") or _tenant_dial_code()
    lengths = _national_lengths(dial_code)

    if cleaned.startswith("0") and len(cleaned) - 1 in lengths:
        return "+" + dial_code + cleaned[1:]

    if len(cleaned) in lengths and not cleaned.startswith("0"):
        return "+" + dial_code + cleaned

    return f"Invalid phone number: {phone}"


def is_valid_phone(phone: str) -> bool:
    return not normalize_phone(phone).startswith("Invalid")
