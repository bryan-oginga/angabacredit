from django.conf import settings
from clients.models import Domain

class DomainService:
    def create_tenant_domain(self, client):
        """
        Creates or fetches the primary domain for a given tenant.
        """
        base_domain = settings.BASE_DOMAIN
        full_domain = f"{client.subdomain}.{base_domain}"

        domain, created = Domain.objects.get_or_create(
            domain=full_domain,
            tenant=client,       # ✅ correct FK for django-tenants
            defaults={"is_primary": True}
        )

        if created:
            print(f"✅ Created domain: {full_domain} → linked to tenant: {client.organization_name}")
        else:
            print(f"ℹ️ Domain already exists: {full_domain}")

        return domain
