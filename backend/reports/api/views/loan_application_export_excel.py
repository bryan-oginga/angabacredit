import openpyxl
from django.http import HttpResponse
from rest_framework.permissions import IsAuthenticated
from rest_framework.views import APIView

from reports.services.loan_application_report import (LoanApplicationReportService)
from tenant_accounts.permissions.base import can


class LoanApplicationExcelExportView(APIView):
    permission_classes = [IsAuthenticated, can("reports", "export")]

    def get(self, request):
        if not request.user.has_perm("loans.view_loan_reports"):
            return HttpResponse(status=403)

        tenant_user = getattr(request.user, "tenant_profile", None)
        queryset = LoanApplicationReportService.get_queryset(
            request.query_params, tenant_user
        )

        wb = openpyxl.Workbook()
        ws = wb.active
        ws.title = "Loan Applications"

        headers = [
            "Ref",
            "Applicant",
            "Product",
            "Principal",
            "Interest %",
            "Status",
            "Applied On",
            "Outstanding Balance",
        ]
        ws.append(headers)

        for loan in queryset:
            ws.append([
                loan.application_ref,
                loan.applicant.full_name,
                loan.loan_product.name,
                float(loan.principal_amount),
                float(loan.interest_rate or 0),
                loan.loan_status,
                loan.application_date.date(),
                float(loan.outstanding_balance),
            ])

        response = HttpResponse(
            content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        )
        response["Content-Disposition"] = (
            "attachment; filename=loan_applications_report.xlsx"
        )

        wb.save(response)
        return response
