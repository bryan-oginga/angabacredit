import logging

from django.contrib import admin
from django.db import connection, transaction
from django.db.utils import ProgrammingError

from clients.models.client import Client
from clients.models.client_profile import ClientProfile
from clients.services.tenant_service import ManageTenant

logger = logging.getLogger(__name__)


def _delete_client_safely(client):
    """
    Delete a Client whose PostgreSQL schema may or may not exist.

    Attempts full ManageTenant.delete_tenant() first (drops schema + FK
    records inside it). If the schema is missing a ProgrammingError is
    raised; we catch it, skip in-schema cleanup, drop the schema
    idempotently, and delete the public-schema row directly so no orphan
    is ever left behind.
    """
    try:
        ManageTenant.delete_tenant(client)
    except ProgrammingError as exc:
        # Schema doesn't exist in PostgreSQL — skip in-schema cleanup.
        logger.warning(
            f"[AdminDelete] Schema '{client.schema_name}' not found in PG "
            f"({exc!r}) — proceeding with direct record deletion."
        )
        schema_name = client.schema_name
        try:
            from clients.services.schema_guard import assert_droppable
            assert_droppable(schema_name)
            with connection.cursor() as cursor:
                cursor.execute(f'DROP SCHEMA IF EXISTS "{schema_name}" CASCADE;')
        except Exception as drop_exc:
            logger.warning(f"[AdminDelete] DROP SCHEMA failed (ignored): {drop_exc}")
        # Use raw_delete_client, not client.delete() — the ORM collector
        # would re-trigger the same ProgrammingError trying to query
        # tenant-only tables (e.g. integrations_tenantmpesaconfig) that
        # no longer exist now that the schema is gone.
        with transaction.atomic():
            ManageTenant.raw_delete_client(client)
    except Exception as exc:
        logger.error(
            f"[AdminDelete] Unexpected error deleting '{client.schema_name}': {exc}",
            exc_info=True,
        )
        raise


@admin.register(Client)
class ClientAdmin(admin.ModelAdmin):
    list_display = (
        "organization_name", "organization_code", "account_number",
        "subdomain", "organization_email", "first_name", "last_name", "is_active",
    )
    search_fields = ("organization_name", "organization_code", "subdomain", "organization_email")

    def get_fields(self, request, obj=None):
        if obj is None:  # ADD form
            return (
                "subdomain", "organization_name", "organization_email",
                "first_name", "last_name", "phone_number",
                "billing_address",
            )
        else:  # EDIT form
            return (
                "organization_name",
                "subdomain", "organization_email",
                "first_name", "last_name", "phone_number",
                "billing_address", "is_active",
            )

    def get_readonly_fields(self, request, obj=None):
        if obj is None:  # ADD form — subdomain is still free to set
            return ()
        # Editing this here only changes the display column — it does NOT
        # move the tenant (schema_name, the actual Postgres schema, and
        # every GlobalUser/PublicMemberIndex row keyed to it stay on the old
        # name), so requests to the new hostname 404 and bounce to the
        # landing page. Use `manage.py rename_tenant_subdomain` instead,
        # which updates all of those together in one transaction.
        return ("subdomain",)

    def delete_model(self, request, obj):
        _delete_client_safely(obj)

    def get_deleted_objects(self, objs, request):
        # Django's default implementation follows every reverse-FK to collect
        # related objects for the confirmation page. TenantMpesaConfig and
        # other tenant-schema tables don't exist in the public schema, causing
        # ProgrammingError. Return a safe stub — actual deletion is handled by
        # delete_model / delete_queryset which use _delete_client_safely.
        from django.db.utils import ProgrammingError
        try:
            return super().get_deleted_objects(objs, request)
        except ProgrammingError:
            return list(objs), {}, set(), []

    def delete_queryset(self, request, queryset):
        # Called by the "Delete selected" bulk action — iterate so each
        # client gets the safe path even if its schema is missing.
        for client in queryset:
            _delete_client_safely(client)


@admin.register(ClientProfile)
class ClientProfileAdmin(admin.ModelAdmin):
    list_display = (
        "client", "location", "website",
        "brand_color", "secondary_color",
    )
    search_fields = ("client__organization_name", "location", "website")
