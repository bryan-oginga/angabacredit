from django.conf import settings
from django.db import connection

PLATFORM_SIGNATURE = f"by {settings.PLATFORM_NAME} Team"
PUBLIC_SCHEMA = "public"

# Not used for the signature below anymore (see get_brand_signature) — kept
# here because loans.services.repayment_reminder_service and
# members.api.views.resend_loan_reminder import it to route Sycamore's
# M-Pesa till (Buy Goods) vs. every other tenant's paybill. Unrelated to
# notification wording; don't remove without updating those two imports.
SYCAMORE_SCHEMA = "sycamore"


def get_brand_signature() -> str:
    """
    Tenant-specific sign-off appended to transactional SMS and email
    (repayment, loan closure, disbursement, member activation, ...).

    - public schema — system-level messages the platform itself sends, not
      on behalf of any tenant (billing, onboarding, super-admin) — gets the
      LendPoint Team signature.
    - Every tenant signs off as itself: "by {organization_name} Team",
      pulled from that tenant's own OrganizationProfile, so e.g. schema
      "creditsacco" signs off as "by Credit Sacco Team" — LendPoint is the
      platform, not the lender the client borrowed from. Tenants change
      this themselves via their organization's trading name; nothing here
      should hardcode a per-tenant override again (previously did, for
      schema "sycamore" — removed since it silently bypassed both the
      tenant's own branding and the self-service notification settings).

    Must be called with the tenant schema already active (inside
    schema_context or an already-tenant-scoped request/task).
    """
    schema = connection.schema_name

    if schema == PUBLIC_SCHEMA:
        return PLATFORM_SIGNATURE

    from settings.models.organization_profile import OrganizationProfile

    profile = OrganizationProfile.objects.filter(id=1).first()
    organization_name = (profile.trading_name or profile.organization_name) if profile else None
    return f"by {organization_name} Team" if organization_name else PLATFORM_SIGNATURE


def get_contact_phone() -> str:
    """Support phone number shown in transactional SMS 'contact us' lines."""
    from settings.models.organization_profile import OrganizationProfile

    profile = OrganizationProfile.objects.filter(id=1).first()
    if not profile:
        return ""
    return profile.support_phone or profile.primary_phone or ""
