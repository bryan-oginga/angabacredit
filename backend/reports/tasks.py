"""
Hourly: each tenant's daily summary email, sent once a day at the hour the
tenant chose (reports.services.daily_summary.send_due).
"""
import logging

from celery import shared_task
from django.core.cache import cache

logger = logging.getLogger("reports.daily_summary")


@shared_task(name="reports.send_daily_summaries", time_limit=1800, soft_time_limit=1700)
def send_daily_summaries():
    if not cache.add("task_lock:send_daily_summaries", "1", timeout=1700):
        return {"status": "SKIPPED"}
    from django_tenants.utils import get_tenant_model, schema_context
    from reports.services.daily_summary import send_due

    sent = 0
    try:
        for tenant in get_tenant_model().objects.exclude(schema_name="public").filter(status="active").only("schema_name"):
            try:
                with schema_context(tenant.schema_name):
                    if send_due():
                        sent += 1
            except Exception:
                logger.exception("[DailySummary] failed for tenant %s", tenant.schema_name)
    finally:
        cache.delete("task_lock:send_daily_summaries")
    return {"status": "OK", "tenants_sent": sent}
