import logging

from celery import shared_task
from django.core.cache import cache
from django.utils import timezone

logger = logging.getLogger(__name__)

# Fires the day before auto_suspend_non_paying would suspend the workspace —
# the second touch in what's otherwise a single-notice overdue flow
# (flag_overdue_subscriptions.py sends the first one when grace starts).
FINAL_NOTICE_WINDOW_DAYS = 1


@shared_task(bind=True, name="clients.send_overdue_final_notice", max_retries=3)
def send_overdue_final_notice(self):
    """
    Daily beat task — sends a "final notice" payment_overdue reminder to
    clients whose grace period ends within FINAL_NOTICE_WINDOW_DAYS, so the
    overdue flow is a two-touch sequence (initial notice + final warning)
    rather than a single notification with no follow-up before suspension.
    """
    lock_key = "task_lock:send_overdue_final_notice"
    if not cache.add(lock_key, "1", timeout=3600):
        logger.info("[OverdueFinalNotice] Skipped — another instance is already running")
        return {"status": "SKIPPED", "reason": "already running"}

    try:
        from clients.models.client import Client
        from communications.models import PlatformNotificationLog

        now = timezone.now()
        window_end = now + timezone.timedelta(days=FINAL_NOTICE_WINDOW_DAYS)

        candidates = Client.objects.filter(
            status=Client.Status.ACTIVE,
            is_active=True,
            grace_period_ends_at__isnull=False,
            grace_period_ends_at__gt=now,
            grace_period_ends_at__lte=window_end,
        )

        already_notified = set(
            PlatformNotificationLog.objects.filter(
                event="payment_final_reminder",
                metadata__stage="final_notice",
                created_at__gte=now - timezone.timedelta(days=FINAL_NOTICE_WINDOW_DAYS + 1),
            ).values_list("client_id", flat=True)
        )

        count = 0
        for client in candidates:
            if client.id in already_notified:
                continue
            try:
                _notify_final_notice(client)
                count += 1
            except Exception as exc:
                logger.error("[OverdueFinalNotice] Failed to notify %s: %s", client.account_number, exc)

        logger.info("[OverdueFinalNotice] Sent %d final notice(s).", count)
        return {"notified": count}
    finally:
        cache.delete(lock_key)


def _notify_final_notice(client):
    """Message 3 of 3 — last friendly reminder, the day before the pause."""
    from billing.services import overdue_payment_context
    from notifications.services.dispatcher import NotificationDispatcher

    NotificationDispatcher().trigger(
        event="payment_final_reminder",
        recipient=client,
        context=overdue_payment_context(client),
        push=False,
        log_metadata={"stage": "final_notice"},
    )
