# loans/api/views/approve_loan_view.py
import logging
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status
from django.shortcuts import get_object_or_404
from django.core.exceptions import ValidationError

from loans.models.loan_application import LoanApplication
from loans.services.approval_service import LoanApprovalService
from loans.api.serializers.approve_loan_serializer import ApproveLoanSerializer
from lendpoint.common.permissions.base import IsAuthenticated, HasTenantProfile
from loans.api.permissions.loan_permissions import CanViewLoan
from tenant_accounts.permissions.loans import LoanApprovePermission

logger = logging.getLogger("loans.approval")


class ApproveLoanAPIView(APIView):
    permission_classes = [IsAuthenticated, HasTenantProfile, LoanApprovePermission, CanViewLoan]
    throttle_scope = "staff_write"

    def patch(self, request, pk):
        loan = get_object_or_404(LoanApplication, pk=pk)
        # branch/officer scoping — a branch_manager/loan_officer confined to
        # one branch must not be able to approve another branch's loan by pk.
        self.check_object_permissions(request, loan)

        try:
            approved_loan = LoanApprovalService.approve(loan, approved_by=request.tenant_user,
                                                         approval_date=request.data.get("approval_date"))
        except ValidationError as e:
            return Response({"detail": " ".join(e.messages)}, status=status.HTTP_400_BAD_REQUEST)

        # Audit
        try:
            from tenantaudit.utils import log_loan_action
            log_loan_action(
                user=request.user,
                action="approve",
                loan=approved_loan,
                request=request,
                metadata={
                    "loan_ref": approved_loan.application_ref,
                    "principal": str(approved_loan.principal_amount),
                    "performed_by_role": getattr(request.tenant_user, "role", "unknown"),
                },
            )
        except Exception as exc:
            logger.warning("Audit log failed for loan approval %s: %s", pk, exc)

        serializer = ApproveLoanSerializer(approved_loan)
        return Response(serializer.data, status=status.HTTP_200_OK)
