from django.conf import settings
from django.utils import timezone

# The Google Play listing and the setup walkthrough on YouTube — linked from
# the welcome email (shared/emails/_client_welcome_body.html).
SETUP_VIDEO_ID = "4xNkNdIq62Y"
APP_LINKS = {
    "play_store_link": "https://play.google.com/store/apps/details?id=com.lendpoint.mobile",
    "setup_video_link": f"https://www.youtube.com/watch?v={SETUP_VIDEO_ID}",
}
# Short link for SMS (home/urls.py redirects it to the Play listing). Member
# login messages send this instead of the tenant's web portal address.
APP_DOWNLOAD_LINK = f"https://www.{settings.BASE_DOMAIN}/app"

SAMPLE_CONTEXT = {
    "first_name": "Jane",
    "contact_name": "Jane Doe",
    "organization_name": "Acme Sacco",
    "client_name": "Acme Sacco",
    "subdomain": "acme",
    "account_number": "ACC001A",
    "trial_end_date": "15 Aug 2026",
    "due_date": "15 Aug 2026",
    "grace_days": 3,
    "dormant_days": 30,
    "maintenance_window": "Saturday 02:00–04:00 EAT",
    "admin_name": "Jane",
    "admin_email": "jane@acmesacco.com",
    "subscription_plan": "Professional",
    "tenant_dashboard_link": f"https://admin.{settings.BASE_DOMAIN}",
    "help_center_link": f"https://{settings.BASE_DOMAIN}",
    "support_email": settings.SUPPORT_EMAIL,
    "platform_name": settings.PLATFORM_NAME,
    "amount": "5,000",
    "invoice_number": "INV-0001",
    "mpesa_receipt": "QAB1XYZ23",
    "payment_date": "15 Aug 2026",
    "temporary_password": "••••••••",
    **APP_LINKS,
}


def build_client_context(client=None):
    """
    Superset context covering every merge field used across the starter
    template library. Real values are used wherever the Client model has
    them; genuinely transactional fields (invoice amount, receipt number —
    only meaningful in the event that originally generated them) fall back
    to a placeholder for manual/preview sends, since no general equivalent
    exists outside that original event.
    """
    if client is None:
        return dict(SAMPLE_CONTEXT)

    sub = getattr(client, "subscription", None)
    now = timezone.now()

    grace_days = 3
    if client.grace_period_ends_at:
        grace_days = max((client.grace_period_ends_at.date() - now.date()).days, 0)

    dormant_days = "30+"
    if client.last_activity_at:
        dormant_days = (now - client.last_activity_at).days

    return {
        "first_name": client.first_name or "there",
        "contact_name": (f"{client.first_name} {client.last_name}".strip() or client.organization_name),
        "organization_name": client.organization_name,
        "client_name": client.organization_name,
        "subdomain": client.subdomain,
        "account_number": client.account_number or "—",
        "trial_end_date": client.trial_ends_at.date() if client.trial_ends_at else "—",
        "due_date": sub.next_billing_date if sub else "—",
        "grace_days": grace_days,
        "dormant_days": dormant_days,
        "maintenance_window": "",
        "admin_name": client.first_name or "Admin",
        "admin_email": client.organization_email or "",
        "subscription_plan": getattr(getattr(sub, "plan", None), "name", "—"),
        "tenant_dashboard_link": f"https://{client.subdomain}.{settings.BASE_DOMAIN}",
        "help_center_link": f"https://{settings.BASE_DOMAIN}",
        "support_email": settings.SUPPORT_EMAIL,
        "platform_name": settings.PLATFORM_NAME,
        "amount": "—",
        "invoice_number": "—",
        "mpesa_receipt": "—",
        "payment_date": now.strftime("%d %b %Y"),
        "temporary_password": "",
        **APP_LINKS,
    }
