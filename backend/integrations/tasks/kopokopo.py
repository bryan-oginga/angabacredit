"""
Kopo Kopo background jobs.

  kopokopo_send_money_task   send one queued disbursement (no auto-retry: an
                             unclear failure could pay the loan twice)
  kopokopo_poll_payments     every 6 h: ask Kopo Kopo for the last 48 h of
                             till payments, so a missed webhook still posts
  kopokopo_sweep_payouts     every 10 min: ask about payouts whose result
                             callback hasn't come
"""
import logging

from celery import shared_task
from django.core.cache import cache
from django.db import connections
from django_tenants.utils import get_tenant_model, schema_context

logger = logging.getLogger("integrations.kopokopo")


def _tenants():
    return (get_tenant_model().objects.exclude(schema_name="public")
            .filter(status__in=["active", "suspended"]).only("schema_name"))


@shared_task(name="integrations.kopokopo_send_money")
def kopokopo_send_money_task(txn_id: int, tenant_schema: str):
    connections.close_all()
    with schema_context(tenant_schema):
        from integrations.services.kopokopo_payments import send_payout
        txn = send_payout(txn_id)
        return {"id": txn.pk, "status": txn.status}


@shared_task(name="integrations.kopokopo_poll_payments")
def kopokopo_poll_payments():
    if not cache.add("task_lock:kopokopo_poll", "1", timeout=600):
        return {"status": "SKIPPED"}
    from integrations.models.kopokopo_config import TenantKopoKopoConfig
    from integrations.services.kopokopo_payments import request_poll

    asked = 0
    for tenant in _tenants():
        try:
            with schema_context(tenant.schema_name):
                config = TenantKopoKopoConfig.active()
                if config and config.collections_enabled and config.webhooks_registered_at:
                    request_poll(config)
                    asked += 1
        except Exception:
            logger.exception("[Kopo Kopo] Poll request failed for %s", tenant.schema_name)
    return {"status": "OK", "asked": asked}


@shared_task(name="integrations.kopokopo_sweep_payouts")
def kopokopo_sweep_payouts():
    if not cache.add("task_lock:kopokopo_sweep_payouts", "1", timeout=540):
        return {"status": "SKIPPED"}
    from integrations.services.kopokopo_payments import sweep_payouts

    checked = 0
    for tenant in _tenants():
        try:
            with schema_context(tenant.schema_name):
                checked += sweep_payouts()
        except Exception:
            logger.exception("[Kopo Kopo] Payout sweep failed for %s", tenant.schema_name)
    return {"status": "OK", "checked": checked}
