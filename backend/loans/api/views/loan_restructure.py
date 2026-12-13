"""
GET  /api/v1/loans/loan-applications/<pk>/restructure/?installments=6&frequency=monthly&first_due_date=2027-01-10
     &interest_mode=keep&waive_penalties=1&extra_rate=0          → preview of the new plan
POST same fields (+ "reason")                                    → restructure the loan
"""
from django.core.exceptions import ValidationError as DjangoValidationError
from django.shortcuts import get_object_or_404
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from lendpoint.common.permissions.base import HasTenantProfile, IsAuthenticated
from loans.api.permissions.loan_permissions import CanViewLoan
from loans.models.loan_application import LoanApplication
from loans.services import restructure_service
from tenant_accounts.permissions.base import can


def _terms(data):
    try:
        installments = int(data.get("installments") or 0)
    except (TypeError, ValueError):
        raise DjangoValidationError("Give the number of instalments.")
    if not data.get("first_due_date"):
        raise DjangoValidationError("Give the date the first new instalment is due.")
    waive = data.get("waive_penalties")
    return {
        "installments": installments,
        "frequency": data.get("frequency") or "monthly",
        "first_due_date": str(data.get("first_due_date")),
        "interest_mode": data.get("interest_mode") or restructure_service.KEEP,
        "waive_penalties": waive in (True, "1", "true", "True", 1),
        "extra_rate": data.get("extra_rate") or 0,
        "freeze_charges": data.get("freeze_charges") in (True, "1", "true", "True", 1),
    }


class LoanRestructureView(APIView):
    permission_classes = [IsAuthenticated, HasTenantProfile, can("loans", GET="view", POST="change"), CanViewLoan]

    def _loan(self, request, pk):
        loan = get_object_or_404(LoanApplication.objects.select_related("loan_product"), pk=pk)
        self.check_object_permissions(request, loan)
        return loan

    def get(self, request, pk):
        loan = self._loan(request, pk)
        try:
            return Response(restructure_service.preview(loan, **_terms(request.query_params)))
        except (DjangoValidationError, ValueError) as exc:
            return Response({"detail": " ".join(getattr(exc, "messages", [str(exc)]))},
                            status=status.HTTP_400_BAD_REQUEST)

    def post(self, request, pk):
        loan = self._loan(request, pk)
        try:
            loan = restructure_service.restructure(
                loan, reason=(request.data.get("reason") or "").strip()[:500],
                performed_by=getattr(request.user, "email", "") or str(request.user),
                **_terms(request.data))
        except (DjangoValidationError, ValueError) as exc:
            return Response({"detail": " ".join(getattr(exc, "messages", [str(exc)]))},
                            status=status.HTTP_400_BAD_REQUEST)
        return Response({"due_date": str(loan.due_date), "outstanding_balance": str(loan.outstanding_balance),
                         "restructured_on": str(loan.restructured_on)})
