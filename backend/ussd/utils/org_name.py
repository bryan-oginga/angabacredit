"""
The name members see for their lender: the trading name set in
Settings → Organization, else the workspace's organization name.
"""

from django_tenants.utils import schema_context


def member_facing_name(client=None, schema_name=None):
    schema_name = schema_name or client.schema_name
    try:
        with schema_context(schema_name):
            from settings.models.organization_profile import OrganizationProfile
            trading = OrganizationProfile.objects.values_list("trading_name", flat=True).first()
            if trading and trading.strip():
                return trading.strip()
    except Exception:
        pass
    if client is None:
        from clients.models import Client
        client = Client.objects.filter(schema_name=schema_name).first()
    return (client and client.organization_name) or schema_name
