"""
Other income — money from outside lending (insurance commission, brokerage
fees, sales commission…). Same permissions as Expenses.

    GET/POST  /api/v1/expenses/income-categories/
    GET/POST  /api/v1/expenses/other-income/?start_date&end_date&category&search
    GET       /api/v1/expenses/other-income/stats/
    GET/PATCH/DELETE /api/v1/expenses/other-income/<id>/
"""
from django.db.models import Q, Sum
from rest_framework import serializers
from rest_framework.generics import ListCreateAPIView, RetrieveUpdateDestroyAPIView
from rest_framework.pagination import PageNumberPagination
from rest_framework.response import Response
from rest_framework.views import APIView

from expenses.api.permissions import ExpensePermission
from expenses.models import IncomeCategory, OtherIncome
from expenses.services import other_income
from lendpoint.common.permissions.base import HasTenantProfile, IsAuthenticated, requires_feature
from tenant_accounts.permissions.base import can


class IncomeCategorySerializer(serializers.ModelSerializer):
    class Meta:
        model = IncomeCategory
        fields = ["id", "name", "description"]


class OtherIncomeSerializer(serializers.ModelSerializer):
    category_name = serializers.CharField(source="category.name", read_only=True)
    received_into_label = serializers.CharField(source="get_received_into_display", read_only=True)
    # The client it came from (e.g. a registration fee), when there is one.
    member_name = serializers.CharField(source="member.full_name", read_only=True, default=None)

    class Meta:
        model = OtherIncome
        fields = ["id", "category", "category_name", "amount", "received_on", "received_into",
                  "received_into_label", "reference", "description", "recorded_by", "created_at",
                  "member", "member_name"]
        read_only_fields = ["recorded_by", "created_at", "member"]

    def validate_amount(self, value):
        if value <= 0:
            raise serializers.ValidationError("Amount must be more than zero.")
        return value


class _Pages(PageNumberPagination):
    page_size = 20
    page_size_query_param = "page_size"
    max_page_size = 100000  # Export pulls the whole filtered set


def _filtered(request):
    from lendpoint.common.scoping import scope_request
    # Branch staff see their branch's income only (and the admin branch switcher applies), like expenses.
    qs = scope_request(OtherIncome.objects.select_related("category"), request, branch_lookup="branch", officer_lookup=None)
    p = request.query_params
    if p.get("start_date"):
        qs = qs.filter(received_on__gte=p["start_date"])
    if p.get("end_date"):
        qs = qs.filter(received_on__lte=p["end_date"])
    if p.get("category"):
        qs = qs.filter(category_id=p["category"])
    if p.get("search"):
        s = p["search"]
        qs = qs.filter(Q(category__name__icontains=s) | Q(description__icontains=s) | Q(reference__icontains=s))
    return qs


def _who(request):
    tu = getattr(request.user, "tenant_profile", None)
    return (f"{tu.first_name} {tu.last_name}".strip() if tu else "") or str(request.user)


PERMS = [IsAuthenticated, HasTenantProfile, requires_feature("accounting")]


class IncomeCategoryListCreateView(ListCreateAPIView):
    queryset = IncomeCategory.objects.all()
    serializer_class = IncomeCategorySerializer
    pagination_class = None
    permission_classes = PERMS + [can("expenses", GET="view", POST="add")]


class OtherIncomeListCreateView(ListCreateAPIView):
    serializer_class = OtherIncomeSerializer
    pagination_class = _Pages
    permission_classes = PERMS + [can("expenses", GET="view", POST="add")]

    def get_queryset(self):
        return _filtered(self.request)

    def perform_create(self, serializer):
        tu = getattr(self.request.user, "tenant_profile", None)
        income = serializer.save(recorded_by=_who(self.request), branch=getattr(tu, "branch", None))
        other_income.saved(income)


class OtherIncomeStatsView(APIView):
    permission_classes = PERMS + [can("expenses", "view")]

    def get(self, request):
        qs = _filtered(request)
        by_category = list(qs.values("category__name").annotate(total=Sum("amount")).order_by("-total"))
        return Response({
            "total_amount": qs.aggregate(t=Sum("amount"))["t"] or 0,
            "entries": qs.count(),
            "by_category": [{"category": r["category__name"], "total": r["total"]} for r in by_category],
        })


class OtherIncomeDetailView(RetrieveUpdateDestroyAPIView):
    lookup_field = "id"
    queryset = OtherIncome.objects.select_related("category")
    serializer_class = OtherIncomeSerializer
    permission_classes = PERMS + [ExpensePermission]

    def get_queryset(self):
        # Branch staff can only open/edit/delete their own branch's income.
        from lendpoint.common.scoping import scope_to_branch
        return scope_to_branch(OtherIncome.objects.select_related("category"),
                               getattr(self.request.user, "tenant_profile", None),
                               branch_lookup="branch", officer_lookup=None)

    def perform_update(self, serializer):
        income = serializer.save()
        other_income.saved(income)
        if income.member_id:
            from members.services.registration_fee import recheck
            recheck(income.member)

    def perform_destroy(self, instance):
        from django.db import transaction
        income_id, member, suspense_id = instance.pk, instance.member, instance.suspense_item_id
        with transaction.atomic():
            instance.delete()
            other_income.deleted(income_id)
            if member is not None:
                # A registration fee payment taken back: the fee is owed again,
                # and an unmatched payment it came from is back on that list.
                from members.services.registration_fee import recheck, reopen_suspense
                reopen_suspense(suspense_id)
                recheck(member)
