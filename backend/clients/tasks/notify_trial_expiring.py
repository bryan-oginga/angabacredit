import logging
from celery import shared_task
from django.core.cache import cache
from django.utils import timezone

logger = logging.getLogger(__name__)


@shared_task(bind=True, name="clients.notify_trial_expiring", max_retries=3)
def notify_trial_expiring(self):
    """
    Daily beat task — sends an email/SMS to clients whose trial expires in exactly
    2 days. Runs in the public schema (Client is a public model).
    """
    lock_key = "task_lock:notify_trial_expiring"
    if not cache.add(lock_key, "1", timeout=3600):
        logger.info("[TrialNotify] Skipped — another instance is already running")
        return {"status": "SKIPPED", "reason": "already running"}

    try:
        from clients.models.client import Client

        now = timezone.now()
        window_start = now + timezone.timedelta(days=1, hours=23)
        window_end = now + timezone.timedelta(days=2, hours=1)

        expiring = Client.objects.filter(
            trial_ends_at__gte=window_start,
            trial_ends_at__lte=window_end,
            status=Client.Status.ACTIVE,
            is_active=True,
        )

        count = 0
        for client in expiring:
            try:
                _send_trial_expiry_notice(client)
                count += 1
            except Exception as exc:
                logger.error(
                    "[TrialNotify] Failed to notify %s: %s", client.account_number, exc
                )

        logger.info("[TrialNotify] Sent %d trial expiry notice(s).", count)
        return {"notified": count}
    finally:
        cache.delete(lock_key)


def _send_trial_expiry_notice(client):
    from notifications.services.dispatcher import NotificationDispatcher

    context = {
        "first_name": client.first_name,
        "organization_name": client.organization_name,
        "subdomain": client.subdomain,
        "trial_end_date": client.trial_ends_at.date() if client.trial_ends_at else "soon",
        "account_number": client.account_number,
    }

    NotificationDispatcher().trigger(
        event="trial_expiring_soon",
        recipient=client,
        context=context,
    )
    logger.info("[TrialNotify] Sent expiry notice to %s", client.account_number)
