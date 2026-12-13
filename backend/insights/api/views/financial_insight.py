import logging

from rest_framework.parsers import MultiPartParser
from rest_framework.response import Response
from rest_framework.views import APIView

from lendpoint.common.permissions.base import IsAuthenticated, requires_feature
from insights.tasks.analyse_statement import analyse_statement
from tenant_accounts.permissions.base import can

logger = logging.getLogger("insights.financial")

_ALLOWED_TYPES = {"application/pdf", "image/jpeg", "image/jpg", "image/png"}
_MAX_SIZE      = 20 * 1024 * 1024  # 20 MB


class FinancialInsightView(APIView):
    permission_classes = [IsAuthenticated, can("insights", "view"), requires_feature("ai_insights")]
    parser_classes     = [MultiPartParser]

    def post(self, request):
        document  = request.FILES.get("document")
        password  = request.data.get("password", "")
        member_id = request.data.get("member_id")

        if not document:
            return Response({"error": "No document uploaded."}, status=400)
        if document.content_type not in _ALLOWED_TYPES:
            return Response({"error": "Unsupported file type. Upload a PDF, JPG, or PNG."}, status=400)
        if document.size > _MAX_SIZE:
            return Response({"error": "File is too large. Maximum size is 20 MB."}, status=400)

        file_bytes = document.read()

        # Validate password BEFORE queueing so the user gets instant feedback.
        # No point queuing a task that will immediately fail with wrong password.
        if document.content_type == "application/pdf":
            try:
                from insights.services.mpesa_parser_service import MpesaParserService
                MpesaParserService.precheck(file_bytes, password or None)
            except ValueError as exc:
                msg = str(exc)
                if msg.startswith("requires_password:"):
                    return Response(
                        {"error": msg.split(":", 1)[1].strip(), "requires_password": True},
                        status=422,
                    )
                if msg.startswith("incorrect_password:"):
                    return Response(
                        {"error": msg.split(":", 1)[1].strip(), "incorrect_password": True},
                        status=422,
                    )
                if msg.startswith("summary_statement:"):
                    return Response(
                        {"error": msg.split(":", 1)[1].strip(), "summary_statement": True},
                        status=422,
                    )

        tenant_schema = request.tenant.schema_name

        task = analyse_statement.delay(
            file_bytes_hex=file_bytes.hex(),
            content_type=document.content_type,
            password=password or None,
            member_id=str(member_id) if member_id else None,
            tenant_schema=tenant_schema,
        )

        logger.info(
            "[FinancialInsight] Queued: task_id=%s tenant=%s size=%s",
            task.id, tenant_schema, document.size,
        )

        # Return 202 Accepted — processing has started but is not done.
        # Frontend polls /financial/poll/{task_id}/ until status == "complete".
        return Response({"task_id": task.id, "status": "processing"}, status=202)