import logging

from celery import shared_task
from django.core.cache import cache
from django.utils import timezone

logger = logging.getLogger(__name__)


@shared_task(bind=True, name="clients.auto_suspend_non_paying", max_retries=3)
def auto_suspend_non_paying(self):
    """
    Daily beat task — suspends all ACTIVE clients whose grace_period_ends_at
    has passed (i.e. they were given extra time after subscription expiry but
    still haven't paid).
    """
    lock_key = "task_lock:auto_suspend_non_paying"
    if not cache.add(lock_key, "1", timeout=3600):
        logger.info("[AutoSuspend] Skipped non-paying — another instance is already running")
        return {"status": "SKIPPED", "reason": "already running"}
    try:
        from clients.models.client import Client

        now = timezone.now()
        overdue = Client.objects.filter(
            grace_period_ends_at__lt=now,
            grace_period_ends_at__isnull=False,
            status=Client.Status.ACTIVE,
            is_active=True,
        )

        count = 0
        for client in overdue:
            try:
                client.suspend(
                    reason=Client.SuspensionReason.NON_PAYMENT,
                    note=(
                        f"Grace period ended {client.grace_period_ends_at.date()} "
                        f"— auto-suspended for non-payment."
                    ),
                )
                _push_lifecycle_event(client, "suspended", Client.SuspensionReason.NON_PAYMENT)
                _notify_client_suspended(client)
                count += 1
            except Exception as exc:
                logger.error(
                    f"[AutoSuspend] Failed to suspend non-paying client {client.account_number}: {exc}"
                )

        logger.info(f"[AutoSuspend] Suspended {count} non-paying client(s).")
        return {"suspended": count}
    finally:
        cache.delete(lock_key)


def _push_lifecycle_event(client, event, reason):
    try:
        from notifications.services.push_service import notify_admin
        notify_admin(
            event_type="TENANT_PROVISIONED",
            title=f"Tenant Auto-{event.capitalize()}",
            message=(
                f"{client.organization_name} ({client.subdomain}) was auto-{event}. "
                f"Reason: {reason}"
            ),
            data={"client_id": client.id, "reason": reason},
        )
    except Exception as exc:
        logger.warning(f"[AutoSuspend] Notification failed: {exc}")


def _notify_client_suspended(client):
    """Tell the tenant's own contact — not just Lendpoint's internal admins."""
    try:
        from notifications.services.dispatcher import NotificationDispatcher
        NotificationDispatcher().trigger(
            event="account_suspended",
            recipient=client,
            context={
                "first_name": client.first_name,
                "organization_name": client.organization_name,
                "subdomain": client.subdomain,
                "account_number": client.account_number,
            },
        )
    except Exception as exc:
        logger.warning(f"[AutoSuspend] Client suspended notice failed for {client.account_number}: {exc}")
