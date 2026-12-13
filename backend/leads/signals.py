import logging

from django.db import transaction
from django.db.models.signals import post_save, pre_delete
from django.dispatch import receiver

from clients.models import Client
from leads.services.sync import mark_tenant_deleted, sync_lead_for_client

logger = logging.getLogger(__name__)


@receiver(post_save, sender=Client)
def client_saved(sender, instance, created, raw=False, **kwargs):
    if raw or instance.schema_name == "public":
        return
    try:
        with transaction.atomic():  # savepoint — never poison the caller's transaction
            sync_lead_for_client(instance, created=created)
    except Exception:
        # Lead capture must never break onboarding.
        logger.exception("[leads] sync failed for client %s", instance.pk)


@receiver(pre_delete, sender=Client)
def client_deleting(sender, instance, **kwargs):
    if instance.schema_name == "public":
        return
    mark_tenant_deleted(instance)
