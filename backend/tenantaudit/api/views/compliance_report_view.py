from django.http import HttpResponse
from rest_framework.views import APIView

from lendpoint.common.permissions.base import IsAuthenticated, HasTenantProfile
from loans.api.views.loan_reports import _parse_dates
from tenant_accounts.permissions.base import can


class ComplianceReportView(APIView):
    """
    GET /api/v1/audits/compliance-report/?start_date=&end_date=
    → PDF System Audit & Compliance Report for the period (default: this month).
    """
    permission_classes = [IsAuthenticated, HasTenantProfile, can("tenantaudit", "view")]

    def get(self, request):
        from tenantaudit.activity import log_event
        from tenantaudit.services.compliance_report import build_compliance_report

        start, end = _parse_dates(request)
        if start > end:
            start, end = end, start
        pdf = build_compliance_report(request, start, end)
        log_event("export", "export", f"Downloaded System Audit & Compliance Report ({start:%d %b %Y} to {end:%d %b %Y})")

        response = HttpResponse(pdf, content_type="application/pdf")
        response["Content-Disposition"] = (
            f'attachment; filename="system-audit-report-{start:%Y%m%d}-{end:%Y%m%d}.pdf"'
        )
        return response
