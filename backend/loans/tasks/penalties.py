import logging
from celery import shared_task
from django.core.cache import cache
from loans.services.penalty_service import PenaltyService

logger = logging.getLogger("loans.tasks.penalties")


@shared_task(
    bind=True,
    name="loans.tasks.penalties.recalculate_loan_penalties",
    autoretry_for=(Exception,),
    retry_kwargs={"max_retries": 3, "countdown": 300},
    time_limit=3600,
    soft_time_limit=3300,
)
def recalculate_loan_penalties(self):
    """
    Calculate and apply penalties for overdue loans across all tenants.

    Schedule: Daily at 08:00 EAT (Africa/Nairobi) — see CELERY_BEAT_SCHEDULE.
    """
    lock_key = "task_lock:recalculate_loan_penalties"
    if not cache.add(lock_key, "1", timeout=3600):
        logger.info("[LoanPenalties] Skipped — another instance is already running")
        return {"status": "SKIPPED", "reason": "already running"}
    try:
        logger.info("[LoanPenalties] Starting daily penalty calculation task")
        result = PenaltyService().run_daily()
        logger.info(
            "[LoanPenalties] Completed: applied=%s, failed=%s, tenants=%s",
            result.get("total_applied", 0),
            result.get("total_failed", 0),
            result.get("tenants_processed", 0),
        )
        return result
    finally:
        cache.delete(lock_key)
