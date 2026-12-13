"""
TenantSubdomainService — safely move a tenant to a new subdomain.

Changing Client.subdomain alone does NOT move a tenant to a new URL.
APITenantMiddleware resolves every request by deriving schema_name straight
from the hostname and looking up Client.schema_name — it never reads
Client.subdomain or the Domain table. schema_name is also the literal name
of the tenant's PostgreSQL schema, generated once at signup. So editing
`subdomain` alone just changes a display column, while requests to the new
hostname 404 the schema_name lookup and bounce to the landing page.

Actually moving a tenant requires four things to change together:
  1. The real Postgres schema — ALTER SCHEMA ... RENAME TO ...
  2. Client.schema_name (routing depends on this matching the live schema)
  3. GlobalUser.tenant_schema for every user of this tenant (login lookup —
     accounts.managers.global_user.get_for_login — is scoped by this field)
  4. PublicMemberIndex.tenant_schema for every phone-index row of this
     tenant (USSD routing keys off this field)
  5. The Domain row's `domain` (cosmetic — client detail page display)
  6. Client.subdomain itself

All done in one DB transaction so a failure partway through rolls back
cleanly instead of leaving the tenant split across two names.

Shared by:
  - manage.py rename_tenant_subdomain (CLI, dry-run by default)
  - clients.api.views.subdomain_views.ClientSubdomainView (admin UI)

NOTE: any GlobalUser with an already-issued JWT for this tenant has the OLD
schema name baked into the token's `schema` claim (see
accounts.authentication.tenant_jwt.TenantJWTAuthentication). Those tokens
stop validating the moment the rename commits — every currently logged-in
user of this tenant is logged out and must sign in again. There is no way
to avoid this short of waiting out token expiry.
"""

import logging
import re

from django.conf import settings
from django.db import connection, transaction

logger = logging.getLogger(__name__)

SUBDOMAIN_RE = re.compile(r'^[a-z0-9]([a-z0-9\-]{0,61}[a-z0-9])?$')

# Mirrors clients.api.serializers.onboard_client.OnboardClientSerializer.validate_subdomain


class TenantSubdomainService:

    @staticmethod
    def plan_rename(client, new_subdomain: str) -> dict:
        """
        Validate a proposed subdomain change and return a plan dict describing
        what would happen — raises ValueError (with a user-facing message) on
        any validation failure. Does not touch the database.
        """
        from clients.models import Client

        new_subdomain = (new_subdomain or "").strip().lower()
        old_subdomain = client.subdomain
        old_schema = client.schema_name

        if not old_schema:
            raise ValueError(f"Client '{old_subdomain}' has no schema_name set — nothing to rename.")

        if not SUBDOMAIN_RE.match(new_subdomain):
            raise ValueError(
                "New subdomain may only contain lowercase letters, digits, and hyphens, "
                "and must start/end with a letter or digit."
            )
        from clients.utils import is_reserved_subdomain
        if is_reserved_subdomain(new_subdomain):
            raise ValueError(f"'{new_subdomain}' is a reserved subdomain and cannot be used.")
        if new_subdomain == old_subdomain:
            raise ValueError(f"'{new_subdomain}' is already this tenant's subdomain.")
        if Client.objects.filter(subdomain=new_subdomain).exclude(pk=client.pk).exists():
            raise ValueError(f"Another client already uses subdomain '{new_subdomain}'.")

        new_schema = new_subdomain.replace("-", "_")
        if new_schema[0].isdigit():
            new_schema = f"t_{new_schema}"
        if Client.objects.filter(schema_name=new_schema).exclude(pk=client.pk).exists():
            raise ValueError(
                f"Computed schema_name '{new_schema}' already belongs to another client. "
                "Pick a different subdomain."
            )

        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT schema_name FROM information_schema.schemata WHERE schema_name = %s",
                [old_schema],
            )
            if not cursor.fetchone():
                raise ValueError(f"Postgres schema '{old_schema}' does not exist — refusing to proceed.")
            cursor.execute(
                "SELECT schema_name FROM information_schema.schemata WHERE schema_name = %s",
                [new_schema],
            )
            if cursor.fetchone():
                raise ValueError(f"Postgres schema '{new_schema}' already exists — refusing to proceed.")

        from accounts.models import GlobalUser
        from indexing.models import PublicMemberIndex

        return {
            "old_subdomain": old_subdomain,
            "new_subdomain": new_subdomain,
            "old_schema": old_schema,
            "new_schema": new_schema,
            "user_count": GlobalUser.objects.filter(tenant_schema=old_schema).count(),
            "index_count": PublicMemberIndex.objects.filter(tenant_schema=old_schema).count(),
            "new_domain": f"{new_subdomain}.{settings.BASE_DOMAIN}",
        }

    @classmethod
    @transaction.atomic
    def rename(cls, client, new_subdomain: str, performed_by: str | None = None) -> dict:
        """
        Validate and execute the rename in one transaction. Returns the same
        plan dict as plan_rename(). Raises ValueError on validation failure —
        nothing is written in that case.
        """
        from clients.models import Domain
        from accounts.models import GlobalUser
        from indexing.models import PublicMemberIndex

        plan = cls.plan_rename(client, new_subdomain)

        with connection.cursor() as cursor:
            cursor.execute(f'ALTER SCHEMA "{plan["old_schema"]}" RENAME TO "{plan["new_schema"]}"')

        client.schema_name = plan["new_schema"]
        client.subdomain = plan["new_subdomain"]
        client.save(update_fields=["schema_name", "subdomain"])

        GlobalUser.objects.filter(tenant_schema=plan["old_schema"]).update(tenant_schema=plan["new_schema"])
        PublicMemberIndex.objects.filter(tenant_schema=plan["old_schema"]).update(tenant_schema=plan["new_schema"])

        domain, created = Domain.objects.get_or_create(
            tenant=client,
            defaults={"domain": plan["new_domain"], "is_primary": True},
        )
        if not created:
            Domain.objects.filter(tenant=client).update(domain=plan["new_domain"])

        logger.info(
            "[TenantSubdomainService] %s: schema %s -> %s, subdomain %s -> %s "
            "(%d users, %d indices repointed) by %s",
            client.account_number, plan["old_schema"], plan["new_schema"],
            plan["old_subdomain"], plan["new_subdomain"],
            plan["user_count"], plan["index_count"], performed_by or "unknown",
        )
        return plan
