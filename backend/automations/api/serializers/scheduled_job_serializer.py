"""
notifications/api/serializers/scheduled_job_serializer.py
"""

from rest_framework import serializers
from django_celery_beat.models import PeriodicTask
from django_tenants.utils import schema_context

from automations.models import ScheduledJob
from automations.utils.job_registry import JOB_REGISTRY, Frequency, DayOfWeek


# ---------------------------------------------------------------------------
# Read serializer
# ---------------------------------------------------------------------------

class ScheduledJobReadSerializer(serializers.ModelSerializer):
    label       = serializers.SerializerMethodField()
    description = serializers.SerializerMethodField()
    category    = serializers.SerializerMethodField()
    last_run_at = serializers.SerializerMethodField()

    class Meta:
        model = ScheduledJob
        fields = [
            "job_key",
            "label",
            "description",
            "category",
            "enabled",
            "time_of_day",
            "day_of_week",
            "day_of_month",
            "frequency",
            "days_before_due",
            "reminder_days_before",
            "remind_on_due_day",
            "overdue_reminders_enabled",
            "overdue_start_days",
            "overdue_every_days",
            "last_run_at",
            "updated_at",
        ]
        read_only_fields = fields

    def get_label(self, obj):
        return JOB_REGISTRY.get(obj.job_key, {}).get("label", obj.job_key)

    def get_description(self, obj):
        return JOB_REGISTRY.get(obj.job_key, {}).get("description", "")

    def get_category(self, obj):
        return JOB_REGISTRY.get(obj.job_key, {}).get("category", "")

    def get_last_run_at(self, obj):
        """
        Pull last_run_at from PeriodicTask in the public schema.
        django-celery-beat does not store next_run_at natively.
        """
        if not obj.celery_task_id:
            return None
        try:
            with schema_context("public"):
                pt = PeriodicTask.objects.filter(name=obj.celery_task_id).first()
                if pt and pt.last_run_at:
                    return pt.last_run_at.isoformat()
        except Exception:
            pass
        return None


# ---------------------------------------------------------------------------
# Write serializer  (single job)
# ---------------------------------------------------------------------------

class ScheduledJobWriteSerializer(serializers.Serializer):
    """
    Used for PATCH /schedules/<job_key>/.
    Validates timing fields and business rules per job_key.
    """
    job_key = serializers.ChoiceField(choices=list(JOB_REGISTRY.keys()))

    enabled = serializers.BooleanField(required=False)

    time_of_day = serializers.RegexField(
        r"^\d{2}:\d{2}$",
        required=False,
        error_messages={"invalid": "Use HH:MM format, e.g. 08:00"},
    )

    frequency = serializers.ChoiceField(
        choices=Frequency.choices,
        required=False,
        allow_null=True,
        allow_blank=True,
    )

    day_of_week = serializers.ChoiceField(
        choices=DayOfWeek.choices,
        required=False,
        allow_null=True,
        allow_blank=True,
    )

    day_of_month = serializers.IntegerField(
        required=False,
        allow_null=True,
        min_value=1,
        max_value=28,
    )

    days_before_due = serializers.IntegerField(
        required=False,
        allow_null=True,
        min_value=1,
        max_value=14,
    )

    # ── loan_reminder timing ──────────────────────────────────────────────
    reminder_days_before = serializers.ListField(
        child=serializers.IntegerField(min_value=1, max_value=60),
        required=False,
        allow_null=True,
        max_length=5,
    )
    remind_on_due_day         = serializers.BooleanField(required=False)
    overdue_reminders_enabled = serializers.BooleanField(required=False)
    overdue_start_days = serializers.IntegerField(required=False, min_value=1, max_value=60)
    overdue_every_days = serializers.IntegerField(required=False, min_value=1, max_value=30)

    def validate_reminder_days_before(self, value):
        return None if value is None else sorted(set(value), reverse=True)

    def validate_time_of_day(self, value):
        if value:
            try:
                h, m = value.split(":")
                if not (0 <= int(h) <= 23 and 0 <= int(m) <= 59):
                    raise ValueError
            except (ValueError, AttributeError):
                raise serializers.ValidationError("Invalid time. Use HH:MM with hours 00-23, minutes 00-59.")
        return value

    def validate(self, data):
        job_key  = data.get("job_key")
        registry = JOB_REGISTRY.get(job_key, {})

        # loan_reminder: default days_before_due if not supplied
        if job_key == "loan_reminder" and "days_before_due" not in data:
            try:
                existing = ScheduledJob.objects.get(job_key=job_key)
                if existing.days_before_due is None:
                    data["days_before_due"] = registry.get("default_days_before_due", 3)
            except ScheduledJob.DoesNotExist:
                data["days_before_due"] = registry.get("default_days_before_due", 3)

        # Reject day_of_week on monthly jobs
        frequency = data.get("frequency") or registry.get("default_frequency")
        if frequency == Frequency.MONTHLY and data.get("day_of_week"):
            raise serializers.ValidationError(
                {"day_of_week": "Monthly jobs use day_of_month, not day_of_week."}
            )

        return data


# ---------------------------------------------------------------------------
# Bulk write serializer
# ---------------------------------------------------------------------------

class BulkScheduledJobWriteSerializer(serializers.Serializer):
    """
    POST /schedules/bulk/
    { "jobs": [ { "job_key": "...", "enabled": true, "time_of_day": "08:00" }, ... ] }
    """
    jobs = ScheduledJobWriteSerializer(many=True)

    def validate_jobs(self, value):
        seen = []
        for item in value:
            key = item.get("job_key")
            if key in seen:
                raise serializers.ValidationError(f"Duplicate job_key '{key}' in payload.")
            seen.append(key)
        return value