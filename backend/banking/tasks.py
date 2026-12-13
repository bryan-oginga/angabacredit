import logging

from celery import shared_task
from django.db import connections
from django_tenants.utils import schema_context

logger = logging.getLogger("banking.payouts")


@shared_task(name="send_bank_payout_task")
def send_bank_payout_task(payout_id: int, tenant_schema: str):
    """
    Send one bank payout. No automatic retries on purpose: a retry after an
    unclear failure could pay the loan twice. banking.services.payouts.send()
    only ever sends a payout that is still PENDING.
    """
    connections.close_all()
    with schema_context(tenant_schema):
        from banking.services.payouts import send
        payout = send(payout_id)
        return {"reference": payout.reference, "status": payout.status}


@shared_task(name="banking.poll_bank_collections")
def poll_bank_collections():
    """Read new credits from banks without push notifications (e.g. Absa) — banking.services.polling."""
    from django.core.cache import cache
    from django_tenants.utils import get_tenant_model

    if not cache.add("task_lock:poll_bank_collections", "1", timeout=280):
        return {"status": "SKIPPED"}
    from banking.services.polling import poll_due

    checked = new = 0
    tenants = (get_tenant_model().objects.exclude(schema_name="public")
               .filter(status__in=["active", "suspended"]).only("schema_name"))
    for tenant in tenants:
        try:
            with schema_context(tenant.schema_name):
                c, n = poll_due()
                checked += c
                new += n
        except Exception:
            logger.exception("[Bank poll] Failed for %s", tenant.schema_name)
    return {"status": "OK", "checked": checked, "new": new}
