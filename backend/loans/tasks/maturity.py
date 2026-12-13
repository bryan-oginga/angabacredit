"""
Daily at 08:30 EAT, after penalties: each tenant's at-maturity actions
(flag / penalty / rollover / rollover + penalty / write-off) — see
loans.services.maturity_service.
"""
import logging

from celery import shared_task
from django.core.cache import cache

logger = logging.getLogger("loans.maturity")


@shared_task(name="loans.tasks.maturity.run_maturity_actions", time_limit=3600, soft_time_limit=3300)
def run_maturity_actions():
    if not cache.add("task_lock:run_maturity_actions", "1", timeout=3600):
        return {"status": "SKIPPED"}
    from django_tenants.utils import get_tenant_model, schema_context
    from loans.services.maturity_service import run_for_tenant

    totals = {}
    try:
        tenants = get_tenant_model().objects.exclude(schema_name="public").filter(status__in=["active", "suspended"]).only("schema_name")
        for tenant in tenants:
            try:
                with schema_context(tenant.schema_name):
                    for outcome, n in run_for_tenant().items():
                        totals[outcome] = totals.get(outcome, 0) + n
            except Exception:
                logger.exception("[Maturity] failed for tenant %s", tenant.schema_name)
    finally:
        cache.delete("task_lock:run_maturity_actions")
    return {"status": "OK", **totals}
