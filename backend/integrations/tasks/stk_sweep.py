"""
Every 2 minutes: settle recent STK repayments still PROCESSING — failures
from an STK query, and payments M-Pesa confirmed whose callback never came
(credited with a provisional receipt). See integrations.services.stk_status.
Covers members who closed the app before it finished polling.
"""
import logging

from celery import shared_task
from django.core.cache import cache

logger = logging.getLogger("integrations.stk_status")


@shared_task(name="integrations.sweep_pending_stk_repayments")
def sweep_pending_stk_repayments():
    if not cache.add("task_lock:sweep_pending_stk", "1", timeout=110):
        return {"status": "SKIPPED"}
    from django_tenants.utils import get_tenant_model, schema_context
    from integrations.services.stk_status import sweep_pending

    looked_at = 0
    tenants = get_tenant_model().objects.exclude(schema_name="public").filter(
        status__in=["active", "suspended"]
    ).only("schema_name")
    for tenant in tenants:
        try:
            with schema_context(tenant.schema_name):
                looked_at += sweep_pending()
        except Exception:
            logger.exception("[STKSweep] failed for tenant %s", tenant.schema_name)
    return {"status": "OK", "checked": looked_at}
