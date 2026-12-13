from django.db.models.signals import post_save
from django.db import transaction
from django.dispatch import receiver
import logging
from django.conf import settings
from clients.models.client_profile import ClientProfile
from clients.models.client import Client

logger = logging.getLogger('clients')


@receiver(post_save, sender=Client)
def handle_client_creation(sender, instance: Client, created: bool, **kwargs):
    """
    Queues the schema-provisioning Celery task after a new Client is saved.

    NOTE: We no longer set status=CREATING here. The Celery task owns all
    status transitions (CREATING → PROVISIONING → ACTIVE / ERROR).
    Setting status here via a raw update() caused a race condition where
    the task's guard check (status == ACTIVE → skip) could misfire, and
    the status column got out of sync with what the task actually did.
    """
    if not created:
        return

    if instance.status != Client.Status.PENDING:
        # PENDING_VERIFICATION = public signup — provisioning starts AFTER email
        # verification, not here. Any other non-PENDING status also skips.
        logger.info(
            f"[Signal] Skipping schema task for {instance.subdomain} "
            f"— status is '{instance.status}' (not PENDING)"
        )
        return

    logger.info(
        f"[Signal] New client created: {instance.organization_name} "
        f"({instance.subdomain}) — queuing provisioning task"
    )

    def trigger_task():
        from onboarding.tasks.create_client_schema import create_client_schema
        if getattr(settings, 'CELERY_TASK_ALWAYS_EAGER', False):
            create_client_schema.apply(args=[instance.id])
        else:
            create_client_schema.delay(instance.id)
        logger.info(f"[Signal] Schema creation task queued for {instance.subdomain}")

    # on_commit ensures the Client row is visible to the Celery worker
    # before the task tries to fetch and lock it.
    transaction.on_commit(trigger_task)


@receiver(post_save, sender=Client)
def create_client_related_records(sender, instance: Client, created: bool, **kwargs):
    """
    Creates a bare ClientProfile so that profile lookups never raise
    RelatedObjectDoesNotExist. Uses get_or_create because
    OnboardClientSerializer also creates/updates the profile with branding
    data — whichever runs first wins the INSERT, the other skips safely.
    """
    if not created:
        return

    profile, was_created = ClientProfile.objects.get_or_create(client=instance)
    if was_created:
        logger.info(f"[Signal] Created bare ClientProfile for {instance.subdomain}")
    else:
        logger.debug(f"[Signal] ClientProfile already existed for {instance.subdomain} — skipped")