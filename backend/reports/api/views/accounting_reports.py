# reports/api/views/accounting_reports.py
"""
"Well-crafted" accounting for Microfinance Plus / Enterprise: a categorized
Chart of Accounts and a Profit & Loss statement.

Scope note: this is a categorized financial summary, not a postable
double-entry ledger with account codes and journal entries — full
double-entry accounting is a separate, much larger effort, deliberately
out of scope here (see SACCO_FEATURE_AUDIT.md roadmap).

Income is computed the same way loan_reports.py's LoanSummaryReportView
already does (loan_yield + legal_fee + processing_fee on loans disbursed
in the period) rather than reading GeneralLedger transaction types
directly, since GL entries don't decompose principal/interest/fees.
Expenses come from the `expenses` app, approved-only.
"""
from __future__ import annotations

from django.db.models import Sum, F, ExpressionWrapper
from django.db.models import DecimalField as DjDecimalField

from rest_framework.renderers import JSONRenderer
from rest_framework.response import Response
from rest_framework.views import APIView

from lendpoint.common.permissions.base import IsAuthenticated, requires_feature
from lendpoint.common.scoping import scope_request, EXPENSE_LOOKUPS

from loans.api.views.loan_reports import (
    _excel_response, _pdf_response, _parse_dates, _d, _subtitle,
    _ExcelRenderer, _PDFRenderer,
)

from loans.models.loan_application import LoanApplication
from expenses.models import Expense
from tenant_accounts.permissions.base import CanExportReport, can


def _income_breakdown(start_date, end_date, request=None):
    """Same disbursed-in-period query LoanSummaryReportView uses for total_margin.
    With `request`, scoped to the caller's branch / the ?branch_id= switcher."""
    disbursed_qs = LoanApplication.objects.filter(
        loan_status__in=[
            LoanApplication.LoanStatus.ACTIVE,
            LoanApplication.LoanStatus.DISBURSED,
            LoanApplication.LoanStatus.CLOSED,
        ],
        disbursement_date__isnull=False,
        disbursement_date__date__gte=start_date,
        disbursement_date__date__lte=end_date,
    )
    if request is not None:
        disbursed_qs = scope_request(disbursed_qs, request)
    agg = disbursed_qs.aggregate(
        loan_yield=Sum("loan_yield"),
        legal_fees=Sum("legal_fee"),
        processing_fees=Sum("processing_fee"),
    )
    return {
        "loan_yield": _d(agg["loan_yield"]),
        "legal_fees": _d(agg["legal_fees"]),
        "processing_fees": _d(agg["processing_fees"]),
    }


def _expense_breakdown(start_date, end_date, request=None):
    qs = Expense.objects.filter(approved=True, incurred_on__gte=start_date, incurred_on__lte=end_date)
    if request is not None:
        qs = scope_request(qs, request, **EXPENSE_LOOKUPS)
    rows = (
        qs
        .values("category__name")
        .annotate(total=Sum("amount"))
        .order_by("-total")
    )
    return [{"category": r["category__name"], "total": _d(r["total"])} for r in rows]


# ── ENDPOINT 1 — Chart of Accounts ──────────────────────────────────────────────

_COA_HEADERS = ["Account Type", "Account", "Amount"]
_COA_NUMERIC = {3}


class ChartOfAccountsReportView(APIView):
    permission_classes = [IsAuthenticated, can("reports", "profit_and_loss"), CanExportReport, requires_feature("accounting_advanced")]
    renderer_classes = [JSONRenderer, _ExcelRenderer, _PDFRenderer]

    def get(self, request):
        start_date, end_date = _parse_dates(request)
        fmt = request.query_params.get("format", "json")

        income = _income_breakdown(start_date, end_date, request)
        expenses = _expense_breakdown(start_date, end_date, request)

        income_accounts = [
            {"account": "Loan Yield (Interest)", "amount": income["loan_yield"]},
            {"account": "Legal Fees", "amount": income["legal_fees"]},
            {"account": "Processing Fees", "amount": income["processing_fees"]},
        ]
        expense_accounts = [{"account": row["category"] or "Uncategorized", "amount": row["total"]} for row in expenses]

        rows_json = {
            "income_accounts": income_accounts,
            "expense_accounts": expense_accounts,
            "total_income": sum((a["amount"] for a in income_accounts), start=_d(0)),
            "total_expenses": sum((a["amount"] for a in expense_accounts), start=_d(0)),
        }

        rows_table = [["Income", a["account"], float(a["amount"])] for a in income_accounts]
        rows_table += [["Expense", a["account"], float(a["amount"])] for a in expense_accounts]

        sub = _subtitle(start_date, end_date)
        if fmt == "excel":
            return _excel_response(title="Chart of Accounts", subtitle=sub,
                                    headers=_COA_HEADERS, rows=rows_table,
                                    filename="chart_of_accounts", numeric_cols=_COA_NUMERIC)
        if fmt == "pdf":
            return _pdf_response(title="Chart of Accounts", subtitle=sub,
                                  headers=_COA_HEADERS, rows=rows_table,
                                  filename="chart_of_accounts")
        return Response(rows_json)


# ── ENDPOINT 1b — Profit & Loss Summary (basic, all plans) ──────────────────────
# Just the three headline numbers — no per-account/category breakdown, no
# export. The itemized version (ProfitAndLossReportView below) stays a
# Microfinance Plus/Enterprise differentiator; this gives Chama/Microfinance
# real visibility into "did we make or lose money" without the full report.


class ProfitAndLossSummaryView(APIView):
    permission_classes = [IsAuthenticated, can("reports", "profit_and_loss"), CanExportReport, requires_feature("accounting")]
    renderer_classes = [JSONRenderer, _ExcelRenderer, _PDFRenderer]

    def get(self, request):
        start_date, end_date = _parse_dates(request)
        fmt = request.query_params.get("format", "json")

        income = _income_breakdown(start_date, end_date, request)
        expenses = _expense_breakdown(start_date, end_date, request)

        total_income = income["loan_yield"] + income["legal_fees"] + income["processing_fees"]
        total_expenses = sum((row["total"] for row in expenses), start=_d(0))
        net_profit = total_income - total_expenses

        if fmt in ("excel", "pdf"):
            # Totals only — the itemized statement stays with accounting_advanced.
            rows_table = [
                ["Total Income", float(total_income)],
                ["Total Expenses", float(total_expenses)],
                ["Net Profit", float(net_profit)],
            ]
            build = _excel_response if fmt == "excel" else _pdf_response
            extra = {"numeric_cols": _PNL_NUMERIC} if fmt == "excel" else {}
            return build(title="Profit & Loss Summary", subtitle=_subtitle(start_date, end_date),
                         headers=_PNL_HEADERS, rows=rows_table, filename="profit_and_loss_summary",
                         total_row=False, **extra)

        return Response({
            "total_income": total_income,
            "total_expenses": total_expenses,
            "net_profit": net_profit,
        })


# ── ENDPOINT 2 — Profit & Loss ──────────────────────────────────────────────────

_PNL_HEADERS = ["Line Item", "Amount"]
_PNL_NUMERIC = {2}


class ProfitAndLossReportView(APIView):
    permission_classes = [IsAuthenticated, can("reports", "profit_and_loss"), CanExportReport, requires_feature("accounting_advanced")]
    renderer_classes = [JSONRenderer, _ExcelRenderer, _PDFRenderer]

    def get(self, request):
        start_date, end_date = _parse_dates(request)
        fmt = request.query_params.get("format", "json")

        income = _income_breakdown(start_date, end_date, request)
        expenses = _expense_breakdown(start_date, end_date, request)

        total_income = income["loan_yield"] + income["legal_fees"] + income["processing_fees"]
        total_expenses = sum((row["total"] for row in expenses), start=_d(0))
        net_profit = total_income - total_expenses

        rows_json = {
            "income": {
                "loan_yield": income["loan_yield"],
                "legal_fees": income["legal_fees"],
                "processing_fees": income["processing_fees"],
                "total_income": total_income,
            },
            "expenses": expenses,
            "total_expenses": total_expenses,
            "net_profit": net_profit,
        }

        rows_table = [
            ["Loan Yield (Interest)", float(income["loan_yield"])],
            ["Legal Fees", float(income["legal_fees"])],
            ["Processing Fees", float(income["processing_fees"])],
            ["Total Income", float(total_income)],
        ]
        for row in expenses:
            rows_table.append([f"Expense — {row['category'] or 'Uncategorized'}", float(row["total"])])
        rows_table.append(["Total Expenses", float(total_expenses)])
        rows_table.append(["Net Profit", float(net_profit)])

        sub = _subtitle(start_date, end_date)
        if fmt == "excel":
            return _excel_response(title="Profit & Loss Statement", subtitle=sub,
                                    headers=_PNL_HEADERS, rows=rows_table,
                                    filename="profit_and_loss", numeric_cols=_PNL_NUMERIC)
        if fmt == "pdf":
            return _pdf_response(title="Profit & Loss Statement", subtitle=sub,
                                  headers=_PNL_HEADERS, rows=rows_table,
                                  filename="profit_and_loss")
        return Response(rows_json)
