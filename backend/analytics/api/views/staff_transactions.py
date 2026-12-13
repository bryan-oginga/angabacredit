"""
GET /api/v1/analytics/transactions/?range=today|week|month|3m|all&page=N

The mobile app's staff "Transactions" screen: every ledger entry in the
staffer's scope (branch / assigned officer, like the dashboard), newest
first, with plain labels and the client's name — plus loan events that move
no ledger money (rollovers, penalties, early-repayment discounts). Direction
is the institution's: a repayment is money in.
"""
from datetime import timedelta

from django.utils.dateparse import parse_datetime
from django.utils.timezone import now as timezone_now
from rest_framework.pagination import PageNumberPagination
from rest_framework.permissions import IsAuthenticated
from rest_framework.views import APIView

from analytics.services.dashboard_overview import _scoped
from finance.models.general_ledger import GeneralLedger
from lendpoint.common.permissions.base import IsStaff
from lendpoint.common.scoping import GL_LOOKUPS


class _Page(PageNumberPagination):
    page_size = 25
    max_page_size = 100
    page_size_query_param = "limit"


def _since(range_param):
    # Day/week/month boundaries in the institution's own timezone — midnight
    # UTC is 03:00 in Nairobi, which dropped early-morning entries from "Today".
    from zoneinfo import ZoneInfo
    from django.utils import timezone as dj_timezone
    from settings.utils import get_tenant_timezone_name
    local_now = dj_timezone.localtime(timezone_now(), timezone=ZoneInfo(get_tenant_timezone_name()))
    start_of_day = local_now.replace(hour=0, minute=0, second=0, microsecond=0)
    return {
        "today": start_of_day,
        "week": start_of_day - timedelta(days=start_of_day.weekday()),
        "month": start_of_day.replace(day=1),
        "3m": start_of_day - timedelta(days=90),
    }.get(range_param)


class StaffTransactionsView(APIView):
    permission_classes = [IsAuthenticated, IsStaff]

    def get(self, request):
        from loans.models.loan_audit_log import LoanAuditLog
        from portal.labels import client_label

        since = _since(request.query_params.get("range"))

        ledger = _scoped(
            GeneralLedger.objects.select_related("member__tenant_user", "loan_application"),
            request, **GL_LOOKUPS,
        )
        if since:
            ledger = ledger.filter(transaction_date__gte=since)

        lines = [{
            "id": f"gl-{tx.pk}",
            "date": tx.transaction_date.isoformat(),
            "label": client_label(tx),
            # Institution's side: CREDIT = money into the platform (repayment).
            "type": "credit" if tx.entry_type == GeneralLedger.EntryType.CREDIT else "debit",
            "amount": str(tx.amount),
            "member_name": tx.member.full_name if tx.member_id else None,
            "loan_ref": tx.loan_application.application_ref if tx.loan_application_id else None,
            "loan_id": tx.loan_application_id,
        } for tx in ledger.order_by("-transaction_date")[:1000]]

        E = LoanAuditLog.EventType
        events = _scoped(
            LoanAuditLog.objects.filter(
                event_type__in=[E.ROLLED_OVER, E.PENALTY_APPLIED, E.EARLY_REPAYMENT_DISCOUNT],
            ).select_related("loan__applicant__tenant_user"),
            request, branch_lookup="loan__branch", officer_lookup="loan__assigned_officer",
        )
        if since:
            events = events.filter(created_at__gte=since)
        for log in events.order_by("-created_at")[:300]:
            meta = log.metadata or {}
            if log.event_type == E.ROLLED_OVER:
                if not meta.get("new_loan_ref"):
                    continue  # a rollover is logged on both loans — show it once
                label = f"Rolled over to {meta['new_loan_ref']}"
            elif log.event_type == E.PENALTY_APPLIED:
                label = "Late fee"
            else:
                label = "Early repayment discount"
            lines.append({
                "id": f"event-{log.pk}",
                "date": log.created_at.isoformat(),
                "label": label,
                "type": "event",
                "event": log.event_type,
                "amount": str(log.amount) if log.amount is not None else None,
                "member_name": log.loan.applicant.full_name,
                "loan_ref": log.loan.application_ref,
                "loan_id": log.loan_id,
            })

        lines.sort(key=lambda line: parse_datetime(line["date"]) or timezone_now(), reverse=True)
        paginator = _Page()
        page = paginator.paginate_queryset(lines, request)
        return paginator.get_paginated_response(page)
