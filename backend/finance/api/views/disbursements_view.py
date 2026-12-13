from rest_framework.generics import ListAPIView
from finance.api.serializers.disbursements_serializer import DisbursementListSerializer
from finance.models.general_ledger import GeneralLedger
from lendpoint.common.permissions.base import IsAuthenticated, HasTenantProfile
from tenant_accounts.permissions.base import can
from lendpoint.common.scoping import scope_request, GL_LOOKUPS
from finance.api.filters import FinancePagination, XlsxExportMixin, filter_ledger, loan_ref, member_name

MANUAL_ORIGINS = ["manual", "bulk_import"]


class DisbursementListAPIView(XlsxExportMixin, ListAPIView):
    export_name = "disbursements"
    export_title = "Disbursements"
    export_columns = [
        ("Client ID", lambda e: e.member.membership_number if e.member else ""),
        ("Client", member_name),
        ("Phone", lambda e: e.member.phone_number if e.member else ""),
        ("Loan Ref", loan_ref),
        ("Amount", lambda e: e.amount),
        ("Transaction Code", lambda e: e.payment_reference),
        ("Source", lambda e: "Manual" if e.ledger_origin in MANUAL_ORIGINS else "Mobile money / system"),
        ("Completed At", lambda e: e.transaction_date),
    ]
    serializer_class = DisbursementListSerializer
    permission_classes = [IsAuthenticated, HasTenantProfile, can("finance", "view_disbursements")]
    pagination_class = FinancePagination

    def get_queryset(self):
        qs = (
            GeneralLedger.objects.filter(
                transaction_type=GeneralLedger.TransactionType.DISBURSEMENT,
                entry_type=GeneralLedger.EntryType.DEBIT,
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
        if source == "manual":
            qs = qs.filter(ledger_origin__in=MANUAL_ORIGINS)
        elif source == "mpesa":
            qs = qs.exclude(ledger_origin__in=MANUAL_ORIGINS)
        return qs
