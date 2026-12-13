# staff/api/views/my_performance.py
from decimal import Decimal

from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status

from lendpoint.common.permissions.base import IsAuthenticated, HasTenantProfile
from settings.utils import tenant_localdate
from staff.services.collection_performance import (
    build_performance_summary,
    get_daily_collections,
    get_officer_monthly_trend,
    parse_month_param,
    weekly_from_daily,
)


class MyPerformanceView(APIView):
    """
    GET /api/v1/staff/my-performance/?month=YYYY-MM

    Self-service performance report for the logged-in loan officer — their
    own target/collected/collection-rate for the month, a day-by-day
    collections breakdown (and weekly roll-up), loan stats, their assigned
    loans and the clients they manage. No month
    param = current tenant-local month.
    """
    permission_classes = [IsAuthenticated, HasTenantProfile]

    def get(self, request):
        tenant_user = getattr(request.user, "tenant_profile", None)
        if tenant_user is None or tenant_user.role == "member":
            return Response(
                {"detail": "Performance tracking is only available for staff."},
                status=status.HTTP_403_FORBIDDEN,
            )

        month_date = parse_month_param(request.query_params.get("month"), tenant_localdate())
        summary = build_performance_summary(tenant_user, month_date)
        daily = get_daily_collections(tenant_user, month_date)
        summary["daily_collections"] = daily
        summary["weekly_breakdown"] = weekly_from_daily(daily, month_date)
        # Trend is anchored to the real current month, not whatever month is
        # being browsed — a stable "last 6 months" reference view.
        summary["trend"] = get_officer_monthly_trend(tenant_user, months=6)

        from django.db.models import Count, Q, Sum
        from loans.models.loan_application import LoanApplication
        from members.models.member import Member

        from staff.services.collection_performance import staff_loans_q
        assigned = LoanApplication.objects.filter(staff_loans_q(tenant_user))

        # Same aggregate the admin sees on Staff → Performance, so the tiles match.
        stats = assigned.aggregate(
            total_assigned=Count("id"),
            active=Count("id", filter=Q(loan_status__in=LoanApplication.ACTIVE_STATUSES)),
            overdue=Count("id", filter=Q(is_overdue=True)),
            total_principal=Sum("principal_amount"),
            total_outstanding=Sum("outstanding_balance"),
        )
        for key in ("total_principal", "total_outstanding"):
            stats[key] = stats[key] or 0
        summary["stats"] = stats

        loans = assigned.select_related("applicant").order_by("-application_date")[:100]
        summary["loans"] = [
            {
                "id": loan.id,
                "application_ref": loan.application_ref,
                "applicant_name": loan.applicant.full_name if loan.applicant else None,
                "principal_amount": loan.principal_amount,
                "outstanding_balance": loan.outstanding_balance,
                "loan_status": loan.loan_status,
                "is_overdue": loan.is_overdue,
                "application_date": loan.application_date,
                "due_date": loan.due_date,
            }
            for loan in loans
        ]

        # Clients this officer is account manager for — only their own.
        clients_qs = (
            Member.objects.filter(account_manager=tenant_user)
            .select_related("tenant_user__branch")
            .order_by("-created_at")
        )
        summary["clients_count"] = clients_qs.count()
        summary["clients"] = [
            {
                "id": m.id,
                "full_name": m.full_name,
                "membership_number": m.membership_number,
                "phone_number": m.phone_number,
                "branch_name": m.branch.name if m.branch else None,
                "is_activated": m.is_activated,
                "created_at": m.created_at,
            }
            for m in clients_qs[:100]
        ]

        return Response(summary, status=status.HTTP_200_OK)


class MyCollectionsView(APIView):
    """
    GET /api/v1/staff/my-collections/

    The staff dashboard card: on the logged-in staffer's own loans, what is
    due today and this month, how much of it is paid (collection rate), what
    they collected, and this month's target. Any staff role.
    """
    permission_classes = [IsAuthenticated, HasTenantProfile]

    def get(self, request):
        from staff.services.collection_performance import (
            get_collected_amount, get_expected, get_individual_target, get_target_plan, month_bounds,
            staff_loans_q,
        )
        from django.db.models import Sum
        from finance.models.general_ledger import GeneralLedger

        me = getattr(request.user, "tenant_profile", None)
        if me is None or me.role == "member":
            return Response({"detail": "Only for staff."}, status=status.HTTP_403_FORBIDDEN)
        today = tenant_localdate()
        month = today.replace(day=1)
        collected_today = GeneralLedger.objects.filter(
            staff_loans_q(me, "loan_application__"),
            transaction_type__in=[GeneralLedger.TransactionType.REPAYMENT,
                                  GeneralLedger.TransactionType.MANUAL_REPAYMENT],
            entry_type=GeneralLedger.EntryType.CREDIT, transaction_date__date=today,
        ).aggregate(t=Sum("amount"))["t"] or 0
        target = get_individual_target(month, me)
        collected_month = get_collected_amount(me, month)
        source = get_target_plan(month)["targets"].get(me.id, (None, "none"))[1]
        return Response({
            "today": {**get_expected(me, today, today), "collected": collected_today},
            "month": {**get_expected(me, *month_bounds(month)), "collected": collected_month,
                      "target": target, "target_source": source,
                      "target_rate": (collected_month / target * 100).quantize(Decimal("0.01")) if target > 0 else None},
        })
