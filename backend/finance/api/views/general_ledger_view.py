from rest_framework.generics import ListAPIView
from finance.api.serializers.general_ledger_serializer import GeneralLedgerSerializer
from finance.models.general_ledger import GeneralLedger
from lendpoint.common.permissions.base import IsAuthenticated, HasTenantProfile
from tenant_accounts.permissions.base import can
from lendpoint.common.scoping import scope_request, GL_LOOKUPS
from finance.api.filters import FinancePagination, XlsxExportMixin, filter_ledger, loan_ref, member_name


class GeneralLedgerListAPIView(XlsxExportMixin, ListAPIView):
    pagination_class = FinancePagination
    export_name = "ledger"
    export_title = "Ledger"
    export_columns = [
        ("Date", lambda e: e.transaction_date),
        ("Client", member_name),
        ("Loan", loan_ref),
        ("Type", lambda e: e.get_transaction_type_display()),
        ("Money In", lambda e: e.amount if e.entry_type == GeneralLedger.EntryType.CREDIT else None),
        ("Money Out", lambda e: e.amount if e.entry_type != GeneralLedger.EntryType.CREDIT else None),
        ("Receipt", lambda e: e.mpesa_receipt or ""),
        ("Description", lambda e: e.description or ""),
    ]
    serializer_class = GeneralLedgerSerializer
    permission_classes = [IsAuthenticated, HasTenantProfile, can("finance", "view_all")]

    def get_queryset(self):
        qs = GeneralLedger.objects.select_related("member", "member__tenant_user", "loan_application").order_by('-created_at')

        tenant_user = getattr(self.request.user, "tenant_profile", None)
        if tenant_user is not None and tenant_user.role == "member":
            qs = qs.filter(member__tenant_user=tenant_user)
        else:
            qs = scope_request(qs, self.request, **GL_LOOKUPS)

        loan_application = self.request.query_params.get('loan_application')
        member = self.request.query_params.get('member')
        if loan_application:
            qs = qs.filter(loan_application_id=loan_application)
        if member:
            qs = qs.filter(member_id=member)

        # ?search=, ?date_from=/?date_to= and ?direction=in|out (Loan Ledger filters).
        params = self.request.query_params
        qs = filter_ledger(qs, params)
        direction = params.get("direction")
        if direction == "in":
            qs = qs.filter(entry_type=GeneralLedger.EntryType.CREDIT)
        elif direction == "out":
            qs = qs.filter(entry_type=GeneralLedger.EntryType.DEBIT)
        return qs
