"""
automations/models/signals.py

Signals that keep django-celery-beat in sync whenever a ScheduledJob
is saved or deleted.

IMPORTANT: PeriodicTask lives in the PUBLIC schema.
           ScheduledJob lives in TENANT schemas.
           We must switch to public context before touching PeriodicTask.
"""

import logging

from django.db.models.signals import post_save, post_delete
from django.dispatch import receiver
from django_tenants.utils import schema_context, get_tenant

from .scheduled_job import ScheduledJob

logger = logging.getLogger("automations.signals")


def _get_current_tenant_schema() -> str:
    """
    Returns the schema name for the currently active tenant.
    django-tenants sets this on the connection for each request.
    """
    from django.db import connection
    return connection.schema_name


@receiver(post_save, sender=ScheduledJob)
def sync_job_to_celery(sender, instance: ScheduledJob, created: bool, **kwargs):
    """
    After a ScheduledJob is saved (created or updated):
      1. Resolve the current tenant's schema name
      2. Switch to PUBLIC schema
      3. Create/update the PeriodicTask

    This fires for both admin changes and API updates.
    """
    tenant_schema = _get_current_tenant_schema()

    if tenant_schema == "public":
        # Safety guard: never sync from public context
        logger.warning(
            "[ScheduledJob signal] Skipping sync — running in public schema."
        )
        return

    try:
        with schema_context("public"):
            instance.sync_to_celery(tenant_schema)
            logger.info(
                "[ScheduledJob signal] Synced job '%s' for tenant '%s' (enabled=%s)",
                instance.job_key,
                tenant_schema,
                instance.enabled,
            )
    except Exception as exc:
        # Log but don't crash the request — the job save itself succeeded.
        logger.exception(
            "[ScheduledJob signal] Failed to sync job '%s' for tenant '%s': %s",
            instance.job_key,
            tenant_schema,
            exc,
        )


@receiver(post_delete, sender=ScheduledJob)
def disable_job_in_celery(sender, instance: ScheduledJob, **kwargs):
    """
    When a ScheduledJob is deleted, disable (not delete) its PeriodicTask.
    We never hard-delete PeriodicTasks so Beat history is preserved.
    """
    tenant_schema = _get_current_tenant_schema()

    if tenant_schema == "public":
        return

    try:
        with schema_context("public"):
            instance.delete_from_celery(tenant_schema)
            logger.info(
                "[ScheduledJob signal] Disabled PeriodicTask for '%s' tenant '%s'",
                instance.job_key,
                tenant_schema,
            )
    except Exception as exc:
        logger.exception(
            "[ScheduledJob signal] Failed to disable PeriodicTask for '%s': %s",
            instance.job_key,
            exc,
        )