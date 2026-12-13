import logging

from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework.permissions import IsAuthenticated

from automations.models.scheduled_job import ScheduledJob
from automations.utils.job_registry import JOB_REGISTRY
from automations.api.serializers.scheduled_job_serializer import (
    ScheduledJobReadSerializer,
    ScheduledJobWriteSerializer,
    BulkScheduledJobWriteSerializer,
)

logger = logging.getLogger("automations.views")


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _bootstrap_jobs():
    """
    Lazy-create ScheduledJob rows for any registry key missing from this tenant.
    Called on every GET — safe to call repeatedly (get_or_create is idempotent).
    Newly created rows are individually saved so post_save → sync_to_celery fires.
    """
    existing = set(ScheduledJob.objects.values_list("job_key", flat=True))
    new_keys = [k for k in JOB_REGISTRY if k not in existing]

    for key in new_keys:
        cfg = JOB_REGISTRY[key]
        try:
            job, created = ScheduledJob.objects.get_or_create(
                job_key=key,
                defaults={
                    "enabled":         cfg.get("default_enabled", True),
                    "time_of_day":     cfg.get("default_time_of_day", "08:00"),
                    "day_of_week":     cfg.get("default_day_of_week"),
                    "day_of_month":    cfg.get("default_day_of_month"),
                    "frequency":       cfg.get("default_frequency"),
                    "days_before_due": cfg.get("default_days_before_due"),
                },
            )
            if created:
                # post_save signal fires on .save() — bulk_create skips signals
                job.save()
                logger.info("Bootstrapped new ScheduledJob: %s", key)
        except Exception as exc:
            logger.warning("Failed to bootstrap job '%s': %s", key, exc)


# ---------------------------------------------------------------------------
# GET  /schedules/
# ---------------------------------------------------------------------------

class ScheduledJobListView(APIView):
    """
    GET /automations/schedules/
    Returns all predefined jobs for the current tenant.
    Auto-creates missing rows from registry on first call.
    """
    permission_classes = [IsAuthenticated]

    def get(self, request):
        _bootstrap_jobs()
        # Only ever return jobs still defined in JOB_REGISTRY — a key removed
        # from the registry (e.g. a retired automation) may still have a
        # leftover row for tenants that had it enabled before removal.
        jobs = ScheduledJob.objects.filter(job_key__in=JOB_REGISTRY.keys()).order_by("job_key")
        return Response(ScheduledJobReadSerializer(jobs, many=True).data)


# ---------------------------------------------------------------------------
# PATCH /schedules/<job_key>/
# ---------------------------------------------------------------------------

class ScheduledJobDetailView(APIView):
    """
    PATCH /automations/schedules/<job_key>/
    Update a single job's timing/enabled state.
    post_save signal fires automatically → syncs to Celery Beat.
    """
    permission_classes = [IsAuthenticated]

    def patch(self, request, job_key: str):
        if job_key not in JOB_REGISTRY:
            return Response(
                {"detail": f"Unknown job_key '{job_key}'."},
                status=status.HTTP_404_NOT_FOUND,
            )

        try:
            job = ScheduledJob.objects.get(job_key=job_key)
        except ScheduledJob.DoesNotExist:
            return Response(
                {"detail": f"Job '{job_key}' not found. Call GET /schedules/ first to bootstrap."},
                status=status.HTTP_404_NOT_FOUND,
            )

        serializer = ScheduledJobWriteSerializer(data={**request.data, "job_key": job_key})
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        validated = serializer.validated_data
        validated.pop("job_key", None)

        for field, value in validated.items():
            setattr(job, field, value)

        job.save()  # → post_save → sync_to_celery()

        logger.info("ScheduledJob '%s' updated by %s", job_key, request.user)

        return Response(ScheduledJobReadSerializer(job).data, status=status.HTTP_200_OK)


# ---------------------------------------------------------------------------
# POST /schedules/bulk/
# ---------------------------------------------------------------------------

class ScheduledJobBulkUpdateView(APIView):
    """
    POST /automations/schedules/bulk/

    Body:
        { "jobs": [ { "job_key": "loan_reminder", "enabled": true, "time_of_day": "08:00" } ] }

    Updates all provided jobs atomically (each save triggers Beat sync).
    Returns full updated list + any per-job errors.
    """
    permission_classes = [IsAuthenticated]

    def post(self, request):
        serializer = BulkScheduledJobWriteSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        updated = []
        errors  = []

        for item in serializer.validated_data["jobs"]:
            job_key = item.pop("job_key")
            try:
                job = ScheduledJob.objects.get(job_key=job_key)
            except ScheduledJob.DoesNotExist:
                errors.append({"job_key": job_key, "error": "Not found — call GET /schedules/ first."})
                continue

            for field, value in item.items():
                setattr(job, field, value)

            job.save()  # → post_save → sync_to_celery()
            updated.append(job)

            logger.info("Bulk: '%s' updated by %s", job_key, request.user)

        response = {"updated": ScheduledJobReadSerializer(updated, many=True).data}
        if errors:
            response["errors"] = errors

        http_status = status.HTTP_207_MULTI_STATUS if errors else status.HTTP_200_OK
        return Response(response, status=http_status)