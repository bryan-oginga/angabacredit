import logging
from datetime import timedelta

from celery import shared_task
from django.utils import timezone

logger = logging.getLogger(__name__)

_STUCK_PENDING_MINUTES = 10   # task dispatch likely failed — re-queue
_STUCK_CREATING_MINUTES = 30  # schema creation task died mid-run — re-queue


@shared_task(bind=True, name="clients.reprovision_stuck_tenants", max_retries=0)
def reprovision_stuck_tenants(self):
    """
    Every 15 minutes — re-queue create_client_schema for clients that got
    stuck because the task dispatch failed at signup time (broker blip) or
    the provisioning worker died mid-run.

    PENDING  >10 min  → .delay() at signup was swallowed; task never queued.
    CREATING >30 min  → worker died after marking CREATING but before ACTIVE.

    PENDING_VERIFICATION is handled separately by cleanup_orphaned_pending_tenants.
    """
    from clients.models.client import Client
    from onboarding.tasks.create_client_schema import create_client_schema

    now = timezone.now()
    pending_cutoff = now - timedelta(minutes=_STUCK_PENDING_MINUTES)
    creating_cutoff = now - timedelta(minutes=_STUCK_CREATING_MINUTES)

    stuck = list(
        Client.objects.filter(
            status__in=[Client.Status.PENDING, Client.Status.CREATING],
        ).filter(
            # created_at covers PENDING; provisioning_started_at covers CREATING
            created_at__lt=pending_cutoff,
        ).values("id", "schema_name", "status", "subdomain")
    )

    # Also catch CREATING clients whose provisioning_started_at is old
    stuck_creating = list(
        Client.objects.filter(
            status=Client.Status.CREATING,
            provisioning_started_at__lt=creating_cutoff,
        ).exclude(id__in=[r["id"] for r in stuck])
        .values("id", "schema_name", "status", "subdomain")
    )

    all_stuck = stuck + stuck_creating

    if not all_stuck:
        logger.info("[Reprovision] No stuck tenants found.")
        return {"requeued": 0}

    requeued = 0
    for row in all_stuck:
        try:
            create_client_schema.apply_async(
                kwargs={"client_id": row["id"]},
                queue="critical",
            )
            requeued += 1
            logger.warning(
                "[Reprovision] Re-queued provisioning: subdomain=%s status=%s schema=%s",
                row["subdomain"], row["status"], row["schema_name"],
            )
        except Exception as exc:
            logger.error(
                "[Reprovision] Could not re-queue client_id=%s: %s",
                row["id"], exc,
            )

    logger.info("[Reprovision] Re-queued %s stuck tenant(s).", requeued)
    return {"requeued": requeued}
