import logging

from celery import shared_task
from django.core.cache import cache
from django.utils import timezone

logger = logging.getLogger(__name__)

THRESHOLDS = [30, 60, 90]


@shared_task(bind=True, name="clients.dormant_reengagement", max_retries=3)
def send_dormant_reengagement_nudges(self):
    """
    Daily beat task — nudges workspaces that have crossed a 30/60/90-day
    dormancy milestone (no authenticated tenant-user activity) with a
    re-engagement email/SMS. Each milestone fires once per client, ever —
    debounced via PlatformNotificationLog rather than a dedicated tracking
    field, since it's a low-frequency, non-critical send.
    """
    lock_key = "task_lock:dormant_reengagement"
    if not cache.add(lock_key, "1", timeout=3600):
        logger.info("[Dormant] Skipped — another instance is already running")
        return {"status": "SKIPPED", "reason": "already running"}

    try:
        from clients.models.client import Client
        from communications.models import PlatformNotificationLog

        now = timezone.now()
        count = 0

        for threshold in THRESHOLDS:
            cutoff = now - timezone.timedelta(days=threshold)
            candidates = Client.objects.filter(
                status=Client.Status.ACTIVE,
                is_active=True,
                last_activity_at__isnull=False,
                last_activity_at__lte=cutoff,
            )
            already_notified = set(
                PlatformNotificationLog.objects.filter(
                    event="dormant_re_engagement",
                    metadata__threshold=threshold,
                ).values_list("client_id", flat=True)
            )
            for client in candidates:
                if client.id in already_notified:
                    continue
                try:
                    _notify_dormant(client, threshold)
                    count += 1
                except Exception as exc:
                    logger.error("[Dormant] Failed to notify %s: %s", client.account_number, exc)

        logger.info("[Dormant] Sent %d re-engagement nudge(s).", count)
        return {"notified": count}
    finally:
        cache.delete(lock_key)


def _notify_dormant(client, threshold):
    from notifications.services.dispatcher import NotificationDispatcher
    from communications.services.context_service import build_client_context

    context = build_client_context(client)
    context["dormant_days"] = threshold
    NotificationDispatcher().trigger(
        event="dormant_re_engagement",
        recipient=client,
        context=context,
        push=False,
        log_metadata={"threshold": threshold},
    )
