from rest_framework.generics import ListAPIView
from finance.models.general_ledger import GeneralLedger
from finance.api.serializers.repayments_serializer import RepaymentListSerializer
from lendpoint.common.permissions.base import IsAuthenticated, HasTenantProfile
from tenant_accounts.permissions.base import can
from lendpoint.common.scoping import scope_request, GL_LOOKUPS
from finance.api.filters import FinancePagination, XlsxExportMixin, filter_ledger, loan_ref, member_name


class RepaymentListAPIView(XlsxExportMixin, ListAPIView):
    export_name = "repayments"
    export_title = "Repayments"
    export_columns = [
        ("Created At", lambda e: e.created_at),
        ("Client", member_name),
        ("Phone", lambda e: e.member.phone_number if e.member else ""),
        ("Amount", lambda e: e.amount),
        ("Transaction Code", lambda e: e.mpesa_receipt or ""),
        ("Reference", lambda e: e.reference or ""),
        ("Loan", loan_ref),
        ("Source", lambda e: "Manual" if e.transaction_type == GeneralLedger.TransactionType.MANUAL_REPAYMENT else "Mobile money"),
    ]
    serializer_class = RepaymentListSerializer
    permission_classes = [IsAuthenticated, HasTenantProfile, can("finance", "view_repayments")]
    pagination_class = FinancePagination

    def get_queryset(self):
        qs = (
            GeneralLedger.objects.filter(
                transaction_type__in=[
                    GeneralLedger.TransactionType.REPAYMENT,
                    GeneralLedger.TransactionType.MANUAL_REPAYMENT,
                ],
                entry_type=GeneralLedger.EntryType.CREDIT,
            )
            .select_related("member", "member__tenant_user", "loan_application")
            .order_by("-transaction_date")
        )

        tenant_user = getattr(self.request.user, "tenant_profile", None)
        if tenant_user is not None and tenant_user.role == "member":
            qs = qs.filter(member__tenant_user=tenant_user)
        else:
            qs = scope_request(qs, self.request, **GL_LOOKUPS)

        params = self.request.query_params
        qs = filter_ledger(qs, params)
        source = params.get("source")
        if source == "mpesa":
            qs = qs.filter(transaction_type=GeneralLedger.TransactionType.REPAYMENT)
        elif source == "manual":
            qs = qs.filter(transaction_type=GeneralLedger.TransactionType.MANUAL_REPAYMENT)
        return qs

