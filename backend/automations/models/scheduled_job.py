
from django.db import models
from django.utils import timezone
from automations.utils.job_registry import JOB_REGISTRY, Frequency, DayOfWeek


# Model
# ---------------------------------------------------------------------------

class ScheduledJob(models.Model):
    """
    Tenant-owned schedule for a predefined background task.

    Each row corresponds to one PeriodicTask in django-celery-beat.
    The relationship is maintained by sync_to_celery() / delete_from_celery().

    Stored in the TENANT schema — every tenant has their own copy of each job.
    The actual PeriodicTask lives in the PUBLIC schema and includes
    tenant_schema in its kwargs so the worker knows which DB to use.
    """

    # ── Identity ──────────────────────────────────────────────────────────
    job_key = models.CharField(
        max_length=64,
        help_text="Must match a key in JOB_REGISTRY. e.g. 'loan_reminder'",
    )

    # ── On/Off ────────────────────────────────────────────────────────────
    enabled = models.BooleanField(
        default=True,
        help_text="When False the PeriodicTask is disabled — Beat will not fire it.",
    )

    # ── Crontab fields ────────────────────────────────────────────────────
    # We store raw human-friendly values. sync_to_celery() translates them.

    time_of_day = models.CharField(
        max_length=5,
        default="08:00",
        help_text="HH:MM in 24h format. Used as hour/minute in the crontab.",
    )

    day_of_week = models.CharField(
        max_length=16,
        choices=DayOfWeek.choices,
        blank=True,
        null=True,
        help_text="For weekly jobs. Celery uses 0=Sunday … 6=Saturday.",
    )

    day_of_month = models.PositiveSmallIntegerField(
        blank=True,
        null=True,
        help_text="1–28. For monthly jobs.",
    )

    frequency = models.CharField(
        max_length=16,
        choices=Frequency.choices,
        blank=True,
        null=True,
        help_text="Controls which crontab pattern is built.",
    )

    days_before_due = models.PositiveSmallIntegerField(
        blank=True,
        null=True,
        help_text="For loan_reminder: how many days before due date to send.",
    )

    # ── Loan reminder timing (loan_reminder only) ─────────────────────────
    reminder_days_before = models.JSONField(
        blank=True,
        null=True,
        help_text="Days before the due date to remind, e.g. [7, 2]. Null = [days_before_due]; [] = none.",
    )
    remind_on_due_day = models.BooleanField(default=True)
    overdue_reminders_enabled = models.BooleanField(
        default=False,
        help_text="Remind clients who are behind on a live loan.",
    )
    overdue_start_days = models.PositiveSmallIntegerField(
        default=1,
        help_text="First missed-payment reminder once the oldest unpaid installment is this many days overdue.",
    )
    overdue_every_days = models.PositiveSmallIntegerField(
        default=1,
        help_text="Then repeat every N days (1 = daily) until the client catches up.",
    )

    @property
    def advance_days(self):
        """Days-before-due offsets, falling back to the single legacy value."""
        if self.reminder_days_before is not None:
            return sorted({int(d) for d in self.reminder_days_before if int(d) > 0}, reverse=True)
        return [self.days_before_due] if self.days_before_due else []

    # ── Monitoring ────────────────────────────────────────────────────────
    last_run_at = models.DateTimeField(
        blank=True, null=True,
        help_text="Populated by the task itself after each successful run.",
    )

    celery_task_id = models.CharField(
        max_length=255,
        blank=True,
        null=True,
        help_text="The PeriodicTask.name used in django-celery-beat. Auto-set by sync_to_celery().",
    )

    # ── Audit ─────────────────────────────────────────────────────────────
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        # One row per job type per tenant schema
        unique_together = [("job_key",)]
        ordering = ["job_key"]
        verbose_name = "Scheduled Job"
        verbose_name_plural = "Scheduled Jobs"

    def __str__(self):
        return f"{self.job_key} ({'on' if self.enabled else 'off'})"

    # ── Registry helpers ──────────────────────────────────────────────────

    @property
    def registry_entry(self):
        return JOB_REGISTRY.get(self.job_key, {})

    @property
    def label(self):
        return self.registry_entry.get("label", self.job_key)

    @property
    def task_name(self):
        return self.registry_entry.get("task_name", "")

    @property
    def category(self):
        return self.registry_entry.get("category", "")

    # ── Crontab builder ───────────────────────────────────────────────────

    def build_crontab_kwargs(self):
        """
        Returns kwargs suitable for CrontabSchedule.objects.get_or_create(**kwargs).

        Mapping:
          frequency=daily  → every day at time_of_day
          frequency=weekly → day_of_week at time_of_day
          frequency=monthly → day_of_month at time_of_day
          day_of_week set (no frequency) → weekly on that day
          day_of_month set (no frequency) → monthly on that day
          otherwise → daily at time_of_day
        """
        hour, minute = self._parse_time()

        # Monthly
        if self.frequency == Frequency.MONTHLY or self.day_of_month:
            dom = self.day_of_month or 1
            return {
                "minute": str(minute),
                "hour":   str(hour),
                "day_of_month": str(dom),
                "day_of_week":  "*",
                "month_of_year": "*",
            }

        # Weekly
        if self.frequency == Frequency.WEEKLY or self.day_of_week:
            dow = self._day_of_week_index()
            return {
                "minute": str(minute),
                "hour":   str(hour),
                "day_of_month": "*",
                "day_of_week":  str(dow),
                "month_of_year": "*",
            }

        # Daily (default)
        return {
            "minute": str(minute),
            "hour":   str(hour),
            "day_of_month": "*",
            "day_of_week":  "*",
            "month_of_year": "*",
        }

    def _parse_time(self):
        """Parse 'HH:MM' → (int hour, int minute)."""
        try:
            h, m = self.time_of_day.split(":")
            return int(h), int(m)
        except Exception:
            return 8, 0

    def _day_of_week_index(self):
        """
        Celery crontab uses 0=Sunday, 1=Monday … 6=Saturday.
        Our DayOfWeek stores English names.
        """
        mapping = {
            "sunday": 0, "monday": 1, "tuesday": 2,
            "wednesday": 3, "thursday": 4, "friday": 5, "saturday": 6,
        }
        return mapping.get((self.day_of_week or "monday").lower(), 1)

    # ── Celery Beat sync ──────────────────────────────────────────────────

    def sync_to_celery(self, tenant_schema: str):
        """
        Create or update the corresponding PeriodicTask in django-celery-beat.

        Must be called from the PUBLIC schema context since PeriodicTask
        lives in the public schema.

        IMPORTANT — queue flood guard:
        This is the *only* place in the codebase that creates/updates per-tenant
        PeriodicTask rows.  Direct calls to PeriodicTask.objects.create() anywhere
        else are forbidden.  The naming scheme "{schema}:{job_key}" is deterministic
        so update_or_create never accumulates duplicates for the same tenant+job pair.

        We also:
          1. Validate that the resulting crontab will not run more than once per hour
             (minute="*" with no hour constraint would fire every minute = queue flood).
          2. Disable any orphaned PeriodicTask rows for this tenant+task combo that
             may have been created under a previous naming scheme.
        """
        import json
        import logging
        from django_celery_beat.models import CrontabSchedule, PeriodicTask
        from django_tenants.utils import schema_context

        log = logging.getLogger("automations.scheduled_job.sync")

        # ── 1. Build and validate the crontab ─────────────────────────────────
        crontab_kwargs = self.build_crontab_kwargs()

        # Guard: if minute is "*" the task fires every minute — refuse to create.
        # All normal HH:MM time_of_day values produce a specific integer minute,
        # so this only trips if someone manually crafts a bad crontab.
        if str(crontab_kwargs.get("minute", "0")) == "*":
            log.error(
                "[ScheduledJob] Refusing to sync '%s' for tenant '%s' — "
                "crontab minute='*' would run every minute and flood the queue.",
                self.job_key, tenant_schema,
            )
            return

        crontab = CrontabSchedule.objects.filter(**crontab_kwargs).first()
        if crontab is None:
            crontab = CrontabSchedule.objects.create(**crontab_kwargs)

        # ── 2. Disable orphaned PeriodicTask rows for this tenant+task ─────────
        # Any row that matches (task_name + tenant_schema substring) but has a
        # different name than our canonical one is an orphan from a prior naming
        # scheme and should be disabled to stop ghost fires.
        canonical_name = self._periodic_task_name(tenant_schema)
        if self.task_name:
            orphans = PeriodicTask.objects.filter(
                task=self.task_name,
                kwargs__contains=f'"tenant_schema": "{tenant_schema}"',
                enabled=True,
            ).exclude(name=canonical_name)
            orphan_count = orphans.count()
            if orphan_count:
                orphans.update(enabled=False)
                log.warning(
                    "[ScheduledJob] Disabled %s orphaned PeriodicTask row(s) for "
                    "task='%s' tenant='%s'.",
                    orphan_count, self.task_name, tenant_schema,
                )

        # ── 3. Upsert the canonical PeriodicTask ───────────────────────────────
        task_kwargs = {
            "tenant_schema": tenant_schema,
            "job_key": self.job_key,
        }
        if self.days_before_due is not None:
            task_kwargs["days_before_due"] = self.days_before_due

        PeriodicTask.objects.update_or_create(
            name=canonical_name,
            defaults={
                "task":    self.task_name,
                "crontab": crontab,
                "enabled": self.enabled,
                "kwargs":  json.dumps(task_kwargs),
                "description": f"{self.label} — tenant: {tenant_schema}",
                "one_off": False,
            },
        )

        # celery_task_id lives on ScheduledJob which is a TENANT table.
        # We are currently inside schema_context("public") (called from the signal),
        # so we must switch back to the tenant schema for this write.
        with schema_context(tenant_schema):
            ScheduledJob.objects.filter(pk=self.pk).update(celery_task_id=canonical_name)

    def delete_from_celery(self, tenant_schema: str):
        """
        Disable (not delete) the PeriodicTask when this job is removed.
        We disable rather than delete so history is preserved in Beat admin.
        """
        from django_celery_beat.models import PeriodicTask
        name = self._periodic_task_name(tenant_schema)
        PeriodicTask.objects.filter(name=name).update(enabled=False)

    def _periodic_task_name(self, tenant_schema: str) -> str:
        """Unique identifier for this job's PeriodicTask row."""
        return f"{tenant_schema}:{self.job_key}"