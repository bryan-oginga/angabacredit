"""
Who brought a new client in.

Referral codes, used in sign-up links (https://<org>.<domain>/register?ref=<code>):
  * a client's code is their membership number
  * a staff member's code is their staff ID

A self-registering client can also type who referred them; a phone number,
membership number or staff ID in that text is matched the same way.
"""
from urllib.parse import quote

from django.conf import settings
from django.db import connection

from members.utils.normalize_phone import normalize_phone


def registration_url(ref=None):
    """https://<org host>/register[?ref=<code>]. Built server-side because the app has no subdomain."""
    from clients.models import Domain

    schema = connection.schema_name
    domains = Domain.objects.filter(tenant__schema_name=schema)
    # Angaba: clients sign up on clients.<BASE_DOMAIN>, not the staff (admin.) primary domain.
    client_host = f"clients.{settings.BASE_DOMAIN}"
    host = (
        client_host if domains.filter(domain=client_host).exists()
        else domains.order_by("-is_primary").values_list("domain", flat=True).first()
    ) or f"{schema.replace('_', '-')}.{settings.BASE_DOMAIN}"
    url = f"https://{host}/register"
    return f"{url}?ref={quote(ref)}" if ref else url


def resolve_referrer(text):
    """
    (member, staff) for a referral code or "who referred you?" text. Either or
    both may be None. Only active clients and active staff count.
    """
    from members.models import Member
    from tenant_accounts.models import TenantUser

    text = (text or "").strip()
    if not text or len(text) > 64:
        return None, None

    member = Member.objects.filter(membership_number__iexact=text, is_activated=True).first()
    staff = (
        TenantUser.objects.filter(staff_id__iexact=text, is_active=True)
        .exclude(role__in=("member", "investor")).first()
    )
    if member or staff:
        return member, staff

    phone = normalize_phone(text)
    if phone and not phone.startswith("Invalid"):
        member = Member.objects.filter(tenant_user__phone_number=phone, is_activated=True).first()
        if member is None:
            staff = (
                TenantUser.objects.filter(phone_number=phone, is_active=True)
                .exclude(role__in=("member", "investor")).first()
            )
    return member, staff
