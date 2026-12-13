import logging
from celery import shared_task
from django.core.cache import cache
from loans.services.repayment_reminder_service import RepaymentReminderService

logger = logging.getLogger("loans.tasks.repayment_reminders")


@shared_task(
    bind=True,
    name="loans.tasks.repayment_reminders.send_loan_repayment_reminders",
    autoretry_for=(Exception,),
    retry_kwargs={"max_retries": 3, "countdown": 300},
    time_limit=3600,
    soft_time_limit=3300,
)
def send_loan_repayment_reminders(self, tenant_schema=None, job_key=None, days_before_due=None):
    """
    Send loan repayment reminders.

    Called two ways:
      - Globally, no kwargs, via the fixed CELERY_BEAT_SCHEDULE entry (fallback
        safety net — loops every tenant, resolving each one's own ScheduledJob
        settings).
      - Per-tenant, with tenant_schema/job_key/days_before_due kwargs, via the
        PeriodicTask created by ScheduledJob.sync_to_celery() when a tenant
        configures "Loan Reminder" in Manage Schedules.
    """
    # Per-tenant automation fires get their own lock slot so they don't
    # collide with each other or with the global run.
    scope = f"{tenant_schema}:{job_key}" if tenant_schema else "global"
    lock_key = f"task_lock:send_loan_repayment_reminders:{scope}"
    if not cache.add(lock_key, "1", timeout=3600):
        logger.info("[LoanReminders] Skipped scope=%s — another instance is already running", scope)
        return {"status": "SKIPPED", "reason": "already running", "scope": scope}
    try:
        logger.info("[LoanReminders] Starting repayment reminder task (scope=%s)", scope)
        result = RepaymentReminderService().run_daily(
            tenant_schema=tenant_schema, days_before_due=days_before_due
        )
        logger.info(
            "[LoanReminders] Completed: sent=%s, failed=%s, tenants=%s",
            result.get("total_sent", 0),
            result.get("total_failed", 0),
            result.get("tenants_processed", 0),
        )
        return result
    finally:
        cache.delete(lock_key)
