import re

# Names that collide with infrastructure hostnames, plus anything whose
# derived schema_name (subdomain with "-" -> "_") would be a Postgres-owned
# schema. "public" is the dangerous one: a Client with schema_name "public"
# means deleting it runs DROP SCHEMA "public" CASCADE — the whole platform
# (this happened to ChamaPoint on 2026-08-31). Never remove these.
RESERVED_SUBDOMAINS = {
    "www", "api", "admin", "mail", "ftp", "static", "media", "app", "dashboard",
    "public", "information-schema",
}


SUBDOMAIN_RE = re.compile(r'^[a-z0-9]([a-z0-9\-]{0,61}[a-z0-9])?$')


def is_reserved_subdomain(subdomain: str) -> bool:
    s = (subdomain or "").lower()
    return s in RESERVED_SUBDOMAINS or s.startswith("pg-")


def generate_subdomain(org_name: str) -> str:
    """
    Auto-generate a short subdomain from an organization name for self-serve
    and admin-assisted signup.

    Uses only the FIRST WORD of the name (e.g. "Umoja Chama Welfare Group
    Limited" -> "umoja"), not the whole thing — organizations frequently
    don't think to shorten it themselves at signup time, and the old
    whole-name behavior produced subdomains like
    "umoja-chama-welfare-group-limited". Uniqueness is still guaranteed by
    the caller-supplied `exists_fn` appending a numeric suffix.

    Callers must pass `exists_fn(candidate) -> bool` (typically
    `lambda s: Client.objects.filter(subdomain=s).exists()`) since this
    module must not import clients.models.Client directly — it's imported
    from Client-adjacent serializers/views before that model is always
    safe to touch at import time.
    """
    first_word = (org_name or "").strip().split()[0] if (org_name or "").strip() else ""
    base = re.sub(r"[^a-z0-9]", "-", first_word.lower())
    base = re.sub(r"-+", "-", base).strip("-")[:40] or "org"
    return base


def make_unique_subdomain(org_name: str, exists_fn) -> str:
    """generate_subdomain() plus a numeric suffix loop for uniqueness."""
    base = generate_subdomain(org_name)
    subdomain = base
    counter = 1
    while exists_fn(subdomain) or is_reserved_subdomain(subdomain):
        subdomain = f"{base}-{counter}"
        counter += 1
    return subdomain


INVALID_CLIENT_PHONE = (
    "Enter a full phone number with your country code, e.g. +256 712 345 678 — "
    "check that no digit is missing."
)


def normalize_client_phone(value: str, dial_code: str = None) -> str:
    """
    Normalize an organisation's contact phone to E.164 (+254712345678), or
    raise ValueError(INVALID_CLIENT_PHONE).

    Client.phone_number only checked for 9–15 digits, so a number missing a
    digit (071403308) went through onboarding, became the admin's login phone
    and the welcome SMS went nowhere. Bare local numbers are read with
    `dial_code` (the signup form's country), else as Kenyan; numbers with a
    supported African dial code are kept as that market.
    """
    from members.utils.normalize_phone import normalize_phone
    normalized = normalize_phone(value or "", dial_code=dial_code)
    if normalized.startswith("Invalid"):
        raise ValueError(INVALID_CLIENT_PHONE)
    return normalized


def client_phone_variants(e164: str) -> list:
    """
    The ways the same number may already be stored on a Client (older rows
    kept whatever was typed: +254712345678, 254712345678 or 0712345678), so
    duplicate checks catch it whichever form it was saved in.
    """
    from members.utils.normalize_phone import _known_dial_codes
    digits = e164.lstrip("+")
    variants = {e164, digits}
    for code in _known_dial_codes():
        if digits.startswith(code):
            variants.add("0" + digits[len(code):])
            break
    return sorted(variants)
