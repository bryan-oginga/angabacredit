"""
POST /api/v1/loans/loan-applications/<pk>/upfront-fee/
    {amount, receipt?, method? (MPESA/BANK/CASH), received_at?, suspense_item?}

Record a processing fee the client paid before their loan is disbursed
(loans.services.upfront_fee) — cash at the office, or a paybill payment that
landed on Reconciliation → Unmatched payments (pass suspense_item to take it
from there instead of counting the money twice).
"""
from django.core.exceptions import ValidationError
from django.shortcuts import get_object_or_404
from rest_framework import serializers, status
from rest_framework.response import Response
from rest_framework.views import APIView

from lendpoint.common.permissions.base import IsAuthenticated, HasTenantProfile
from loans.api.permissions.loan_permissions import CanViewLoan
from loans.models.loan_application import LoanApplication
from loans.services import upfront_fee
from tenant_accounts.permissions.base import can


class UpfrontFeeSerializer(serializers.Serializer):
    amount = serializers.DecimalField(max_digits=14, decimal_places=2, required=False)
    receipt = serializers.CharField(required=False, allow_blank=True, max_length=64)
    method = serializers.ChoiceField(choices=["MPESA", "AIRTEL", "BANK", "CASH"], required=False, default="MPESA")
    received_at = serializers.DateTimeField(required=False, allow_null=True)
    suspense_item = serializers.IntegerField(required=False, allow_null=True)


class UpfrontFeeView(APIView):
    permission_classes = [IsAuthenticated, HasTenantProfile, can("loans", "repay"), CanViewLoan]

    def get(self, request, pk):
        loan = get_object_or_404(LoanApplication, pk=pk)
        self.check_object_permissions(request, loan)
        return Response(upfront_fee.status(loan))

    def post(self, request, pk):
        loan = get_object_or_404(LoanApplication, pk=pk)
        self.check_object_permissions(request, loan)
        s = UpfrontFeeSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        d = s.validated_data
        item = None
        if d.get("suspense_item"):
            from finance.models.reconciliation import SuspenseItem
            item = get_object_or_404(SuspenseItem, pk=d["suspense_item"], status=SuspenseItem.Status.OPEN)
        amount = item.amount if item else d.get("amount")
        if not amount:
            return Response({"amount": ["Enter the amount paid."]}, status=status.HTTP_400_BAD_REQUEST)
        try:
            upfront_fee.record_payment(
                loan, amount, receipt=(item.receipt if item else d.get("receipt", "")),
                method="MPESA" if item else d.get("method", "MPESA"),
                received_at=(item.received_at if item else d.get("received_at")),
                source="suspense" if item else "manual", suspense_item=item,
                recorded_by=getattr(request.tenant_user, "full_name", "") or str(request.user),
            )
        except ValidationError as e:
            return Response({"detail": e.messages[0]}, status=status.HTTP_400_BAD_REQUEST)
        try:
            from tenantaudit.utils import log_loan_action
            log_loan_action(user=request.user, action="update", loan=loan, request=request,
                            metadata={"upfront_fee": str(amount), "receipt": d.get("receipt", "")})
        except Exception:
            pass
        return Response(upfront_fee.status(loan), status=status.HTTP_201_CREATED)
