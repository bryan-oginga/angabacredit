from django.db.models import Q, Sum
from django.utils import timezone
from django.utils.dateparse import parse_date
from rest_framework.generics import ListCreateAPIView, RetrieveUpdateDestroyAPIView, get_object_or_404
from rest_framework.pagination import PageNumberPagination
from rest_framework.parsers import MultiPartParser, FormParser, JSONParser
from rest_framework.response import Response
from rest_framework.views import APIView

from expenses.models import Expense, ExpenseCategory
from expenses.api.serializers.expense_serializer import (
    ExpenseCategorySerializer, ExpenseSerializer, RecordExpenseSerializer,
)
from expenses.api.permissions import ExpensePermission
from finance.services import accounting_service
from tenant_accounts.permissions.base import can
from lendpoint.common.permissions.base import IsAuthenticated, HasTenantProfile, requires_feature
from lendpoint.common.scoping import scope_request, scope_to_branch, EXPENSE_LOOKUPS
from expenses.services.expense_branch import branch_locked, resolve_expense_branch


def _performed_by(request):
    return getattr(request.user, "email", None) or getattr(request.user, "username", None) or str(request.user)


class ExpensePagination(PageNumberPagination):
    """
    Same 20-per-page default as the project-wide setting, but exposes
    `page_size` so the PDF export can request the full filtered set in one
    request instead of only ever getting page 1 (default PageNumberPagination
    silently ignores an unrecognized page_size param).
    """
    page_size = 20
    page_size_query_param = "page_size"
    max_page_size = 100000


def _filtered_queryset(request):
    """
    Shared by the list endpoint and the stats endpoint so the stat tiles
    always reflect the same category/month/date-range/search filters the
    list is currently showing, instead of drifting from a paginated page.
    """
    qs = scope_request(Expense.objects.select_related("category", "branch").all(), request, **EXPENSE_LOOKUPS)
    category_id = request.query_params.get("category")
    start_date = parse_date(request.query_params.get("start_date", "") or "")
    end_date = parse_date(request.query_params.get("end_date", "") or "")
    month = request.query_params.get("month")  # "YYYY-MM" convenience filter
    search = request.query_params.get("search")

    if category_id:
        qs = qs.filter(category_id=category_id)
    if month:
        try:
            year_str, month_str = month.split("-")
            qs = qs.filter(incurred_on__year=int(year_str), incurred_on__month=int(month_str))
        except (ValueError, AttributeError):
            pass
    if start_date:
        qs = qs.filter(incurred_on__gte=start_date)
    if end_date:
        qs = qs.filter(incurred_on__lte=end_date)
    if search:
        qs = qs.filter(Q(category__name__icontains=search) | Q(description__icontains=search))

    return qs


class ExpenseCategoryListCreateView(ListCreateAPIView):
    queryset = ExpenseCategory.objects.all().order_by("name")
    serializer_class = ExpenseCategorySerializer
    permission_classes = [IsAuthenticated, HasTenantProfile, requires_feature("accounting"), can("expenses", GET="view", POST="add")]


class ExpenseListCreateView(ListCreateAPIView):
    permission_classes = [IsAuthenticated, HasTenantProfile, requires_feature("accounting"), can("expenses", GET="view", POST="add")]
    parser_classes = [MultiPartParser, FormParser, JSONParser]
    pagination_class = ExpensePagination

    def get_serializer_class(self):
        return RecordExpenseSerializer if self.request.method == "POST" else ExpenseSerializer

    def get_queryset(self):
        return _filtered_queryset(self.request)

    def perform_create(self, serializer):
        # Every expense belongs to a branch — see expenses.services.expense_branch.
        branch = resolve_expense_branch(self.request, serializer.validated_data.get("branch"))
        serializer.save(recorded_by=_performed_by(self.request), branch=branch)


class ExpenseDefaultBranchView(APIView):
    """The branch a new expense will be recorded to, and whether the recorder may change it."""
    permission_classes = [IsAuthenticated, HasTenantProfile, requires_feature("accounting"), can("expenses", "add")]

    def get(self, request):
        branch = resolve_expense_branch(request)
        return Response({"id": branch.id, "name": branch.name,
                         "locked": branch_locked(getattr(request.user, "tenant_profile", None))})


class ExpenseStatsView(APIView):
    """Aggregate totals over the filtered (not paginated) expense set."""
    permission_classes = [IsAuthenticated, HasTenantProfile, requires_feature("accounting"), can("expenses", "view")]

    def get(self, request):
        qs = _filtered_queryset(request)
        return Response({
            "total_amount": qs.aggregate(total=Sum("amount"))["total"] or 0,
            "entries": qs.count(),
            "pending_approval": qs.filter(approved=False).count(),
        })


class ExpenseDetailView(RetrieveUpdateDestroyAPIView):
    """GET/PATCH/PUT/DELETE a single expense — edit and delete for tenant admins."""
    lookup_field = "id"
    permission_classes = [IsAuthenticated, HasTenantProfile, requires_feature("accounting"), ExpensePermission]
    parser_classes = [MultiPartParser, FormParser, JSONParser]

    def get_queryset(self):
        tenant_user = getattr(self.request.user, "tenant_profile", None)
        return scope_to_branch(Expense.objects.select_related("category", "branch"), tenant_user, **EXPENSE_LOOKUPS)

    def get_serializer_class(self):
        return RecordExpenseSerializer if self.request.method in ("PUT", "PATCH") else ExpenseSerializer

    # Double-entry books follow edits/deletes of approved expenses (no-op unless enabled).
    def perform_update(self, serializer):
        extra = {}
        if "branch" in serializer.validated_data or serializer.instance.branch_id is None:
            picked = serializer.validated_data.get("branch", serializer.instance.branch)
            extra["branch"] = resolve_expense_branch(self.request, picked)
        expense = serializer.save(**extra)
        if expense.approved:
            accounting_service.hook_expense_saved(expense)

    def perform_destroy(self, instance):
        expense_id, was_approved = instance.pk, instance.approved
        instance.delete()
        if was_approved:
            accounting_service.hook_expense_deleted(expense_id)


class ExpenseApproveView(APIView):
    permission_classes = [IsAuthenticated, HasTenantProfile, requires_feature("accounting"), can("expenses", "approve")]

    def post(self, request, id):
        tenant_user = getattr(request.user, "tenant_profile", None)
        expense = get_object_or_404(scope_to_branch(Expense.objects.all(), tenant_user, **EXPENSE_LOOKUPS), pk=id)
        if expense.approved:
            return Response({"detail": "Expense is already approved."}, status=400)

        expense.approved = True
        expense.approved_by = _performed_by(request)
        expense.approved_at = timezone.now()
        expense.save(update_fields=["approved", "approved_by", "approved_at"])
        accounting_service.hook_expense_saved(expense)

        return Response(ExpenseSerializer(expense).data)
