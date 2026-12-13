import logging
from django.db.models import ProtectedError
from rest_framework.generics import CreateAPIView, ListAPIView
from rest_framework import generics, status
from rest_framework.permissions import BasePermission
from rest_framework.response import Response
from loans.models import LoanProduct
from loans.api.serializers.loan_product_serializer import (
    AddLoanProductSerializer,
    LoanProductListViewSerializer,
    LoanProductDetailSerializer,
    UpdateLoanProductSerializer,
)
from lendpoint.common.permissions.base import IsAuthenticated, HasTenantProfile
from tenant_accounts.permissions.base import can

logger = logging.getLogger("loans.products")

class _CAN_SEE_PRODUCTS(BasePermission):
    """loan_products.view — or loans.view/add, since the loan application
    forms and loan pages list products too."""
    def has_permission(self, request, view):
        tu = request.tenant_user
        return (tu.has_module_perm("loan_products", "view")
                or tu.has_module_perm("loans", "view")
                or tu.has_module_perm("loans", "add"))


class AddLoanProductCreateView(CreateAPIView):
    queryset = LoanProduct.objects.all().order_by('-id')
    serializer_class = AddLoanProductSerializer
    permission_classes = [IsAuthenticated, HasTenantProfile, can("loan_products", "add")]

    def perform_create(self, serializer):
        instance = serializer.save()
        try:
            from tenantaudit.utils import log_audit
            log_audit(
                category="loan", action="create", user=self.request.user,
                request=self.request, content_object=instance,
                metadata={"product_name": instance.name, "performed_by_role": getattr(self.request.tenant_user, "role", "unknown")},
            )
        except Exception as exc:
            logger.warning("Audit log failed for loan product create: %s", exc)


class LoanProductListView(ListAPIView):
    queryset = LoanProduct.objects.prefetch_related('categories').order_by('-id')
    serializer_class = LoanProductListViewSerializer
    permission_classes = [IsAuthenticated, HasTenantProfile, _CAN_SEE_PRODUCTS]


class LoanProductDetailView(generics.RetrieveAPIView):
    queryset = LoanProduct.objects.all().order_by('-id')
    serializer_class = LoanProductDetailSerializer
    lookup_field = 'id'
    permission_classes = [IsAuthenticated, HasTenantProfile, _CAN_SEE_PRODUCTS]


class UpdateLoanProductView(generics.UpdateAPIView):
    """
    PATCH  /loan-products/<id>/update/   — partial update
    DELETE /loan-products/<id>/update/   — delete (blocked if loans reference this product)
    """
    queryset = LoanProduct.objects.all().order_by('-id')
    serializer_class = UpdateLoanProductSerializer
    lookup_field = 'id'
    permission_classes = [IsAuthenticated, HasTenantProfile, can("loan_products", PATCH="change", PUT="change", DELETE="delete")]

    def perform_update(self, serializer):
        instance = serializer.save()
        try:
            from tenantaudit.utils import log_audit
            log_audit(
                category="loan", action="update", user=self.request.user,
                request=self.request, content_object=instance,
                metadata={"product_name": instance.name, "performed_by_role": getattr(self.request.tenant_user, "role", "unknown")},
            )
        except Exception as exc:
            logger.warning("Audit log failed for loan product update: %s", exc)

    # ── DELETE ─────────────────────────────────────────────────────────────────
    def delete(self, request, *args, **kwargs):
        product = self.get_object()
        name = product.name

        # loan_application.loan_product is on_delete=PROTECT — a product with
        # any linked loans (of any status) can never be hard-deleted. Catch it
        # up front for a clean message instead of surfacing a 500/ProtectedError.
        if product.loans.exists():
            return Response(
                {
                    "success": False,
                    "readable": f"'{name}' cannot be deleted — it has loan applications linked to it. Deactivate it instead to stop new applications.",
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            product.delete()
        except ProtectedError:
            return Response(
                {
                    "success": False,
                    "readable": f"'{name}' cannot be deleted — it is still referenced by existing records. Deactivate it instead.",
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            from tenantaudit.utils import log_audit
            log_audit(
                category="loan", action="delete", user=request.user,
                request=request,
                metadata={"product_name": name, "performed_by_role": getattr(request.tenant_user, "role", "unknown")},
            )
        except Exception as exc:
            logger.warning("Audit log failed for loan product delete: %s", exc)

        logger.info("🗑️ Loan product '%s' deleted by %s", name, request.user.email)
        return Response({"success": True, "message": f"Loan product '{name}' deleted."}, status=status.HTTP_200_OK)