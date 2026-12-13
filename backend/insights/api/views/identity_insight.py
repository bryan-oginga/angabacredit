import logging

from rest_framework.parsers import MultiPartParser
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework import status

from lendpoint.common.permissions.base import IsAuthenticated, requires_feature
from insights.services.claude_service import ClaudeService
from insights.models import IdentityAnalysis
from tenant_accounts.permissions.base import can

logger = logging.getLogger("insights.identity")

_ALLOWED_TYPES = {"application/pdf", "image/jpeg", "image/jpg", "image/png"}
_MAX_SIZE      = 10 * 1024 * 1024  # 10 MB


class IdentityInsightView(APIView):
    """
    POST /api/v1/insights/identity/

    Accepts a multipart upload with:
      - document  (required) — JPG/PNG/PDF of a government identity document
      - member_id (optional) — link result to a tenant member record

    Claude Vision analyses the image for:
      - Digital tampering / pixel manipulation
      - Security feature presence (watermark, hologram, microtext)
      - Document type and date extraction
      - Overall authenticity score 0-100
    """
    permission_classes = [IsAuthenticated, can("insights", "view"), requires_feature("ai_insights")]
    parser_classes     = [MultiPartParser]

    def post(self, request):
        document  = request.FILES.get("document")
        member_id = request.data.get("member_id")

        # ── Validation ───────────────────────────────────────────────
        if not document:
            return Response({"error": "No document uploaded."}, status=400)

        if document.content_type not in _ALLOWED_TYPES:
            return Response(
                {"error": f"Unsupported file type '{document.content_type}'. "
                          "Upload a JPG, PNG, or PDF."},
                status=400,
            )

        if document.size > _MAX_SIZE:
            return Response({"error": "File is too large. Maximum size is 10 MB."}, status=400)

        file_bytes = document.read()

        # ── Claude Vision analysis ────────────────────────────────────
        try:
            claude = ClaudeService()
            result = claude.analyze_identity_document(file_bytes, document.content_type)
        except RuntimeError as exc:
            return Response({"error": str(exc)}, status=503)
        except Exception as exc:
            logger.exception("Claude identity analysis failed")
            return Response(
                {"error": "AI analysis failed. Please try again."},
                status=500,
            )

        # ── Persist for audit trail ───────────────────────────────────
        try:
            analysis = IdentityAnalysis.objects.create(
                member_id         = member_id,
                is_tampered       = result.get("isTampered"),
                authenticity_score= result.get("authenticityScore"),
                ai_result         = result,
            )
            result["analysis_id"] = analysis.id
        except Exception:
            logger.warning("Could not persist IdentityAnalysis record", exc_info=True)

        return Response(result, status=status.HTTP_200_OK)
