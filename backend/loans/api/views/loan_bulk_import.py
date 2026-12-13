import logging

from django.http import Http404, HttpResponse
from rest_framework import status
from rest_framework.parsers import MultiPartParser
from rest_framework.response import Response
from rest_framework.views import APIView

from lendpoint.common.permissions.base import IsAuthenticated, HasTenantProfile
from loans.services.loan_bulk_import import (
    KINDS, BulkImportFileError, LoanBulkImportService, build_template,
)
from tenant_accounts.permissions.base import can

logger = logging.getLogger("loans.bulk_import")

MAX_UPLOAD_BYTES = 10 * 1024 * 1024


def _check_kind(kind):
    if kind not in KINDS:
        raise Http404


class LoanBulkImportTemplateView(APIView):
    """GET /api/v1/loans/bulk-import/<kind>/template/ — blank .xlsx for loans | schedules | repayments."""
    permission_classes = [IsAuthenticated, HasTenantProfile, can("loans", "import")]

    def get(self, request, kind):
        _check_kind(kind)
        response = HttpResponse(
            build_template(kind),
            content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )
        response["Content-Disposition"] = f'attachment; filename="{kind}-import-template.xlsx"'
        return response


class LoanBulkImportView(APIView):
    """
    POST /api/v1/loans/bulk-import/<kind>/   (multipart)
      file             .csv or .xlsx
      dry_run          true (default) = preview only, false = import valid rows
      date_order       dmy (default) | mdy — how to read ambiguous dates like 03/04/2026
      default_product  loan product id for rows whose product is blank / unknown (loans only)

    Business admins only: this writes loans and ledger entries in bulk.
    """
    permission_classes = [IsAuthenticated, HasTenantProfile, can("loans", "import")]
    parser_classes = [MultiPartParser]

    def post(self, request, kind):
        _check_kind(kind)
        upload = request.FILES.get("file")
        if upload is None:
            return Response({"success": False, "message": "Choose a file to upload."},
                            status=status.HTTP_400_BAD_REQUEST)
        if upload.size > MAX_UPLOAD_BYTES:
            return Response({"success": False, "message": "File is too large (max 10 MB)."},
                            status=status.HTTP_400_BAD_REQUEST)

        dry_run = str(request.data.get("dry_run", "true")).lower() not in ("false", "0", "no")
        default_product = request.data.get("default_product") or None
        service = LoanBulkImportService(
            request,
            date_order=request.data.get("date_order", "dmy"),
            default_product_id=int(default_product) if str(default_product or "").isdigit() else None,
        )
        from tenantaudit.activity import log_event, suppressed
        try:
            # One summary line on the Activity Log, not one per imported row.
            with suppressed():
                result = service.run(upload, kind, dry_run=dry_run)
        except BulkImportFileError as exc:
            return Response({"success": False, "message": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        if not dry_run and result["summary"].get("imported"):
            log_event("loan", "import", f"Imported {result['summary']['imported']} {kind.replace('_', ' ')} "
                                        f"from {getattr(upload, 'name', 'a file')}")

        logger.info("[LoanImport] %s %s by %s: %s", kind, "preview" if dry_run else "import",
                    request.user.email, result["summary"])
        return Response({"success": True, **result})
