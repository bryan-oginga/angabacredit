"""
Every 15 minutes: put recent M-Pesa payments that never reached a loan or
Reconciliation (a paybill callback that died half-way) on Reconciliation →
Unmatched payments, so staff see them without opening the screen first.

Only the last few days: older stray payments are picked up when staff open
Reconciliation, as before — this task never reaches back into history.
"""
import logging
from datetime import timedelta

from celery import shared_task
from django.core.cache import cache
from django.utils import timezone

logger = logging.getLogger("finance.reconciliation")

LOOK_BACK = timedelta(days=3)


@shared_task(name="finance.sync_unmatched_payments")
def sync_unmatched_payments():
    if not cache.add("task_lock:sync_unmatched_payments", "1", timeout=14 * 60):
        return {"status": "SKIPPED"}
    from django_tenants.utils import get_tenant_model, schema_context
    from finance.services.reconciliation_service import sync_unmatched_mpesa

    since = timezone.now() - LOOK_BACK
    found = 0
    tenants = get_tenant_model().objects.exclude(schema_name="public").filter(
        status__in=["active", "suspended"]
    ).only("schema_name")
    for tenant in tenants:
        try:
            with schema_context(tenant.schema_name):
                found += sync_unmatched_mpesa(since=since)
        except Exception:
            logger.exception("[ReconSync] failed for tenant %s", tenant.schema_name)
    return {"status": "OK", "found": found}
