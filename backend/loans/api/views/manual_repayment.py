# loans/api/views/manual_repayment.py
import logging

from django.shortcuts import get_object_or_404
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from loans.api.serializers.manual_repayment_serializer import ManualRepaymentSerializer
from loans.models.loan_application import LoanApplication
from loans.services.manual_repayment_service import (
    REPAYABLE_STATUSES, DuplicateRepayment, RepaymentNotAllowed, record_manual_repayment,
)
from loans.services.repayment_approval import ApprovalError, approval_required, submit_repayment
from lendpoint.common.permissions.base import IsAuthenticated, HasTenantProfile
from loans.api.permissions.loan_permissions import CanViewLoan
from tenant_accounts.permissions.base import can

from loans.services.manual_repayment_service import mpesa_code_required

logger = logging.getLogger("loans.manual_repayment")


class ManualRepaymentAPIView(APIView):
    permission_classes = [IsAuthenticated, HasTenantProfile, can("loans", "repay"), CanViewLoan]

    def post(self, request, pk):
        loan = get_object_or_404(LoanApplication, pk=pk)
        self.check_object_permissions(request, loan)

        if loan.loan_status not in REPAYABLE_STATUSES:
            return Response(
                {"detail": f"Cannot record repayment for a loan with status '{loan.loan_status}'. "
                           f"Loan must be Disbursed or Active."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        serializer = ManualRepaymentSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        data = serializer.validated_data
        if data["payment_method"] == "mpesa" and not (data.get("reference") or "").strip() and mpesa_code_required():
            return Response({"detail": "Enter the mobile money transaction code.",
                             "reference": ["Enter the mobile money transaction code."]},
                            status=status.HTTP_400_BAD_REQUEST)
        performed_by = (
            getattr(request.user, "email", None)
            or getattr(request.user, "username", None)
            or str(request.user)
        )

        tenant_user = getattr(request.user, "tenant_profile", None)
        if approval_required(tenant_user):
            try:
                pending = submit_repayment(
                    loan=loan,
                    amount=data["amount"],
                    payment_date=data["payment_date"],
                    payment_method=data["payment_method"],
                    reference=data.get("reference", "") or "",
                    notes=data.get("notes", "") or "",
                    tenant_user=tenant_user,
                    label=performed_by,
                )
            except (RepaymentNotAllowed, ApprovalError) as exc:
                return Response({"detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
            return Response(
                {
                    "pending_approval":    True,
                    "pending_id":          pending.pk,
                    "detail":              "Repayment recorded and sent for approval. It will post to the "
                                           "loan once approved.",
                    "loan_status":         loan.loan_status,
                    "outstanding_balance": str(loan.outstanding_balance),
                    "is_closed":           False,
                },
                status=status.HTTP_202_ACCEPTED,
            )

        try:
            loan = record_manual_repayment(
                loan=loan,
                amount=data["amount"],
                payment_date=data["payment_date"],
                payment_method=data["payment_method"],
                reference=data.get("reference", "") or "",
                notes=data.get("notes", "") or "",
                performed_by=performed_by,
                reject_duplicate_reference=True,   # an M-Pesa receipt / bank ref pays once
            )
        except DuplicateRepayment as exc:
            return Response({"detail": str(exc), "reference": ["This reference already exists."],
                             "code": "DUPLICATE_REFERENCE"}, status=status.HTTP_409_CONFLICT)
        except RepaymentNotAllowed as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)

        return Response(
            {
                "loan_status":        loan.loan_status,
                "outstanding_balance": str(loan.outstanding_balance),
                "is_closed":          loan.loan_status == LoanApplication.LoanStatus.CLOSED,
            },
            status=status.HTTP_200_OK,
        )
