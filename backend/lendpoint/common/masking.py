"""Shared helpers for redacting PII before it hits application logs.

Log statements across notifications/loans/integrations/staff previously
wrote raw phone numbers, emails, and amounts at INFO level. These leave
the number/address intact enough to be recognizable (and correlated back
to a person) while making log output useless for tracing a specific
transaction — use consistently wherever recipient PII is logged.
"""


def mask_phone(phone) -> str:
    """+254712345678 -> +254*******678 — last 3 digits kept for correlation."""
    if not phone:
        return str(phone)
    digits = str(phone)
    if len(digits) <= 3:
        return "*" * len(digits)
    return ("*" * (len(digits) - 3)) + digits[-3:]


def mask_email(email) -> str:
    """jane.doe@example.com -> j******e@example.com"""
    if not email or "@" not in str(email):
        return str(email)
    local, domain = str(email).split("@", 1)
    if len(local) <= 2:
        masked_local = "*" * len(local)
    else:
        masked_local = local[0] + "*" * (len(local) - 2) + local[-1]
    return f"{masked_local}@{domain}"
