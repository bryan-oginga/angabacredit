"""
GET /api/v1/loans/collateral-register/

Every collateral item across all loans, newest first: what it is, its value, where it is
(custody), and the loan and client it secures.
Filters: ?search= (item, serial/reg/title no., client, loan no.) · ?custody= · ?type= ·
?loan_status=open|closed|written_off · ?account_manager=<staff id>.
?export=xlsx returns every filtered row as Excel.
"""
from django.db.models import Count, Q
from rest_framework import serializers
from rest_framework.generics import ListAPIView
from rest_framework.response import Response

from finance.api.filters import FinancePagination, XlsxExportMixin
from lendpoint.common.permissions.base import HasTenantProfile, IsAuthenticated
from lendpoint.common.scoping import scope_request
from loans.services.custom_fields import collateral_types
from loans.models.loan_application import LoanApplication
from loans.models.loan_collateral import LoanCollateral
from loans.services.collateral_values import CollateralFiguresMixin
from tenant_accounts.permissions.base import can

OPEN = [*LoanApplication.ACTIVE_STATUSES]


def _fig(c, key):
    from loans.models import CollateralType
    from loans.services.collateral_values import figures
    from decimal import Decimal
    value = figures(c, CollateralType.percentages()).get(key)
    return Decimal(value) if value is not None else None


def _id_no(c):
    return c.serial_number or c.registration_number or c.logbook_number or c.chassis_number or ""


class CollateralRegisterSerializer(CollateralFiguresMixin, serializers.ModelSerializer):
    type_label = serializers.CharField(source="get_type_display", read_only=True)
    custody_label = serializers.CharField(source="get_custody_display", read_only=True)
    identifier = serializers.SerializerMethodField()
    loan_id = serializers.IntegerField(source="loan.id", read_only=True)
    loan_ref = serializers.CharField(source="loan.application_ref", read_only=True)
    loan_status = serializers.CharField(source="loan.loan_status", read_only=True)
    loan_outstanding = serializers.DecimalField(source="loan.outstanding_balance", max_digits=14,
                                                decimal_places=2, read_only=True)
    member_id = serializers.IntegerField(source="loan.applicant_id", read_only=True)
    member_name = serializers.CharField(source="loan.applicant.full_name", read_only=True)
    member_phone = serializers.CharField(source="loan.applicant.tenant_user.phone_number", read_only=True)
    account_manager = serializers.SerializerMethodField()
    files = serializers.IntegerField(source="file_count", read_only=True)
    figures = serializers.SerializerMethodField()

    def get_identifier(self, obj):
        return _id_no(obj)

    def get_account_manager(self, obj):
        m = obj.loan.applicant.account_manager
        return m.full_name if m else ""

    class Meta:
        model = LoanCollateral
        fields = ["id", "type", "type_label", "name", "make_model", "identifier", "condition", "valuation",
                  "market_value", "custody", "custody_label", "custody_since", "location", "custom_fields",
                  "sold_on", "sale_price", "loan_id", "loan_ref", "loan_status", "loan_outstanding",
                  "member_id", "member_name", "member_phone", "account_manager", "files", "created_at",
                  "value_new", "forced_sale_value", "figures"]


class CollateralRegisterView(XlsxExportMixin, ListAPIView):
    permission_classes = [IsAuthenticated, HasTenantProfile, can("loans", "view")]
    serializer_class = CollateralRegisterSerializer
    pagination_class = FinancePagination
    export_name = "collateral-register"
    export_title = "Collateral Register"
    export_columns = [
        ("Client", lambda c: c.loan.applicant.full_name),
        ("Phone", lambda c: c.loan.applicant.tenant_user.phone_number or ""),
        ("Loan", lambda c: c.loan.application_ref or ""),
        ("Loan status", lambda c: c.loan.get_loan_status_display()),
        ("Type", lambda c: c.get_type_display()),
        ("Item", lambda c: c.name),
        ("Make / model", lambda c: c.make_model),
        ("Serial / reg / title no.", _id_no),
        ("Condition", lambda c: c.condition),
        ("Valuation", lambda c: c.valuation),
        ("Forced-sale value", lambda c: _fig(c, "forced_sale_estimate")),
        ("Lending limit", lambda c: _fig(c, "lending_limit")),
        ("Market value", lambda c: c.market_value),
        ("Custody", lambda c: c.get_custody_display()),
        ("Custody since", lambda c: c.custody_since),
        ("Location", lambda c: c.location),
        ("Account manager", lambda c: c.loan.applicant.account_manager.full_name
         if c.loan.applicant.account_manager else ""),
    ]

    def get_queryset(self):
        qs = (LoanCollateral.objects
              .select_related("loan", "loan__applicant", "loan__applicant__tenant_user",
                              "loan__applicant__account_manager")
              .annotate(file_count=Count("documents", distinct=True))
              .order_by("-created_at"))
        qs = scope_request(qs, self.request, branch_lookup="loan__branch", officer_lookup="loan__assigned_officer")
        p = self.request.query_params
        if search := (p.get("search") or "").strip():
            qs = qs.filter(Q(name__icontains=search) | Q(serial_number__icontains=search)
                           | Q(registration_number__icontains=search) | Q(logbook_number__icontains=search)
                           | Q(make_model__icontains=search) | Q(loan__application_ref__icontains=search)
                           | Q(loan__applicant__tenant_user__first_name__icontains=search)
                           | Q(loan__applicant__tenant_user__last_name__icontains=search)
                           | Q(loan__applicant__tenant_user__phone_number__icontains=search))
        if custody := p.get("custody"):
            qs = qs.filter(custody=custody)
        if kind := p.get("type"):
            qs = qs.filter(type=kind)
        status = p.get("loan_status")
        if status == "open":
            qs = qs.filter(loan__loan_status__in=OPEN)
        elif status == "closed":
            qs = qs.filter(loan__loan_status=LoanApplication.LoanStatus.CLOSED)
        elif status == "written_off":
            qs = qs.filter(loan__loan_status=LoanApplication.LoanStatus.WRITTEN_OFF)
        manager = p.get("account_manager")
        if manager == "none":
            qs = qs.filter(loan__applicant__account_manager__isnull=True)
        elif manager and manager.isdigit():
            qs = qs.filter(loan__applicant__account_manager_id=int(manager))
        return qs

    def list(self, request, *args, **kwargs):
        response = super().list(request, *args, **kwargs)
        if isinstance(response, Response) and isinstance(response.data, dict):
            response.data["choices"] = {
                "custody": LoanCollateral.Custody.choices,
                "type": [[t["key"], t["label"]] for t in collateral_types(include_inactive=True)],
            }
        return response
