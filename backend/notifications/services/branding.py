import logging

from django.db import connection
from django_tenants.utils import get_public_schema_name

logger = logging.getLogger(__name__)


def _hex(color, fallback="#194335"):
    """ColorField stores '#RRGGBBAA'; mail clients want '#RRGGBB'."""
    color = (color or "").strip()
    return color[:7] if len(color) >= 7 and color.startswith("#") else fallback


def tenant_brand():
    """
    The current tenant's identity for emails it sends to its own clients and
    staff: name, logo, contact details and brand colour from OrganizationProfile.
    None in the public schema, so LendPoint's own branding is used there.
    """
    if connection.schema_name == get_public_schema_name():
        return None
    try:
        from settings.models.organization_profile import OrganizationProfile
        profile = OrganizationProfile.objects.filter(id=1).first()
        if not profile:
            return None
        logo_url = ""
        if profile.logo:
            try:
                logo_url = profile.logo.url
            except Exception:
                logo_url = ""
        return {
            "name": profile.trading_name or profile.organization_name,
            "logo_url": logo_url,
            "email": profile.support_email or profile.primary_email,
            "phone": profile.support_phone or profile.primary_phone,
            "website": profile.website or "",
            "color": _hex(profile.brand_primary_color),
        }
    except Exception:
        logger.exception("Failed to load OrganizationProfile for email branding — using the platform's")
        return None
