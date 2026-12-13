"""
Loan agreement.

  GET  /api/v1/loans/loan-applications/<pk>/agreement/   the filled-in agreement (loans.services.agreement)
  GET  /api/v1/loans/agreement-placeholders/             placeholders + default clauses, for the product form
"""
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from lendpoint.common.permissions.base import HasTenantProfile
from loans.api.views.loan_records import _loan
from loans.services import agreement
from tenant_accounts.permissions.base import can


class LoanAgreementView(APIView):
    permission_classes = [IsAuthenticated, HasTenantProfile, can("loans", "view")]

    def get(self, request, pk):
        return Response(agreement.build(_loan(request, self, pk), request))


class AgreementPlaceholdersView(APIView):
    permission_classes = [IsAuthenticated, HasTenantProfile, can("loan_products", "view")]

    def get(self, request):
        return Response({"placeholders": agreement.PLACEHOLDERS, "default_terms": agreement.DEFAULT_TERMS})
