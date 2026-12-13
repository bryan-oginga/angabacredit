# staff/api/views/staff_performance_report.py
from decimal import Decimal

from django.db.models import Q, Sum
from rest_framework.permissions import IsAuthenticated
from rest_framework.renderers import JSONRenderer
from rest_framework.response import Response
from rest_framework.views import APIView

from lendpoint.common.permissions.base import HasTenantProfile
from tenant_accounts.permissions.base import can
from settings.utils import tenant_localdate

# Reuse the exact same Excel/PDF renderer infrastructure every other report
# in the app already uses — see reports/api/views/accounting_reports.py for
# the same import pattern.
from loans.api.views.loan_reports import (
    _excel_response, _pdf_response, _ExcelRenderer, _PDFRenderer, _subtitle,
)
from staff.services.collection_performance import (
    _d,
    get_active_loan_officer_count,
    get_collected_amount,
    effective_officer_targets,
    get_new_clients,
    get_target_plan,
    get_org_monthly_trend,
    get_org_target_for_month,
    get_target_method,
    month_bounds,
    owned_loans_q,
    parse_month_param,
    week_buckets as _week_buckets,
)

_HEADERS = ["Employee ID", "Full Name", "Target", "Target Set", "Collected", "Pending", "Collection Rate (%)",
            "New Clients", "New Clients Target"]
_NUMERIC = {3, 5, 6, 7}
_SOURCE_LABELS = {"personal": "Personal", "split": "Org split", "portfolio": "From loans"}



class StaffPerformanceReportView(APIView):
    """
    GET /api/v1/staff/performance-report/?month=YYYY-MM&format=json|excel|pdf

    Org-wide staff collection performance for one month: one row per active
    loan officer (target/collected/pending/rate), plus a week-by-week
    (Week 1..4/5) collected-amount trend across the whole team. Numbers are
    computed with the same shared logic as the Staff Detail and My
    Performance views (staff.services.collection_performance), so this
    report can never disagree with what an individual officer sees.
    business_admin only.
    """
    permission_classes = [IsAuthenticated, HasTenantProfile, can("targets", "view")]
    renderer_classes = [JSONRenderer, _ExcelRenderer, _PDFRenderer]

    def get(self, request):
        from tenant_accounts.models.tenant_user import TenantUser
        from finance.models.general_ledger import GeneralLedger

        fmt = request.query_params.get("format", "json")
        month_date = parse_month_param(request.query_params.get("month"), tenant_localdate())

        from lendpoint.common.scoping import active_branch_id, branch_q
        branch_id = active_branch_id(request)   # navbar branch switcher

        plan = get_target_plan(month_date)
        individual_target = plan["split_amount"]
        # Loan officers, plus any other staff member with a target of their own.
        officers = (
            TenantUser.objects.filter(is_active=True)
            .filter(Q(role="loan_officer") | Q(id__in=list(plan["targets"])))
            .exclude(role="member")
            .order_by("first_name", "last_name")
        )
        if branch_id:
            officers = officers.filter(branch_q("branch", branch_id))
        officers = list(officers)
        own = effective_officer_targets(month_date, [o.id for o in officers])
        new_clients = get_new_clients(month_date, officers)

        rows = []
        totals = {
            "target_amount": Decimal("0.00"),
            "collected_amount": Decimal("0.00"),
            "pending_amount": Decimal("0.00"),
        }
        for officer in officers:
            target, source = plan["targets"].get(officer.id, (individual_target, "split"))
            collected = get_collected_amount(officer, month_date)
            pending = max(target - collected, Decimal("0.00"))
            rate = (
                (collected / target * 100).quantize(Decimal("0.01"))
                if target > 0 else Decimal("0.00")
            )
            mine = own.get(officer.id)
            staff = getattr(officer, "staff_profile", None)
            rows.append({
                "employee_id": staff.employee_id if staff else "—",
                "officer_id": officer.id,
                "full_name": officer.full_name,
                "role": officer.get_role_display(),
                "target_amount": target,
                "target_source": source,
                "collected_amount": collected,
                "pending_amount": pending,
                "collection_rate": rate,
                "new_clients": new_clients.get(officer.id, 0),
                "new_clients_target": mine.new_clients_target if mine else None,
                # Personal target as stored (blank collection target = on the split).
                "personal_collection_target": mine.collection_target if mine else None,
                "personal_from": mine.month.strftime("%Y-%m") if mine else None,
            })
            totals["target_amount"] += target
            totals["collected_amount"] += collected
            totals["pending_amount"] += pending
        totals["new_clients"] = sum(r["new_clients"] for r in rows)

        totals["collection_rate"] = (
            (totals["collected_amount"] / totals["target_amount"] * 100).quantize(Decimal("0.01"))
            if totals["target_amount"] > 0 else Decimal("0.00")
        )

        # Weekly breakdown — every staff member's loans combined (in the selected branch, if any)
        weekly_breakdown = []
        for bucket in _week_buckets(month_date):
            weekly_qs = GeneralLedger.objects.filter(
                owned_loans_q("loan_application__"),
                transaction_type__in=[
                    GeneralLedger.TransactionType.REPAYMENT,
                    GeneralLedger.TransactionType.MANUAL_REPAYMENT,
                ],
                entry_type=GeneralLedger.EntryType.CREDIT,
                transaction_date__date__gte=bucket["start_date"],
                transaction_date__date__lte=bucket["end_date"],
            )
            if branch_id:
                weekly_qs = weekly_qs.filter(branch_q("loan_application__branch", branch_id))
            total = _d(weekly_qs.aggregate(total=Sum("amount"))["total"])
            weekly_breakdown.append({
                "label": bucket["label"],
                "start_date": bucket["start_date"].isoformat(),
                "end_date": bucket["end_date"].isoformat(),
                "collected_amount": total,
            })

        if fmt in ("excel", "pdf"):
            start, end = month_bounds(month_date)
            sub = _subtitle(start, end)
            table_rows = [
                [
                    r["employee_id"], r["full_name"],
                    float(r["target_amount"]), _SOURCE_LABELS.get(r["target_source"], "Org split"),
                    float(r["collected_amount"]), float(r["pending_amount"]), float(r["collection_rate"]),
                    r["new_clients"], r["new_clients_target"] if r["new_clients_target"] is not None else "",
                ]
                for r in rows
            ]
            if fmt == "excel":
                return _excel_response(
                    title="Staff Performance Report", subtitle=sub,
                    headers=_HEADERS, rows=table_rows,
                    filename="staff_performance", numeric_cols=_NUMERIC,
                )
            return _pdf_response(
                title="Staff Performance Report", subtitle=sub,
                headers=_HEADERS, rows=table_rows,
                filename="staff_performance",
            )

        return Response({
            "month": month_date.strftime("%Y-%m"),
            "org_target_amount": get_org_target_for_month(month_date),
            "active_loan_officer_count": get_active_loan_officer_count(),
            "individual_target_amount": individual_target,
            "personal_total": plan["personal_total"],
            "over_allocated": plan["over_allocated"],
            "target_method": get_target_method(),
            "rows": rows,
            "totals": totals,
            "weekly_breakdown": weekly_breakdown,
            # Anchored to the real current month, not the month being
            # browsed — a stable "last 6 months" reference view.
            "trend": get_org_monthly_trend(months=6),
        })
