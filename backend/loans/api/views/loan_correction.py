from django.core.exceptions import ValidationError
from django.shortcuts import get_object_or_404
from rest_framework import status
from rest_framework.permissions import BasePermission
from rest_framework.response import Response
from rest_framework.views import APIView

from lendpoint.common.permissions.base import HasTenantProfile, IsAuthenticated
from loans.api.permissions.loan_permissions import CanViewLoan
from loans.models.loan_application import LoanApplication
from loans.services.loan_correction import return_for_correction


class CanCorrectApproved(BasePermission):
    """Admins, unless the right was taken away from them (ADMIN_RIGHTS)."""
    message = "Only an admin with the right to correct approved loans can do this."

    def has_permission(self, request, view):
        me = getattr(request.user, "tenant_profile", None)
        return bool(me and me.role == "business_admin" and me.has_module_perm("loans", "correct_approved"))


class ReturnForCorrectionAPIView(APIView):
    """PATCH /loan-applications/<pk>/return-for-correction/ {"reason"}: Approved → Pending, to edit and re-approve."""
    permission_classes = [IsAuthenticated, HasTenantProfile, CanCorrectApproved, CanViewLoan]

    def patch(self, request, pk):
        loan = get_object_or_404(LoanApplication, pk=pk)
        self.check_object_permissions(request, loan)
        try:
            loan = return_for_correction(loan, reason=str(request.data.get("reason") or ""),
                                         performed_by=request.user.email or str(request.user))
        except ValidationError as e:
            return Response({"detail": " ".join(e.messages)}, status=status.HTTP_400_BAD_REQUEST)
        return Response({"id": loan.pk, "loan_status": loan.loan_status})
