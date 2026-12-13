from loans.api.serializers.loan_detail_serializer import LoanApplicationDetailSerializer
from rest_framework import generics, permissions
from loans.models.loan_application import LoanApplication
from loans.api.permissions.loan_permissions import CanViewLoan
from tenant_accounts.permissions.base import can


class LoanApplicationDetailView(generics.RetrieveAPIView):
    queryset = LoanApplication.objects.select_related(
        "applicant",
        "applicant__tenant_user",
        "loan_product",
        "rolled_over_from",
        "sub_status",
    ).prefetch_related("audit_logs", "mpesa_b2c_transactions", "guarantors")
    serializer_class = LoanApplicationDetailSerializer
    lookup_field = 'id'
    permission_classes = [
        permissions.IsAuthenticated,
        can("loans", "view"),
        CanViewLoan,
    ]