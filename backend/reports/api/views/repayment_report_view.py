from rest_framework.views import APIView
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from reports.api.views.utils import LoanReportPagination
from reports.api.serializers.repayment_serilaizer import (
    LoanRepaymentReportSerializer
)
from reports.services.repayment_service import (
    LoanRepaymentReportService
)
from tenant_accounts.permissions.base import CanExportReport, can


class LoanRepaymentReportView(APIView):
    permission_classes = [IsAuthenticated, can("reports", "collections"), CanExportReport]

    def get(self, request):
        # Permission check
        if not request.user.has_perm("finance.view_repayment_reports"):
            return Response(
                {"detail": "Not authorized to view repayment reports"},
                status=403
            )

        filters = request.query_params
        tenant_user = getattr(request.user, "tenant_profile", None)

        queryset = LoanRepaymentReportService.get_queryset(filters, tenant_user)
        summary = LoanRepaymentReportService.get_summary(queryset)

        paginator = LoanReportPagination()
        page = paginator.paginate_queryset(queryset, request)

        serializer = LoanRepaymentReportSerializer(page, many=True)

        return paginator.get_paginated_response({
            "summary": summary,
            "results": serializer.data
        })
