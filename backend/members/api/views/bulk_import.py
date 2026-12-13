import logging

from django.http import HttpResponse
from rest_framework import status
from rest_framework.parsers import MultiPartParser
from rest_framework.response import Response
from rest_framework.views import APIView

from lendpoint.common.permissions.base import IsAuthenticated, HasTenantProfile
from tenant_accounts.permissions.members import CanAddMember
from members.services.member_bulk_import import (
    BulkImportFileError, MemberBulkImportService, build_template,
)

logger = logging.getLogger("members")

MAX_UPLOAD_BYTES = 5 * 1024 * 1024


class MemberBulkImportTemplateView(APIView):
    """GET /api/v1/members/bulk-import/template/ — the blank .xlsx template."""
    permission_classes = [IsAuthenticated, HasTenantProfile, CanAddMember]

    def get(self, request):
        response = HttpResponse(
            build_template(),
            content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )
        response["Content-Disposition"] = 'attachment; filename="member-bulk-upload-template.xlsx"'
        return response


class MemberBulkImportView(APIView):
    """
    POST /api/v1/members/bulk-import/   (multipart: file, dry_run=true|false)

    dry_run=true (default) validates every row and saves nothing — the
    preview. dry_run=false imports the valid rows and reports the rest.
    """
    permission_classes = [IsAuthenticated, HasTenantProfile, CanAddMember]
    parser_classes = [MultiPartParser]

    def post(self, request):
        upload = request.FILES.get("file")
        if upload is None:
            return Response({"success": False, "message": "Choose the filled-in template to upload."},
                            status=status.HTTP_400_BAD_REQUEST)
        if upload.size > MAX_UPLOAD_BYTES:
            return Response({"success": False, "message": "File is too large (max 5 MB)."},
                            status=status.HTTP_400_BAD_REQUEST)

        dry_run = str(request.data.get("dry_run", "true")).lower() not in ("false", "0", "no")
        from tenantaudit.activity import log_event, suppressed
        try:
            # One summary line on the Activity Log, not one per imported client.
            with suppressed():
                result = MemberBulkImportService(request).run(upload, dry_run=dry_run)
        except BulkImportFileError as exc:
            return Response({"success": False, "message": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        if not dry_run and result["summary"].get("imported"):
            log_event("client", "import", f"Imported {result['summary']['imported']} clients from "
                                          f"{getattr(upload, 'name', 'a spreadsheet')}")

        logger.info("[BulkImport] %s by %s: %s", "preview" if dry_run else "import",
                    request.user.email, result["summary"])
        return Response({"success": True, **result})
