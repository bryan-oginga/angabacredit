# dashboard/api/views/dashboard_summary.py
from datetime import date
from decimal import Decimal

from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated
from rest_framework import status
from django.db.models import Sum

from loans.models.loan_application import LoanApplication
from loans.models.repayment_schedule import LoanRepaymentSchedule
from finance.models.general_ledger import GeneralLedger
from settings.utils import tenant_localdate
from lendpoint.common.scoping import scope_request, GL_LOOKUPS, SCHEDULE_LOOKUPS
from settings.utils import tenant_currency_code as _cur

# Loans that have actually been disbursed at some point — includes CLOSED
# (fully repaid) loans, since the money still went out the door. Mirrors
# LoanSummaryReportView's disbursed_qs in loans/api/views/loan_reports.py —
# keep these two definitions in sync.
_EVER_DISBURSED_STATUSES = [
    LoanApplication.LoanStatus.ACTIVE,
    LoanApplication.LoanStatus.DISBURSED,
    LoanApplication.LoanStatus.CLOSED,
]
_CURRENTLY_OUTSTANDING_STATUSES = [
    LoanApplication.LoanStatus.ACTIVE,
    LoanApplication.LoanStatus.DISBURSED,
]


def _d(value) -> Decimal:
    return Decimal(str(value)) if value is not None else Decimal("0.00")


# Every helper takes the request so its numbers follow the caller's branch
# scope and the admin's ?branch_id= switcher (lendpoint.common.scoping).

def _disbursed_total(request) -> Decimal:
    return _d(
        scope_request(
            LoanApplication.objects
            .filter(loan_status__in=_EVER_DISBURSED_STATUSES, disbursement_date__isnull=False),
            request,
        )
        .aggregate(total=Sum("principal_amount"))["total"]
    )


def _overdue_total(request) -> Decimal:
    """Current snapshot: outstanding balance of loans with at least one
    unpaid installment past its due date. Same definition used by
    LoanSummaryReportView — a loan_status value of "overdue" was never a
    real LoanStatus choice, so the previous filter here always matched
    nothing."""
    today = tenant_localdate()
    overdue_loan_ids = (
        scope_request(
            LoanRepaymentSchedule.objects
            .filter(is_paid=False, due_date__lt=today, loan__loan_status__in=_CURRENTLY_OUTSTANDING_STATUSES),
            request, **SCHEDULE_LOOKUPS,
        )
        .values_list("loan_id", flat=True)
        .distinct()
    )
    return _d(
        LoanApplication.objects.filter(id__in=overdue_loan_ids)
        .aggregate(total=Sum("outstanding_balance"))["total"]
    )


def _collected_total(request) -> Decimal:
    return _d(
        scope_request(
            GeneralLedger.objects.filter(
                transaction_type__in=[
                    GeneralLedger.TransactionType.REPAYMENT,
                    GeneralLedger.TransactionType.MANUAL_REPAYMENT,
                ],
                entry_type=GeneralLedger.EntryType.CREDIT,
            ),
            request, **GL_LOOKUPS,
        ).aggregate(total=Sum("amount"))["total"]
    )


def _income_and_expenses(request):
    """
    Reuses the exact income/expense breakdown the Profit & Loss report uses
    (reports/api/views/accounting_reports.py) so "net profit" here can never
    drift from what that report says — both read loan_yield/legal_fee/
    processing_fee directly off each loan (already dynamic per the org's
    fee-toggle settings) and approved Expense rows. No date-range params
    exist on this dashboard endpoint, so this is computed all-time.
    """
    from reports.api.views.accounting_reports import _income_breakdown, _expense_breakdown

    start, end = date(2000, 1, 1), tenant_localdate()
    income = _income_breakdown(start, end, request)
    expense_rows = _expense_breakdown(start, end, request)
    total_income = income["loan_yield"] + income["legal_fees"] + income["processing_fees"]
    total_expenses = sum((row["total"] for row in expense_rows), Decimal("0.00"))
    return total_income, total_expenses, expense_rows


class DashboardSummaryView(APIView):
    """Complete dashboard summary with all metrics — real, tenant-scoped data.

    No manual tenant check needed here: APITenantMiddleware has already set
    the schema for this request before any view runs, exactly like every
    other view in this codebase — the previous `request.user.tenant` check
    was never a real attribute on GlobalUser, so this endpoint 400'd on
    every single call.
    """
    permission_classes = [IsAuthenticated]

    def get(self, request):
        try:
            disbursed = _disbursed_total(request)
            overdue = _overdue_total(request)
            collected = _collected_total(request)
            total_income, total_expenses, expense_rows = _income_and_expenses(request)
            net_profits = total_income - total_expenses

            # Last 5 installments by due date — real schedule rows, not fake branches.
            recent_schedule = (
                scope_request(
                    LoanRepaymentSchedule.objects.select_related("loan", "loan__branch"),
                    request, **SCHEDULE_LOOKUPS,
                )
                .order_by("-due_date")[:5]
            )
            payment_history = [
                {
                    "branch": row.loan.branch.name if row.loan.branch_id else "Main",
                    "amount": f"{_cur()} {row.total_due:,.2f}",
                    "status": "Paid" if row.is_paid else ("Overdue" if row.is_overdue else "Due"),
                }
                for row in recent_schedule
            ]

            expense_pie = [
                {"name": row["category"] or "Uncategorized", "value": float(row["total"])}
                for row in expense_rows
            ] or [{"name": "No expenses recorded", "value": 0}]

            # Real amounts, normalized to a 0-100 scale for the comparison bar
            # chart the frontend expects — replaces the previous hardcoded
            # 80/60/49/100 with the actual relative proportions.
            amounts = {
                "Income Payments": collected,
                "Disbursements": disbursed,
                "Expenses": total_expenses,
                "Overdue": overdue,
            }
            max_amount = max(amounts.values()) or Decimal("1")
            earnings = [
                {"label": label, "value": round(float(val / max_amount * 100))}
                for label, val in amounts.items()
            ]

            summary = {
                "disbursed": float(disbursed),
                "overdue": float(overdue),
                "collected": float(collected),
                "net_profits": float(net_profits),
                "payment_history": payment_history,
                "expense_pie": expense_pie,
                "earnings": earnings,
            }

            return Response(summary, status=status.HTTP_200_OK)

        except Exception as e:
            return Response(
                {"error": str(e)},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR
            )


class DisbursedLoansView(APIView):
    """Get total disbursed loans amount"""
    permission_classes = [IsAuthenticated]

    def get(self, request):
        try:
            return Response({"amount": float(_disbursed_total(request))})
        except Exception as e:
            return Response(
                {"error": str(e)},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR
            )


class OverdueLoansView(APIView):
    """Get total overdue loans amount"""
    permission_classes = [IsAuthenticated]

    def get(self, request):
        try:
            return Response({"amount": float(_overdue_total(request))})
        except Exception as e:
            return Response(
                {"error": str(e)},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR
            )
