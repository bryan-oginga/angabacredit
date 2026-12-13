import logging
from datetime import timedelta

from celery import shared_task
from django.db import connection
from django.db.utils import ProgrammingError
from django.utils import timezone

logger = logging.getLogger(__name__)


@shared_task(bind=True, name="clients.cleanup_orphaned_pending_tenants", max_retries=0)
def cleanup_orphaned_pending_tenants(self):
    """
    Every 6 hours — delete PENDING_VERIFICATION clients older than 2 hours
    that have no corresponding PostgreSQL schema. These are signups where
    provisioning never started (email dispatch failed, Celery task was lost, etc.).
    Safety net so orphan rows never block migrate_schemas on the next deploy.
    """
    from clients.models.client import Client

    cutoff = timezone.now() - timedelta(hours=2)
    candidates = list(
        Client.objects.filter(
            status=Client.Status.PENDING_VERIFICATION,
            created_at__lt=cutoff,
        ).values("id", "schema_name", "organization_email")
    )

    if not candidates:
        logger.info("[OrphanCleanup] No orphaned pending tenants found.")
        return {"deleted": 0}

    # Fetch every schema that currently exists in PostgreSQL once.
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT schema_name FROM information_schema.schemata"
        )
        existing_schemas = {row[0] for row in cursor.fetchall()}

    orphan_ids = [
        row["id"]
        for row in candidates
        if row["schema_name"] not in existing_schemas
    ]

    if not orphan_ids:
        logger.info("[OrphanCleanup] All pending tenants have schemas — nothing to delete.")
        return {"deleted": 0}

    deleted = 0
    for row in candidates:
        if row["id"] not in orphan_ids:
            continue
        schema_name = row["schema_name"]
        email = row["organization_email"]
        try:
            # Drops the schema (idempotent; harmless if it never existed),
            # then removes users + public dependents + the Client row with a
            # raw delete — a queryset .delete() here crashed walking reverse
            # FKs into tenant-only tables (integrations_tenantmpesaconfig).
            from clients.services.tenant_service import ManageTenant
            ManageTenant.delete_tenant(Client.objects.get(id=row["id"]))
            deleted += 1
            logger.info(
                f"[OrphanCleanup] Deleted orphaned tenant schema={schema_name} email={email}"
            )
        except ProgrammingError as exc:
            logger.error(
                f"[OrphanCleanup] ProgrammingError deleting {schema_name}: {exc}"
            )
        except Exception as exc:
            logger.error(
                f"[OrphanCleanup] Failed to delete orphan {schema_name}: {exc}"
            )

    logger.info(f"[OrphanCleanup] Cleaned up {deleted} orphaned pending tenant(s).")
    return {"deleted": deleted}
