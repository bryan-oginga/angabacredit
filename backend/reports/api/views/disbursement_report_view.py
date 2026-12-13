from rest_framework.views import APIView
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from reports.api.views.utils import LoanReportPagination
from reports.api.serializers.disbursement_serializer import (LoanDisbursementReportSerializer)
from reports.services.disbursement_service import (LoanDisbursementReportService)
from tenant_accounts.permissions.base import CanExportReport, can

class LoanDisbursementReportView(APIView):
    permission_classes = [IsAuthenticated, can("reports", "disbursements"), CanExportReport]

    def get(self, request):
        # Permission check
        if not request.user.has_perm("finance.view_disbursement_reports"):
            return Response(
                {"detail": "Not authorized to view disbursement reports"},
                status=403
            )

        filters = request.query_params
        tenant_user = getattr(request.user, "tenant_profile", None)

        queryset = LoanDisbursementReportService.get_queryset(filters, tenant_user)
        summary = LoanDisbursementReportService.get_summary(queryset)

        paginator = LoanReportPagination()
        page = paginator.paginate_queryset(queryset, request)

        serializer = LoanDisbursementReportSerializer(page, many=True)

        return paginator.get_paginated_response({
            "summary": summary,
            "results": serializer.data
        })
