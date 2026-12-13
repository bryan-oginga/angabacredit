from django.db.models import Count, Sum, Q
from lendpoint.common.scoping import branch_q
from django.utils.dateparse import parse_date

from finance.models.general_ledger import GeneralLedger
from lendpoint.common.scoping import scope_to_branch

class LoanDisbursementReportService:
    """
    Handles filtering & aggregation for Loan Disbursement reports.
    Ledger is the source of truth.
    """

    @staticmethod
    def get_queryset(filters: dict, tenant_user=None):
        qs = GeneralLedger.objects.select_related(
            "member",
            "loan_application",
        ).filter(
            transaction_type=GeneralLedger.TransactionType.DISBURSEMENT,
            entry_type=GeneralLedger.EntryType.DEBIT,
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
                Q(reference__icontains=search)
            )

        return qs.order_by("-transaction_date")

    @staticmethod
    def get_summary(qs):
        total = qs.count()

        totals = qs.aggregate(            total_disbursed=Sum("amount"),
        )

        by_origin = qs.values("ledger_origin").annotate(
            count=Count("id"),
            amount=Sum("amount")
        )

        by_product = qs.values(
            "loan_application__loan_product__name"
        ).annotate(
            count=Count("id"),
            amount=Sum("amount")
        )

        by_officer = qs.exclude(loan_application__assigned_officer__isnull=True).values(
            "loan_application__assigned_officer_id",
            "loan_application__assigned_officer__first_name",
            "loan_application__assigned_officer__last_name",
        ).annotate(
            count=Count("id"),
            amount=Sum("amount"),
        ).order_by("-amount")

        return {
            "total_disbursements": total,
            "total_amount_disbursed": totals["total_disbursed"] or 0,
            "by_origin": by_origin,
            "by_product": by_product,
            "by_officer": by_officer,
        }
