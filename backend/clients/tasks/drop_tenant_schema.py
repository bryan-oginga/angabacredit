import logging

from celery import shared_task
from django.db import connection
from django.utils import timezone

logger = logging.getLogger(__name__)


@shared_task(bind=True, name="clients.drop_tenant_schema", max_retries=2)
def drop_tenant_schema(self, client_id):
    """
    Permanently drops a tenant's PostgreSQL schema and marks the Client record.

    Only runs when:
      - Client status is ARCHIVED
      - schema_deletion_scheduled_at has passed
      - schema_deleted_at is still null (idempotency guard)

    Called from ArchiveClientView after confirmation, or by a cleanup beat task.
    This is IRREVERSIBLE — all tenant data is gone after this runs.
    """
    from clients.models.client import Client

    try:
        client = Client.objects.select_for_update().get(pk=client_id)
    except Client.DoesNotExist:
        logger.error(f"[DropSchema] Client {client_id} not found.")
        return

    if client.schema_deleted_at:
        logger.info(f"[DropSchema] Schema already deleted for {client.account_number}, skipping.")
        return

    if client.status != Client.Status.ARCHIVED:
        logger.warning(
            f"[DropSchema] Client {client.account_number} is not ARCHIVED (status={client.status}). "
            f"Refusing to drop schema."
        )
        return

    now = timezone.now()
    if client.schema_deletion_scheduled_at and client.schema_deletion_scheduled_at > now:
        logger.warning(
            f"[DropSchema] Deletion date not reached for {client.account_number} "
            f"(scheduled={client.schema_deletion_scheduled_at}). Skipping."
        )
        return

    schema = client.schema_name
    logger.info(f"[DropSchema] Dropping schema '{schema}' for client {client.account_number}.")

    try:
        from accounts.services.global_user_cleanup import delete_global_users_for_schema
        from clients.services.schema_guard import assert_droppable, ProtectedSchemaError

        try:
            assert_droppable(schema)
        except ProtectedSchemaError as exc:
            logger.error(f"[DropSchema] {exc} (client {client.account_number}) — not retrying.")
            return

        with connection.cursor() as cursor:
            # CASCADE drops all tables, sequences, views inside the schema.
            cursor.execute(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE')
        # After the drop — the schema's tenant_users rows FK to these users.
        delete_global_users_for_schema(schema)

        client.schema_deleted_at = now
        client.schema_name = f"__deleted_{schema}"
        client.save(update_fields=["schema_deleted_at", "schema_name"])

        logger.info(f"[DropSchema] Schema '{schema}' dropped successfully.")

        try:
            from notifications.services.push_service import notify_admin
            notify_admin(
                event_type="TENANT_FAILED",
                title="Tenant Schema Deleted",
                message=f"Schema '{schema}' for {client.organization_name} has been permanently deleted.",
                data={"client_id": client.id, "schema": schema},
            )
        except Exception as exc:
            logger.warning(f"[DropSchema] Notification failed: {exc}")

    except Exception as exc:
        logger.exception(f"[DropSchema] Failed to drop schema '{schema}': {exc}")
        raise self.retry(exc=exc, countdown=300)
