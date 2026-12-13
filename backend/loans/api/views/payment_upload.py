import logging

from django.http import HttpResponse
from rest_framework import status
from rest_framework.parsers import MultiPartParser
from rest_framework.response import Response
from rest_framework.views import APIView

from lendpoint.common.permissions.base import IsAuthenticated, HasTenantProfile
from loans.services.loan_bulk_import import BulkImportFileError
from loans.services.payment_upload import PaymentUploadService, build_payments_template
from tenant_accounts.permissions.base import can

logger = logging.getLogger("loans.payment_upload")

MAX_UPLOAD_BYTES = 10 * 1024 * 1024


class PaymentUploadTemplateView(APIView):
    """GET /api/v1/loans/payment-upload/template/ — blank .xlsx."""
    permission_classes = [IsAuthenticated, HasTenantProfile, can("loans", "repay")]

    def get(self, request):
        response = HttpResponse(
            build_payments_template(),
            content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )
        response["Content-Disposition"] = 'attachment; filename="payments-upload-template.xlsx"'
        return response


class PaymentUploadView(APIView):
    """
    POST /api/v1/loans/payment-upload/   (multipart)
      file            .csv or .xlsx — our template, an M-Pesa paybill statement or a bank export
      dry_run         true (default) = preview only, false = post the valid rows
      date_order      dmy (default) | mdy
      default_method  mpesa (default) | bank | cash — for rows without a Method column
    """
    permission_classes = [IsAuthenticated, HasTenantProfile, can("loans", "repay")]
    parser_classes = [MultiPartParser]

    def post(self, request):
        upload = request.FILES.get("file")
        if upload is None:
            return Response({"success": False, "message": "Choose a file to upload."},
                            status=status.HTTP_400_BAD_REQUEST)
        if upload.size > MAX_UPLOAD_BYTES:
            return Response({"success": False, "message": "File is too large (max 10 MB)."},
                            status=status.HTTP_400_BAD_REQUEST)

        dry_run = str(request.data.get("dry_run", "true")).lower() not in ("false", "0", "no")
        service = PaymentUploadService(
            request,
            date_order=request.data.get("date_order", "dmy"),
            default_method=request.data.get("default_method", "mpesa"),
        )
        from tenantaudit.activity import log_event, suppressed
        try:
            with suppressed():
                result = service.run(upload, dry_run=dry_run)
        except BulkImportFileError as exc:
            return Response({"success": False, "message": str(exc)}, status=status.HTTP_400_BAD_REQUEST)

        imported = result["summary"].get("imported")
        if not dry_run and imported:
            log_event("loan", "import", f"Posted {imported} uploaded payments "
                                        f"from {getattr(upload, 'name', 'a file')}")
        logger.info("[PaymentUpload] %s by %s: %s", "preview" if dry_run else "post",
                    request.user.email, result["summary"])
        return Response({"success": True, **result})
