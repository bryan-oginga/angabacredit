from rest_framework.generics import ListAPIView
from rest_framework.permissions import IsAuthenticated
from django_filters.rest_framework import DjangoFilterBackend

from loans.models.loan_repayment import LoanRepayment
from loans.api.serializers.loan_repayment_serializer import LoanRepaymentSerializer
from tenant_accounts.permissions.base import can


class LoanRepaymentListView(ListAPIView):
    serializer_class   = LoanRepaymentSerializer
    permission_classes = [IsAuthenticated, can("finance", "view_repayments")]
    filter_backends    = [DjangoFilterBackend]
    filterset_fields   = ["member", "loan"]
    pagination_class   = None

    def get_queryset(self):
        return LoanRepayment.objects.select_related("loan").order_by("-repayment_date")
