"""
    GET   /api/v1/settings/guarantor-details/   any staff (the loan application form reads it)
    PATCH /api/v1/settings/guarantor-details/   admins: {"fields": ["guarantor", "photo", ...]}
"""
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from lendpoint.common.permissions.base import HasTenantProfile, IsAuthenticated, IsStaff
from loans.services.guarantor_rules import CATALOG, settings_payload
from settings.models.governance_settings import GovernanceSettings
from tenant_accounts.permissions.staff import IsBusinessAdmin


class GuarantorDetailsView(APIView):

    def get_permissions(self):
        if self.request.method == "GET":
            return [IsAuthenticated(), HasTenantProfile(), IsStaff()]
        return [IsAuthenticated(), HasTenantProfile(), IsBusinessAdmin()]

    def get(self, request):
        return Response(settings_payload())

    def patch(self, request):
        sent = request.data.get("fields")
        if not isinstance(sent, list) or any(not isinstance(k, str) or k not in CATALOG for k in sent):
            return Response({"fields": "Choose from the listed details."}, status=status.HTTP_400_BAD_REQUEST)
        gov = GovernanceSettings.objects.first() or GovernanceSettings.objects.create()
        gov.required_guarantor_fields = [k for k in CATALOG if k in sent]
        gov.save(update_fields=["required_guarantor_fields", "updated_at"])
        return Response(settings_payload())
