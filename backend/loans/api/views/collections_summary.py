# loans/api/views/collections_summary.py
"""
GET /api/v1/loans/collections-summary/?from=YYYY-MM-DD&to=YYYY-MM-DD   (default: today)

The staff app's daily summary and "collections by loan officer", scoped to
what the staffer can see: a loan officer gets their own loans, a branch
manager their branch, an admin everything (same rules as every report,
lendpoint.common.scoping). Money in, money out, arrears and what falls due
today, plus collections grouped by the loan's assigned officer.
"""
import datetime
from decimal import Decimal

from django.db.models import Count, Sum
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from finance.models.general_ledger import GeneralLedger
from lendpoint.common.permissions.base import HasTenantProfile
from lendpoint.common.scoping import GL_LOOKUPS, SCHEDULE_LOOKUPS, scope_request
from loans.models.loan_application import BALANCE_REMAINING_EXPR, LoanApplication
from loans.models.repayment_schedule import LoanRepaymentSchedule
from settings.utils import tenant_localdate
from tenant_accounts.permissions.base import can

ZERO = Decimal("0.00")
REPAYMENT_TYPES = [GeneralLedger.TransactionType.REPAYMENT, GeneralLedger.TransactionType.MANUAL_REPAYMENT]


def _d(v):
    return str(Decimal(str(v or 0)).quantize(Decimal("0.01")))


def _day(value, default):
    try:
        return datetime.date.fromisoformat(value) if value else default
    except ValueError:
        return default


class CollectionsSummaryView(APIView):
    permission_classes = [IsAuthenticated, HasTenantProfile, can("loans", "view")]

    def get(self, request):
        today = tenant_localdate()
        start = _day(request.query_params.get("from"), today)
        end = _day(request.query_params.get("to"), start)
        if end < start:
            start, end = end, start
        S = LoanApplication.LoanStatus
        open_statuses = [S.ACTIVE, S.DISBURSED]

        collections = scope_request(
            GeneralLedger.objects.filter(
                transaction_type__in=REPAYMENT_TYPES, entry_type=GeneralLedger.EntryType.CREDIT,
                transaction_date__date__gte=start, transaction_date__date__lte=end,
            ), request, **GL_LOOKUPS)
        collected = collections.aggregate(t=Sum("amount"), n=Count("id"))

        by_officer = (collections
                      .values("loan_application__assigned_officer_id",
                              "loan_application__assigned_officer__first_name",
                              "loan_application__assigned_officer__last_name")
                      .annotate(t=Sum("amount"), n=Count("id"))
                      .order_by("-t"))

        disbursed = scope_request(
            LoanApplication.objects.filter(
                disbursement_date__date__gte=start, disbursement_date__date__lte=end,
                loan_status__in=[S.ACTIVE, S.DISBURSED, S.CLOSED, S.WRITTEN_OFF]), request)
        disb = disbursed.aggregate(t=Sum("principal_amount"), n=Count("id"))

        open_loans = scope_request(LoanApplication.objects.filter(loan_status__in=open_statuses), request)
        portfolio = open_loans.aggregate(t=Sum("outstanding_balance"), n=Count("id"))

        schedule = scope_request(
            LoanRepaymentSchedule.objects.filter(loan__loan_status__in=open_statuses, is_paid=False),
            request, **SCHEDULE_LOOKUPS)
        late = schedule.filter(due_date__lt=today).annotate(left=BALANCE_REMAINING_EXPR)
        arrears = late.aggregate(t=Sum("left"), n=Count("loan", distinct=True))
        due_today = (schedule.filter(due_date=today).annotate(left=BALANCE_REMAINING_EXPR)
                     .aggregate(t=Sum("left"), n=Count("loan", distinct=True)))

        portfolio_total = Decimal(str(portfolio["t"] or 0))
        overdue_balance = Decimal(str(
            open_loans.filter(pk__in=late.values("loan_id")).aggregate(t=Sum("outstanding_balance"))["t"] or 0))

        return Response({
            "from": start.isoformat(),
            "to": end.isoformat(),
            "collected": _d(collected["t"]),
            "payments": collected["n"] or 0,
            "disbursed": _d(disb["t"]),
            "loans_disbursed": disb["n"] or 0,
            "portfolio": _d(portfolio_total),
            "open_loans": portfolio["n"] or 0,
            "arrears": _d(arrears["t"]),
            "overdue_loans": arrears["n"] or 0,
            "par_pct": _d(overdue_balance / portfolio_total * 100) if portfolio_total else "0.00",
            "due_today": _d(due_today["t"]),
            "due_today_loans": due_today["n"] or 0,
            "by_officer": [
                {
                    "officer_id": row["loan_application__assigned_officer_id"],
                    "name": " ".join(filter(None, [row["loan_application__assigned_officer__first_name"],
                                                   row["loan_application__assigned_officer__last_name"]]))
                            or "Not assigned",
                    "collected": _d(row["t"]),
                    "payments": row["n"],
                }
                for row in by_officer
            ],
        })
