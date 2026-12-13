# finance/services/dashboard.py
from decimal import Decimal
from datetime import timedelta
from django.db.models import Sum, Count, Q
from django.db.models.functions import TruncMonth
from django.utils.timezone import now
from members.models.member import Member
from finance.models.general_ledger import GeneralLedger
from analytics.services.dashboard_overview import MEMBER_LOOKUPS, _scoped
from lendpoint.common.scoping import GL_LOOKUPS


class DashboardCharts:

    @staticmethod
    def get_members_chart(months_back=6, request=None):
        """
        Returns monthly data for new vs active members
        """
        today = now()
        start_date = (today.replace(day=1) - timedelta(days=30*months_back))
        qs = (
            _scoped(Member.objects.filter(created_at__gte=start_date), request, **MEMBER_LOOKUPS)
            .annotate(month=TruncMonth("created_at"))
            .values("month")
            .annotate(new_members=Count("id"))
            .order_by("month")
        )

        chart = []
        for item in qs:
            chart.append({
                "month": item["month"].strftime("%b"),
                "new_members": item["new_members"],
                "active_members": item["new_members"],
            })
        return chart
    
 

    @staticmethod
    def get_loan_chart(months_back=6, request=None):
        """
        Returns monthly data for disbursed vs collected amounts
        """
        today = now()
        start_date = (today.replace(day=1) - timedelta(days=30*months_back))
        qs = (
            _scoped(GeneralLedger.objects.filter(
                transaction_date__gte=start_date,
                transaction_type__in=[
                    GeneralLedger.TransactionType.DISBURSEMENT,
                    GeneralLedger.TransactionType.REPAYMENT,
                    GeneralLedger.TransactionType.MANUAL_REPAYMENT,
                ]
            ), request, **GL_LOOKUPS)
            .annotate(month=TruncMonth("transaction_date"))
            .values("month")
            .annotate(
                disbursed=Sum("amount", filter=Q(transaction_type=GeneralLedger.TransactionType.DISBURSEMENT)),
                collected=Sum("amount", filter=Q(transaction_type__in=[
                    GeneralLedger.TransactionType.REPAYMENT,
                    GeneralLedger.TransactionType.MANUAL_REPAYMENT,
                ])),
            )
            .order_by("month")
        )

        chart = []
        for item in qs:
            chart.append({
                "month": item["month"].strftime("%b"),
                "disbursed": item["disbursed"] or 0,
                "collected": item["collected"] or 0,
            })
        return chart

    @staticmethod
    def get_dashboard_charts(request=None):

        return {
            "loan_summary": DashboardCharts.get_loan_chart(request=request),
            "member_summary": DashboardCharts.get_members_chart(request=request),
            "total_members": _scoped(Member.objects.all(), request, **MEMBER_LOOKUPS).count(),
        }
