import logging

from celery.result import AsyncResult
from rest_framework.response import Response
from rest_framework.views import APIView

from lendpoint.common.permissions.base import IsAuthenticated, requires_feature
from insights.models import FinancialAnalysis
from tenant_accounts.permissions.base import can

logger = logging.getLogger("insights.poll")

# States where the worker process is gone and will never update the DB row
# itself (e.g. OOM-killed mid-task — SIGKILL skips the except block in
# analyse_statement entirely). Without this check the row stays "processing"
# forever and the frontend spins indefinitely.
_DEAD_TASK_STATES = {"FAILURE", "REVOKED"}


class FinancialInsightPollView(APIView):
    permission_classes = [IsAuthenticated, can("insights", "view"), requires_feature("ai_insights")]

    def get(self, request, task_id):
        try:
            analysis = FinancialAnalysis.objects.get(task_id=task_id)
        except FinancialAnalysis.DoesNotExist:
            # Task was queued but the worker hasn't created the DB record yet.
            # Tell the frontend to keep polling.
            return Response({"status": "processing"}, status=202)

        ai_result   = analysis.ai_result or {}
        task_status = ai_result.get("status", "processing")

        if task_status == "complete":
            return Response(ai_result, status=200)

        if task_status == "error":
            return Response(
                {"status": "error", "error": ai_result.get("error", "Analysis failed.")},
                status=422,
            )

        # DB row still says "processing" — confirm the worker is actually
        # still alive before telling the frontend to keep polling.
        celery_state = AsyncResult(task_id).state
        if celery_state in _DEAD_TASK_STATES:
            logger.warning(
                "[FinancialInsight] task_id=%s reported %s by Celery but DB row "
                "still 'processing' — worker likely died mid-task (e.g. OOM kill).",
                task_id, celery_state,
            )
            return Response(
                {
                    "status": "error",
                    # Not "too large": the frontend reads that as the upload size limit.
                    "error": "Analysis could not be completed — the statement took too long "
                             "to read. Please try again, or upload a shorter statement period.",
                },
                status=422,
            )

        # Still running
        return Response({"status": "processing"}, status=202)