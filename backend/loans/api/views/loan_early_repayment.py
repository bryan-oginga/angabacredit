# loans/api/views/loan_early_repayment.py
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status
from django.shortcuts import get_object_or_404
from django.core.exceptions import ValidationError

from loans.models.loan_application import LoanApplication
from loans.services.early_repayment_service import EarlyRepaymentService
from lendpoint.common.permissions.base import IsAuthenticated, HasTenantProfile
from loans.api.permissions.loan_permissions import CanViewLoan
from tenant_accounts.permissions.loans import LoanChangePermission
from settings.utils import tenant_currency_code as _cur


class EarlyRepaymentDiscountAPIView(APIView):
    permission_classes = [IsAuthenticated, HasTenantProfile, LoanChangePermission, CanViewLoan]

    def post(self, request, pk):
        """
        POST /api/loans/loan-applications/<pk>/early-repayment-discount/

        Applies an early repayment discount to the loan's outstanding balance.
        The discount rate and minimum-days eligibility are configured on the loan product.
        """
        loan = get_object_or_404(LoanApplication, pk=pk)
        self.check_object_permissions(request, loan)
        performed_by = request.user.email if request.user.is_authenticated else None

        try:
            discount = EarlyRepaymentService.apply_discount(loan, performed_by=performed_by)
        except ValidationError as exc:
            return Response({"detail": exc.message}, status=status.HTTP_400_BAD_REQUEST)

        loan.refresh_from_db(fields=["outstanding_balance"])
        return Response(
            {
                "detail": f"Early repayment discount of {_cur()} {discount} applied.",
                "discount_applied": str(discount),
                "outstanding_balance": str(loan.outstanding_balance),
            },
            status=status.HTTP_200_OK,
        )
