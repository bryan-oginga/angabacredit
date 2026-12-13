import logging

from celery import shared_task
from django.core.cache import cache
from django.utils import timezone

logger = logging.getLogger(__name__)

GRACE_DAYS = 5


@shared_task(bind=True, name="clients.flag_overdue_subscriptions", max_retries=3)
def flag_overdue_subscriptions(self):
    """
    Daily beat task — for active, non-trial subscriptions whose
    next_billing_date has passed with no payment, start a grace period
    (Client.grace_period_ends_at) and notify the client. Once the grace
    period elapses, the existing clients.auto_suspend_non_paying task
    picks them up and suspends them.
    """
    lock_key = "task_lock:flag_overdue_subscriptions"
    if not cache.add(lock_key, "1", timeout=3600):
        logger.info("[Overdue] Skipped — another instance is already running")
        return {"status": "SKIPPED", "reason": "already running"}

    try:
        from clients.models.client import Client
        from subscriptions.models.client_subscription import ClientSubscription

        now = timezone.now()
        # Local (EAT) date — this runs at 00:30 EAT, when the UTC date is
        # still yesterday, so now.date() started grace a day late.
        today = timezone.localdate()

        overdue = ClientSubscription.objects.select_related("client").filter(
            next_billing_date__lt=today,
            subscription_status="active",
            is_trial=False,
            is_cancelled=False,
            client__status=Client.Status.ACTIVE,
            client__is_active=True,
            client__grace_period_ends_at__isnull=True,
        )

        count = 0
        for sub in overdue:
            try:
                client = sub.client
                client.grace_period_ends_at = now + timezone.timedelta(days=GRACE_DAYS)
                client.save(update_fields=["grace_period_ends_at"])
                _notify_client_overdue(client, sub)
                count += 1
            except Exception as exc:
                logger.error(
                    "[Overdue] Failed to flag %s: %s", sub.client.account_number, exc
                )

        logger.info("[Overdue] Flagged %d overdue subscription(s) into grace period.", count)
        return {"flagged": count}
    finally:
        cache.delete(lock_key)


def _notify_client_overdue(client, sub):
    """Message 2 of 3 — friendly "payment due today" as the grace period starts."""
    try:
        from billing.services import overdue_payment_context
        from notifications.services.dispatcher import NotificationDispatcher
        NotificationDispatcher().trigger(
            event="payment_due_today",
            recipient=client,
            context={**overdue_payment_context(client), "grace_days": GRACE_DAYS},
        )
    except Exception as exc:
        logger.warning("[Overdue] Client overdue notice failed for %s: %s", client.account_number, exc)
