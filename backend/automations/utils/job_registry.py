from django.db import models


class Frequency(models.TextChoices):
    DAILY   = "daily",   "Daily"
    WEEKLY  = "weekly",  "Weekly"
    MONTHLY = "monthly", "Monthly"


class DayOfWeek(models.TextChoices):
    MONDAY    = "monday",    "Monday"
    TUESDAY   = "tuesday",   "Tuesday"
    WEDNESDAY = "wednesday", "Wednesday"
    THURSDAY  = "thursday",  "Thursday"
    FRIDAY    = "friday",    "Friday"
    SATURDAY  = "saturday",  "Saturday"
    SUNDAY    = "sunday",    "Sunday"


# ---------------------------------------------------------------------------
# Registry: predefined SCHEDULED jobs only.
# These are all cron/periodic jobs — not event-driven triggers.
# The task_name MUST match the @shared_task(name=...) exactly.
# Admins adjust timing only — they cannot invent new job_keys.
# ---------------------------------------------------------------------------

JOB_REGISTRY = {

    # ── Notifications ──────────────────────────────────────────────────────

    "loan_reminder": {
        "label":       "Loan Reminder",
        "description": "Remind members of upcoming loan payment due dates",
        "task_name":   "loans.tasks.repayment_reminders.send_loan_repayment_reminders",
        "category":    "notifications",
        "default_enabled":         True,
        "default_frequency":       Frequency.DAILY,
        "default_time_of_day":     "08:00",
        "default_days_before_due": 3,
    },

    # ── Financial ──────────────────────────────────────────────────────────

    "loan_recalculation": {
        "label":       "Loan Interest Recalculation",
        "description": "Accrue daily interest on all active loan balances",
        "task_name":   "loans.tasks.recalculate_loans",
        "category":    "financial",
        "default_enabled":     True,
        "default_frequency":   Frequency.DAILY,
        "default_time_of_day": "02:00",
    },

    "penalty_recalculation": {
        "label":       "Penalty Recalculation",
        "description": "Calculate and apply penalties for overdue loans",
        "task_name":   "loans.tasks.penalties.recalculate_loan_penalties",
        "category":    "financial",
        "default_enabled":     True,
        "default_frequency":   Frequency.DAILY,
        "default_time_of_day": "01:00",
    },

}