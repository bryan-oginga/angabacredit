from django.db.models import Count, Sum, Q
from lendpoint.common.scoping import branch_q
from django.utils.dateparse import parse_date
from finance.models.general_ledger import GeneralLedger
from lendpoint.common.scoping import scope_to_branch


class LoanRepaymentReportService:
    """
    Handles filtering & aggregation for Loan Repayment reports.
    Ledger is the source of truth.
    """

    @staticmethod
    def get_queryset(filters: dict, tenant_user=None):
        qs = GeneralLedger.objects.select_related(
            "member",
            "loan_application",
            "c2b_transaction",
        ).filter(
            transaction_type__in=[
                GeneralLedger.TransactionType.REPAYMENT,
                GeneralLedger.TransactionType.MANUAL_REPAYMENT,
            ],
            entry_type=GeneralLedger.EntryType.CREDIT,
        )
        qs = scope_to_branch(
            qs, tenant_user,
            branch_lookup="loan_application__branch",
            officer_lookup="loan_application__assigned_officer",
        )

        # ---- Filters ----
        if member := filters.get("member"):
            qs = qs.filter(member_id=member)

        if loan_id := filters.get("loan_application"):
            qs = qs.filter(loan_application_id=loan_id)

        if officer_id := filters.get("officer_id"):
            if tenant_user is None or tenant_user.role in ("business_admin", "credit_admin", "branch_manager"):
                qs = qs.filter(loan_application__assigned_officer_id=officer_id)

        if branch_id := filters.get("branch_id"):
            qs = qs.filter(branch_q("loan_application__branch_id", branch_id)) if str(branch_id).isdigit() else qs

        if mpesa_receipt := filters.get("mpesa_receipt"):
            qs = qs.filter(mpesa_receipt__icontains=mpesa_receipt)

        if start_date := parse_date(filters.get("start_date", "")):
            qs = qs.filter(transaction_date__date__gte=start_date)

        if end_date := parse_date(filters.get("end_date", "")):
            qs = qs.filter(transaction_date__date__lte=end_date)

        if search := filters.get("search"):
            qs = qs.filter(
                Q(member__tenant_user__first_name__icontains=search) |
                Q(member__tenant_user__last_name__icontains=search) |
                Q(member__membership_number__icontains=search) |
                Q(loan_application__application_ref__icontains=search) |
                Q(mpesa_receipt__icontains=search) |
                Q(reference__icontains=search)
            )

        return qs.order_by("-transaction_date")

    @staticmethod
    def get_summary(qs):
        total = qs.count()

        totals = qs.aggregate(
            total_repaid=Sum("amount"),
        )

        by_origin = qs.values("ledger_origin").annotate(
            count=Count("id"),
            amount=Sum("amount")
        )

        # Automatic mobile-money repayments (callbacks) are REPAYMENT entries;
        # staff-recorded ones are MANUAL_REPAYMENT.
        channel_labels = {
            GeneralLedger.TransactionType.REPAYMENT: "Mobile money",
            GeneralLedger.TransactionType.MANUAL_REPAYMENT: "Manual",
        }
        by_channel = [
            {"channel": channel_labels.get(row["transaction_type"], row["transaction_type"]),
             "count": row["count"], "amount": row["amount"]}
            for row in qs.order_by().values("transaction_type").annotate(
                count=Count("id"),
                amount=Sum("amount"),
            )
        ]

        by_officer = qs.exclude(loan_application__assigned_officer__isnull=True).values(
            "loan_application__assigned_officer_id",
            "loan_application__assigned_officer__first_name",
            "loan_application__assigned_officer__last_name",
        ).annotate(
            count=Count("id"),
            amount=Sum("amount"),
        ).order_by("-amount")

        return {
            "total_repayments": total,
            "total_amount_repaid": totals["total_repaid"] or 0,
            "by_origin": by_origin,
            "by_channel": by_channel,
            "by_officer": by_officer,
        }
