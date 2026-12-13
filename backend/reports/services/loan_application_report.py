from django.db.models import Count, Sum, Q
from lendpoint.common.scoping import branch_q
from django.utils.dateparse import parse_date
from loans.models.loan_application import LoanApplication
from lendpoint.common.scoping import scope_to_branch


class LoanApplicationReportService:
    """
    Handles filtering & aggregation for Loan Application reports
    """

    @staticmethod
    def get_queryset(filters: dict, tenant_user=None):
        qs = LoanApplication.objects.select_related(
            "applicant", "loan_product"
        )
        qs = scope_to_branch(qs, tenant_user)

        # ---- Filters ----
        if status := filters.get("status"):
            qs = qs.filter(loan_status=status)

        if product_id := filters.get("loan_product"):
            qs = qs.filter(loan_product_id=product_id)

        if applicant := filters.get("applicant"):
            qs = qs.filter(applicant_id=applicant)

        # officer_id is an explicit "show me officer X's book" filter, distinct
        # from the automatic self-only scoping above. Only admins/managers may
        # pick an officer — a loan_officer's queryset is already locked to
        # themselves by scope_to_branch(), so this param is a no-op for them.
        if officer_id := filters.get("officer_id"):
            if tenant_user is None or tenant_user.role in ("business_admin", "credit_admin", "branch_manager"):
                qs = qs.filter(assigned_officer_id=officer_id)

        # branch_id is an admin convenience filter (e.g. the branch switcher
        # in the nav) — narrows further for anyone, never widens.
        if branch_id := filters.get("branch_id"):
            qs = qs.filter(branch_q("branch_id", branch_id)) if str(branch_id).isdigit() else qs

        if start_date := parse_date(filters.get("start_date", "")):
            qs = qs.filter(application_date__date__gte=start_date)

        if end_date := parse_date(filters.get("end_date", "")):
            qs = qs.filter(application_date__date__lte=end_date)

        if search := filters.get("search"):
            qs = qs.filter(
                Q(application_ref__icontains=search) |
                Q(applicant__tenant_user__first_name__icontains=search) |
                Q(applicant__tenant_user__last_name__icontains=search) |
                Q(applicant__membership_number__icontains=search)
            )

        return qs.order_by("-application_date")

    @staticmethod
    def get_summary(qs):
        total = qs.count()

        status_breakdown = qs.values("loan_status").annotate(
            count=Count("id")
        )

        totals = qs.aggregate(
            total_principal=Sum("principal_amount"),
            total_outstanding=Sum("outstanding_balance"),
        )

        approved = qs.filter(
            loan_status=LoanApplication.LoanStatus.APPROVED
        ).count()

        approval_rate = (approved / total * 100) if total else 0

        by_officer = qs.exclude(assigned_officer__isnull=True).values(
            "assigned_officer_id", "assigned_officer__first_name", "assigned_officer__last_name",
        ).annotate(
            count=Count("id"),
            total_principal=Sum("principal_amount"),
        ).order_by("-count")

        return {
            "total_applications": total,
            "approved": approved,
            "approval_rate": round(approval_rate, 2),
            "status_breakdown": status_breakdown,
            "by_officer": by_officer,
            **totals,
        }
