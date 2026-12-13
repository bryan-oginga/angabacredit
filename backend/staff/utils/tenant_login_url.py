from django.conf import settings
from django.db import connection


def build_tenant_login_url() -> str:
    """
    Builds the correct tenant-subdomain login URL for the currently active
    schema, e.g. https://finpoint.lendpoint.africa/login — not the platform
    apex domain. Staff credential emails previously hardcoded a single
    global URL (FRONTEND_LOGIN_URL, defaulting to a dead app.lendpoint.co.ke
    domain) that ignored which tenant the staff member actually belongs to.
    """
    scheme = getattr(settings, "TENANT_URL_SCHEME", "https")
    base_domain = getattr(settings, "BASE_DOMAIN", "angabalokolumcredit.com")

    subdomain = None
    try:
        from clients.models import Client
        client = Client.objects.filter(schema_name=connection.schema_name).first()
        if client:
            subdomain = client.subdomain
    except Exception:
        subdomain = None

    host = f"{subdomain}.{base_domain}" if subdomain else base_domain
    return f"{scheme}://{host}/login"
