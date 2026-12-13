from rest_framework.views import APIView
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.pagination import PageNumberPagination

from reports.api.serializers.application_serializer import (LoanApplicationReportSerializer)
from reports.services.loan_application_report import (LoanApplicationReportService)
from tenant_accounts.permissions.base import CanExportReport, can


class LoanApplicationReportPagination(PageNumberPagination):
    page_size = 20
    page_size_query_param = "page_size"
    max_page_size = 100


class LoanApplicationReportView(APIView):
    permission_classes = [IsAuthenticated, can("reports", ("loan_book", "borrowers")), CanExportReport]

    def get(self, request):
        # Permission check (model-level)
        if not request.user.has_perm("loans.view_loan_reports"):
            return Response(
                {"detail": "Not authorized to view loan reports"},
                status=403
            )

        filters = request.query_params
        tenant_user = getattr(request.user, "tenant_profile", None)

        queryset = LoanApplicationReportService.get_queryset(filters, tenant_user)
        summary = LoanApplicationReportService.get_summary(queryset)

        paginator = LoanApplicationReportPagination()
        page = paginator.paginate_queryset(queryset, request)

        serializer = LoanApplicationReportSerializer(page, many=True)

        return paginator.get_paginated_response({
            "summary": summary,
            "results": serializer.data
        })
