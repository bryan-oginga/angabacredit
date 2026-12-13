import logging
from celery import shared_task
from django.core.cache import cache
from loans.services.recalculation_service import LoanRecalculationService

logger = logging.getLogger("loans.tasks.recalculate_loans")


@shared_task(
    bind=True,
    name="loans.tasks.recalculate_loans",
    autoretry_for=(Exception,),
    retry_kwargs={"max_retries": 3, "countdown": 300},
    time_limit=3600,
    soft_time_limit=3300,
)
def recalculate_loans(self, tenant_schema=None, job_key=None):
    """
    Safety-net: recalculate outstanding balances and auto-close fully paid loans.

    When called via ScheduledJob automation the lock is per-tenant so parallel
    runs for different tenants are allowed. When called globally the lock covers
    the whole run.
    """
    # Per-tenant automation tasks get their own lock slot
    scope = f"{tenant_schema}:{job_key}" if tenant_schema else "global"
    lock_key = f"task_lock:recalculate_loans:{scope}"
    if not cache.add(lock_key, "1", timeout=3600):
        logger.info("[LoanRecalculation] Skipped for scope=%s — already running", scope)
        return {"status": "SKIPPED", "reason": "already running", "scope": scope}
    try:
        logger.info("[LoanRecalculation] Starting recalculation task (scope=%s)", scope)
        result = LoanRecalculationService().run_daily()
        logger.info(
            "[LoanRecalculation] Completed: processed=%s, failed=%s, tenants=%s",
            result.get("total_processed", 0),
            result.get("total_failed", 0),
            result.get("tenants_processed", 0),
        )
        return result
    finally:
        cache.delete(lock_key)
