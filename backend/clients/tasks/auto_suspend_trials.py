import logging

from celery import shared_task
from django.core.cache import cache
from django.utils import timezone

logger = logging.getLogger(__name__)


@shared_task(bind=True, name="clients.auto_suspend_expired_trials", max_retries=3)
def auto_suspend_expired_trials(self):
    """
    Daily beat task — suspends all ACTIVE trial clients whose trial_ends_at
    has passed. Runs in the public schema (Client is a public model).
    """
    lock_key = "task_lock:auto_suspend_expired_trials"
    if not cache.add(lock_key, "1", timeout=3600):
        logger.info("[AutoSuspend] Skipped expired-trials — another instance is already running")
        return {"status": "SKIPPED", "reason": "already running"}
    try:
        from clients.models.client import Client
        from publicaudit.utils import log_admin_action

        now = timezone.now()
        expired = Client.objects.filter(
            trial_ends_at__lt=now,
            trial_ends_at__isnull=False,
            status=Client.Status.ACTIVE,
            is_active=True,
        )

        count = 0
        for client in expired:
            try:
                trial_end_date = client.trial_ends_at.date()
                note = f"Trial ended on {trial_end_date} — auto-suspended by system."
                client.suspend(
                    reason=Client.SuspensionReason.TRIAL_EXPIRED,
                    note=note,
                )
                log_admin_action(
                    user=None, action="suspend", request=None,
                    content_object=client,
                    metadata={
                        "reason": Client.SuspensionReason.TRIAL_EXPIRED,
                        "note": note,
                        "organization_name": client.organization_name,
                        "automated": True,
                    },
                )
                _push_lifecycle_event(client, "suspended", Client.SuspensionReason.TRIAL_EXPIRED)
                _notify_client_trial_expired(client, trial_end_date)
                count += 1
            except Exception as exc:
                logger.error(
                    f"[AutoSuspend] Failed to suspend trial client {client.account_number}: {exc}"
                )

        logger.info(f"[AutoSuspend] Suspended {count} expired trial client(s).")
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


def _notify_client_trial_expired(client, trial_end_date):
    """Tell the tenant's own contact — not just Lendpoint's internal admins."""
    try:
        from notifications.services.dispatcher import NotificationDispatcher
        NotificationDispatcher().trigger(
            event="trial_expired",
            recipient=client,
            context={
                "first_name": client.first_name,
                "organization_name": client.organization_name,
                "subdomain": client.subdomain,
                "trial_end_date": trial_end_date,
                "account_number": client.account_number,
            },
        )
    except Exception as exc:
        logger.warning(f"[AutoSuspend] Client trial-expired notice failed for {client.account_number}: {exc}")
