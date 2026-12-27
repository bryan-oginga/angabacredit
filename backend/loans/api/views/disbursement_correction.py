"""
PATCH /api/v1/loans/loan-applications/<pk>/disbursement/
    {date?, payment_reference?, payment_method?: mpesa|bank|cash, payment_account?, reason}

POST /api/v1/loans/loan-applications/<pk>/disbursement/undo/  {reason}
    Take back a payout recorded by mistake; the loan goes back to Approved.

Business admins fix how a payout was recorded by hand (loans.services.disbursement_correction).
"""
from django.core.exceptions import ValidationError
from django.shortcuts import get_object_or_404
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from lendpoint.common.permissions.base import HasTenantProfile, IsAuthenticated
from loans.api.permissions.loan_permissions import CanViewLoan
from loans.models.loan_application import LoanApplication
from loans.services.disbursement_correction import correct, undo
from tenant_accounts.permissions.loans import LoanDisbursePermission


class CorrectDisbursementView(APIView):
    permission_classes = [IsAuthenticated, HasTenantProfile, LoanDisbursePermission, CanViewLoan]
    throttle_scope = "staff_write"

    def patch(self, request, pk):
        loan = get_object_or_404(LoanApplication, pk=pk)
        self.check_object_permissions(request, loan)
        me = request.user.tenant_profile
        if me.role != "business_admin":
            return Response({"detail": "Only a business admin can correct a disbursement."},
                            status=status.HTTP_403_FORBIDDEN)

        def text(key):
            value = request.data.get(key)
            return None if value is None else str(value)
        try:
            loan = correct(loan, date=text("date"), reference=text("payment_reference"),
                           method=text("payment_method"), account=text("payment_account"),
                           reason=text("reason"), corrected_by=me.full_name)
        except ValidationError as e:
            return Response({"detail": " ".join(e.messages)}, status=status.HTTP_400_BAD_REQUEST)
        return Response({"due_date": loan.due_date, "disbursement_date": loan.disbursement_date,
                         "disbursement_reference": loan.disbursement_reference})


class UndoDisbursementView(APIView):
    permission_classes = [IsAuthenticated, HasTenantProfile, LoanDisbursePermission, CanViewLoan]
    throttle_scope = "staff_write"

    def post(self, request, pk):
        loan = get_object_or_404(LoanApplication, pk=pk)
        self.check_object_permissions(request, loan)
        me = request.user.tenant_profile
        if me.role != "business_admin":
            return Response({"detail": "Only a business admin can undo a disbursement."},
                            status=status.HTTP_403_FORBIDDEN)
        try:
            loan = undo(loan, reason=str(request.data.get("reason") or ""), undone_by=me.full_name)
        except ValidationError as e:
            return Response({"detail": " ".join(e.messages)}, status=status.HTTP_400_BAD_REQUEST)
        return Response({"loan_status": loan.loan_status})
