"""
GET  /api/v1/loans/loan-applications/<pk>/extend/?days=30&rate=30  → preview (defaults: the product's)
POST /api/v1/loans/loan-applications/<pk>/extend/  {"days": 30, "rate": 30}  → extend the term
"""
from decimal import Decimal

from django.core.exceptions import ValidationError as DjangoValidationError
from django.shortcuts import get_object_or_404
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from lendpoint.common.permissions.base import HasTenantProfile, IsAuthenticated
from loans.api.permissions.loan_permissions import CanViewLoan
from loans.models.loan_application import LoanApplication
from loans.services import loan_extension
from tenant_accounts.permissions.base import can


def _defaults(loan, data):
    product = loan.loan_product
    days = data.get("days") or product.extension_days
    rate = data.get("rate") if data.get("rate") not in (None, "") else product.extension_rate
    if not days or rate is None:
        raise DjangoValidationError("Give the new term in days and its rate (this product has no default).")
    return int(days), Decimal(str(rate))


class LoanExtensionView(APIView):
    permission_classes = [IsAuthenticated, HasTenantProfile, can("loans", GET="view", POST="change"), CanViewLoan]

    def get(self, request, pk):
        loan = get_object_or_404(LoanApplication.objects.select_related("loan_product"), pk=pk)
        self.check_object_permissions(request, loan)
        try:
            p = loan_extension.preview(loan, *_defaults(loan, request.query_params))
        except DjangoValidationError as exc:
            return Response({"detail": " ".join(exc.messages)}, status=status.HTTP_400_BAD_REQUEST)
        return Response({k: str(v) for k, v in p.items()})

    def post(self, request, pk):
        loan = get_object_or_404(LoanApplication.objects.select_related("loan_product"), pk=pk)
        self.check_object_permissions(request, loan)
        try:
            days, rate = _defaults(loan, request.data)
            loan = loan_extension.extend(loan, days=days, rate=rate,
                                         performed_by=getattr(request.user, "email", "") or str(request.user))
        except DjangoValidationError as exc:
            return Response({"detail": " ".join(exc.messages)}, status=status.HTTP_400_BAD_REQUEST)
        return Response({"due_date": str(loan.due_date), "interest_rate": str(loan.interest_rate),
                         "outstanding_balance": str(loan.outstanding_balance)})
