from django.db.models import Sum, Count, Q
from django.shortcuts import get_object_or_404
from rest_framework import generics
from rest_framework.response import Response
from rest_framework.pagination import PageNumberPagination

from staff.models.staff import Staff
from loans.models.loan_application import LoanApplication
from lendpoint.common.permissions.base import IsAuthenticated, HasTenantProfile
from tenant_accounts.permissions.base import can
from settings.utils import tenant_localdate
from staff.services.collection_performance import (
    build_performance_summary, get_officer_monthly_trend, parse_month_param,
)


class _AssignedLoansPagination(PageNumberPagination):
    page_size = 20
    page_size_query_param = "page_size"
    max_page_size = 100


class StaffPerformanceView(generics.ListAPIView):
    """
    GET /api/v1/staff/<id>/performance/

    Everything a business admin needs to follow up after assigning loans to
    a staff member: aggregate stats (how many, how much, how many overdue)
    plus the actual list of loans currently/previously assigned to them —
    there was previously no way to see this after the initial assignment,
    only the single "assign officer" action on the loan itself.
    """
    permission_classes = [IsAuthenticated, HasTenantProfile, can("targets", "view")]
    pagination_class = _AssignedLoansPagination

    def get_staff(self):
        return get_object_or_404(Staff, id=self.kwargs["id"])

    def get_queryset(self):
        staff = self.get_staff()
        return (
            LoanApplication.objects.filter(assigned_officer=staff.tenant_user)
            .select_related("applicant")
            .order_by("-application_date")
        )

    def list(self, request, *args, **kwargs):
        staff = self.get_staff()
        queryset = self.get_queryset()

        stats = queryset.aggregate(
            total_assigned=Count("id"),
            active=Count("id", filter=Q(loan_status__in=LoanApplication.ACTIVE_STATUSES)),
            disbursed=Count("id", filter=Q(loan_status=LoanApplication.LoanStatus.DISBURSED)),
            closed=Count("id", filter=Q(loan_status=LoanApplication.LoanStatus.CLOSED)),
            rejected=Count("id", filter=Q(loan_status=LoanApplication.LoanStatus.REJECTED)),
            overdue=Count("id", filter=Q(is_overdue=True)),
            total_principal=Sum("principal_amount"),
            total_outstanding=Sum("outstanding_balance"),
        )
        for key in ("total_principal", "total_outstanding"):
            stats[key] = stats[key] or 0

        page = self.paginate_queryset(queryset)
        loans = [
            {
                "id": loan.id,
                "application_ref": loan.application_ref,
                "applicant_id": loan.applicant_id,
                "applicant_name": loan.applicant.full_name if loan.applicant else None,
                "principal_amount": loan.principal_amount,
                "outstanding_balance": loan.outstanding_balance,
                "loan_status": loan.loan_status,
                "is_overdue": loan.is_overdue,
                "application_date": loan.application_date,
                "due_date": loan.due_date,
            }
            for loan in (page if page is not None else queryset)
        ]

        response_data = {
            "staff_id": staff.id,
            "tenant_user_id": staff.tenant_user_id,
            "employee_id": staff.employee_id,
            "full_name": staff.tenant_user.full_name,
            "role": staff.tenant_user.role,
            "role_display": staff.tenant_user.get_role_display(),
            "stats": stats,
            "loans": loans,
        }

        # Collection target/rate — any staff member can be given a target
        # (whose loans count as theirs: collection_performance.staff_loans_q).
        if staff.tenant_user.role != "member":
            month_date = parse_month_param(request.query_params.get("month"), tenant_localdate())
            perf = build_performance_summary(staff.tenant_user, month_date)
            perf["trend"] = get_officer_monthly_trend(staff.tenant_user, months=6)
            response_data["collection_performance"] = perf

        if page is not None:
            paginated = self.get_paginated_response(loans)
            response_data["loans"] = paginated.data["results"]
            response_data["count"] = paginated.data["count"]
            response_data["next"] = paginated.data["next"]
            response_data["previous"] = paginated.data["previous"]

        return Response(response_data)
