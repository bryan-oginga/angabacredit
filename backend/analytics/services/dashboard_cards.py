"""
The loans behind a dashboard card: GET /loans/loan-applications/?card=<key>.

Each card here picks its loans by the same rule as the figure in DashboardOverview, so the
list a card opens adds up to what the card says. Change the two together.
"""
from decimal import Decimal

from django.db.models import Sum

from loans.models.loan_application import BALANCE_REMAINING_EXPR, LoanApplication
from loans.models.repayment_schedule import LoanRepaymentSchedule
from settings.utils import tenant_localdate

ZERO = Decimal("0.00")
CARDS = ("approved_today", "due_today", "running", "overdue", "arrears", "par30")


def _owed(loans, **rows):
    """{loan id: what is still unpaid on these schedule rows}, open loans in `loans` only."""
    open_loans = loans.filter(loan_status__in=_open()).order_by().values("pk")
    qs = LoanRepaymentSchedule.objects.filter(is_paid=False, loan__in=open_loans, **rows)
    return dict(qs.annotate(bal=BALANCE_REMAINING_EXPR).values_list("loan_id").annotate(total=Sum("bal")))


def _open():
    S = LoanApplication.LoanStatus
    return [S.DISBURSED, S.ACTIVE]


def card_loans(card, loans, request):
    """(the loans behind `card`, {loan id: its part of the card's amount} or None when the
    list's own columns already show it). `loans` is already limited to what the caller may see."""
    today = tenant_localdate()
    if card == "approved_today":
        return loans.filter(approval_date__date=today), None
    if card == "running":
        return loans.filter(loan_status__in=_open()), None
    if card == "due_today":
        owed = _owed(loans, due_date=today, amount_due__gt=0)
        return loans.filter(pk__in=owed), owed
    if card == "arrears":
        owed = _owed(loans, due_date__lt=today)
        return loans.filter(pk__in=owed), owed
    if card == "overdue":
        late = LoanRepaymentSchedule.objects.filter(is_paid=False, due_date__lt=today).values("loan_id")
        return loans.filter(loan_status__in=_open(), outstanding_balance__gt=0, pk__in=late), None
    if card == "par30":
        from loans.api.views.portfolio_reports import _days_overdue_by_loan
        late = [pk for pk, days in _days_overdue_by_loan(request, today).items() if days > 30]
        return loans.filter(loan_status__in=_open(), pk__in=late), None
    return loans, None


def reactivated_this_month():
    """Ids of clients reactivated since the 1st (before any branch or staff limits)."""
    from tenantaudit.models.audit_log import TenantAuditLog
    return {
        (m or {}).get("member_id") or (m or {}).get("object_pk")
        for m in TenantAuditLog.objects.filter(
            category="member", action="reactivate", created_at__date__gte=tenant_localdate().replace(day=1),
        ).values_list("metadata", flat=True)
    } - {None}
