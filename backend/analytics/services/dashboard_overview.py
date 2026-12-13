# finance/services/dashboard.py
from decimal import Decimal
from django.db.models import Sum, Count
from members.models.member import Member
from finance.models.general_ledger import GeneralLedger
from loans.models.repayment_schedule import LoanRepaymentSchedule
from loans.models.loan_application import LoanApplication, BALANCE_REMAINING_EXPR
from settings.models.localization_settings import LocalizationSettings
from settings.utils import tenant_localdate
from lendpoint.common.scoping import GL_LOOKUPS, SCHEDULE_LOOKUPS, scope_request

MEMBER_LOOKUPS = {"branch_lookup": "tenant_user__branch", "officer_lookup": None}


def _scoped(qs, request, **lookups):
    """Caller's branch/officer scope + the admin branch switcher; unscoped without a request."""
    return scope_request(qs, request, **lookups) if request is not None else qs


class DashboardOverview:

    @staticmethod
    def get_members_count(request=None):
        return _scoped(Member.objects.all(), request, **MEMBER_LOOKUPS).count()

    @staticmethod
    def get_total_disbursements(request=None):
        result = _scoped(GeneralLedger.objects.filter(
            entry_type=GeneralLedger.EntryType.DEBIT,
            transaction_type=GeneralLedger.TransactionType.DISBURSEMENT,
            loan_application__isnull=False,
        ), request, **GL_LOOKUPS).aggregate(total=Sum("amount"))
        return result["total"] or Decimal("0.00")

    @staticmethod
    def get_total_collections(request=None):
        result = _scoped(GeneralLedger.objects.filter(
            entry_type=GeneralLedger.EntryType.CREDIT,
            transaction_type__in=[
                GeneralLedger.TransactionType.REPAYMENT,
                GeneralLedger.TransactionType.MANUAL_REPAYMENT,
            ],
        ), request, **GL_LOOKUPS).aggregate(total=Sum("amount"))
        return result["total"] or Decimal("0.00")

    @staticmethod
    def get_currency_symbol():
        settings = LocalizationSettings.objects.first()
        return settings.currency_symbol if settings else None

    @staticmethod
    def get_today_stats(request=None):
        # tenant_localdate() resolves "today" against the tenant's configured
        # timezone (LocalizationSettings.timezone), matching how the DB's
        # __date lookups below resolve day boundaries (via the timezone
        # APITenantMiddleware activates per-request). Using now().date() here
        # would compare against the UTC calendar day instead, silently
        # dropping disbursements/repayments made in the early-morning hours
        # of the tenant's local "today".
        today = tenant_localdate()
        first_of_month = today.replace(day=1)

        today_approved = _scoped(LoanApplication.objects.filter(
            approval_date__date=today,
        ), request).aggregate(total=Sum("principal_amount"), count=Count("id", distinct=True))

        today_disbursed = _scoped(GeneralLedger.objects.filter(
            entry_type=GeneralLedger.EntryType.DEBIT,
            transaction_type=GeneralLedger.TransactionType.DISBURSEMENT,
            transaction_date__date=today,
            loan_application__isnull=False,
        ), request, **GL_LOOKUPS).aggregate(total=Sum("amount"), count=Count("loan_application", distinct=True))

        today_collected = _scoped(GeneralLedger.objects.filter(
            entry_type=GeneralLedger.EntryType.CREDIT,
            transaction_type__in=[
                GeneralLedger.TransactionType.REPAYMENT,
                GeneralLedger.TransactionType.MANUAL_REPAYMENT,
            ],
            transaction_date__date=today,
        ), request, **GL_LOOKUPS).aggregate(total=Sum("amount"), count=Count("member", distinct=True))

        # Mobile staff dashboard headline: repayments received so far this
        # month (it shows collections, not money lent out).
        month_collected = _scoped(GeneralLedger.objects.filter(
            entry_type=GeneralLedger.EntryType.CREDIT,
            transaction_type__in=[
                GeneralLedger.TransactionType.REPAYMENT,
                GeneralLedger.TransactionType.MANUAL_REPAYMENT,
            ],
            transaction_date__date__gte=first_of_month,
            transaction_date__date__lte=today,
        ), request, **GL_LOOKUPS).aggregate(total=Sum("amount"), count=Count("id"))

        # What's still owed on instalments falling due today, on running loans. Penalty rows are
        # left out (amount_due 0): a daily penalty dated today showed as "KSh 0.00 from 1 client".
        today_due = (
            _scoped(LoanRepaymentSchedule.objects.filter(
                due_date=today,
                is_paid=False,
                amount_due__gt=0,
                loan__loan_status__in=[LoanApplication.LoanStatus.DISBURSED, LoanApplication.LoanStatus.ACTIVE],
            ), request, **SCHEDULE_LOOKUPS)
            .annotate(bal=BALANCE_REMAINING_EXPR)
            .aggregate(total=Sum("bal"), count=Count("loan__applicant", distinct=True))
        )

        overdue = (
            _scoped(LoanRepaymentSchedule.objects.filter(
                due_date__gte=first_of_month,
                due_date__lt=today,
                is_paid=False,
            ), request, **SCHEDULE_LOOKUPS)
            .annotate(bal=BALANCE_REMAINING_EXPR)
            .aggregate(total=Sum("bal"), count=Count("loan__applicant", distinct=True))
        )

        return {
            "today_approved":        today_approved["total"]  or Decimal("0.00"),
            "today_approved_count":  today_approved["count"]  or 0,
            "today_disbursed":       today_disbursed["total"] or Decimal("0.00"),
            "today_disbursed_count": today_disbursed["count"] or 0,
            "today_collected":       today_collected["total"] or Decimal("0.00"),
            "today_collected_count": today_collected["count"] or 0,
            "month_collected":       month_collected["total"] or Decimal("0.00"),
            "month_collected_count": month_collected["count"] or 0,
            "today_due":             today_due["total"]       or Decimal("0.00"),
            "today_due_count":       today_due["count"]       or 0,
            "total_overdue":         overdue["total"]         or Decimal("0.00"),
            "total_overdue_count":   overdue["count"]         or 0,
        }

    @staticmethod
    def get_outstanding(request=None):
        """Sum still owed on open loans. Not disbursed − repaid: repayments
        include interest and fees, so that difference went negative."""
        from loans.models.loan_application import LoanApplication
        qs = _scoped(LoanApplication.objects.filter(
            loan_status__in=[LoanApplication.LoanStatus.DISBURSED, LoanApplication.LoanStatus.ACTIVE],
            payment_complete=False,
        ), request)
        return qs.aggregate(total=Sum("outstanding_balance"))["total"] or Decimal("0.00")

    @staticmethod
    def get_management_stats(request=None):
        """Running book, overdue loans (whole balance of each, as the Overdue tab counts them) and
        clients: active, inactive, and reactivated this month."""
        from django.db.models import Min, Q
        from analytics.services.dashboard_cards import reactivated_this_month

        today = tenant_localdate()
        open_loans = _scoped(LoanApplication.objects.filter(
            loan_status__in=[LoanApplication.LoanStatus.DISBURSED, LoanApplication.LoanStatus.ACTIVE],
        ), request).annotate(oldest_due=Min(
            "repayment_schedule__due_date", filter=Q(repayment_schedule__is_paid=False)))
        overdue = [b for b, due in open_loans.values_list("outstanding_balance", "oldest_due")
                   if due and due < today and (b or 0) > 0]
        members = _scoped(Member.objects.all(), request, **MEMBER_LOOKUPS)
        reactivated = reactivated_this_month() & set(members.values_list("pk", flat=True))
        return {
            "overdue_loans_count":   len(overdue),
            "overdue_loans_balance": sum(overdue, Decimal("0.00")),
            "clients_active":        members.filter(is_activated=True).count(),
            "clients_inactive":      members.filter(is_activated=False).count(),
            "clients_reactivated":   len(reactivated),
        }

    @staticmethod
    def get_portfolio_stats(request=None):
        """OLB, PAR, arrears and collection rates for the dashboard's second row.

        OLB and PAR use the same definitions as the PAR report
        (loans.api.views.portfolio_reports.par_report): OLB is the recorded
        balance of open loans; PAR30 is the balance of loans whose oldest unpaid
        instalment is more than 30 days late, over OLB. Arrears is what is still
        unpaid on instalments already past due. Collection rate is the share of
        what fell due (today / this month to date) that has been paid.
        """
        from django.db.models import F
        from loans.api.views.portfolio_reports import OPEN, _days_overdue_by_loan, _pct

        today = tenant_localdate()
        first_of_month = today.replace(day=1)

        late = _days_overdue_by_loan(request, today) if request is not None else {}
        olb = par1 = par30 = Decimal("0.00")
        loans = 0
        for loan_id, balance in _scoped(
            LoanApplication.objects.filter(loan_status__in=OPEN), request,
        ).values_list("id", "outstanding_balance"):
            balance = balance or Decimal("0.00")
            olb += balance
            loans += 1
            days = late.get(loan_id, 0)
            if days >= 1:
                par1 += balance
            if days > 30:
                par30 += balance

        arrears = (
            _scoped(LoanRepaymentSchedule.objects.filter(
                due_date__lt=today, is_paid=False, loan__loan_status__in=OPEN,
            ), request, **SCHEDULE_LOOKUPS)
            .annotate(bal=BALANCE_REMAINING_EXPR)
            .aggregate(total=Sum("bal"), count=Count("loan", distinct=True))
        )

        def rate(**dates):
            agg = _scoped(LoanRepaymentSchedule.objects.filter(**dates), request, **SCHEDULE_LOOKUPS).aggregate(
                due=Sum(F("amount_due") + F("penalty_amount")), paid=Sum("amount_paid"),
            )
            due, paid = agg["due"] or Decimal("0.00"), agg["paid"] or Decimal("0.00")
            return due, min(paid, due), _pct(min(paid, due), due) if due else None

        day_due, day_paid, day_rate = rate(due_date=today)
        month_due, month_paid, month_rate = rate(due_date__gte=first_of_month, due_date__lte=today)

        return {
            "olb":                 olb,
            "olb_loans":           loans,
            "par1_pct":            _pct(par1, olb),
            "par30_pct":           _pct(par30, olb),
            "par30_amount":        par30,
            "total_arrears":       arrears["total"] or Decimal("0.00"),
            "arrears_loans":       arrears["count"] or 0,
            "collection_rate_today": day_rate,
            "collection_due_today":  day_due,
            "collection_paid_today": day_paid,
            "collection_rate_month": month_rate,
            "collection_due_month":  month_due,
            "collection_paid_month": month_paid,
        }

    @staticmethod
    def get_overview(request=None):
        disbursed = DashboardOverview.get_total_disbursements(request)
        repaid = DashboardOverview.get_total_collections(request)
        today_stats = DashboardOverview.get_today_stats(request)

        return {
            "today":              tenant_localdate(),
            "members_count":      DashboardOverview.get_members_count(request),
            "total_disbursed":    disbursed,
            "total_repaid":       repaid,
            "currency_symbol":    DashboardOverview.get_currency_symbol(),
            "outstanding_balance": DashboardOverview.get_outstanding(request),
            **today_stats,
            **DashboardOverview.get_portfolio_stats(request),
            **DashboardOverview.get_management_stats(request),
        }
