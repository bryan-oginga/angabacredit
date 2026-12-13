# api/views/tenant_mpesa.py
from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response

from integrations.models.mpesa_config import TenantMpesaConfig
from integrations.api.serializers.mpesa_config_serializer import TenantMpesaConfigSerializer
from lendpoint.common.permissions.base import IsAuthenticated, HasTenantProfile
from tenant_accounts.permissions.staff import IsBusinessAdmin


class TenantMpesaConfigViewSet(viewsets.ModelViewSet):
    """A tenant's Daraja paybills — one row per paybill (see TenantMpesaConfig)."""
    serializer_class = TenantMpesaConfigSerializer
    permission_classes = [IsAuthenticated, HasTenantProfile, IsBusinessAdmin]

    def get_queryset(self):
        tenant = self.request.tenant
        return TenantMpesaConfig.objects.filter(tenant=tenant)

    def perform_create(self, serializer):
        serializer.save(tenant=self.request.tenant)

    @action(detail=True, methods=["post"], url_path="make-primary")
    def make_primary(self, request, pk=None):
        config = self.get_object()
        config.is_primary = True
        config.save()
        return Response(self.get_serializer(config).data)

    @action(detail=True, methods=["post"], url_path="register-urls")
    def register_urls(self, request, pk=None):
        from integrations.services.c2b_registration import register_paybill_urls

        config = self.get_object()
        registration = register_paybill_urls(config, max_retries=1)
        body = {
            "is_registered": registration.is_registered,
            "response_code": registration.response_code,
            "message": registration.response_description,
            "confirmation_url": config.c2b_confirmation_url,
        }
        return Response(body, status=status.HTTP_200_OK if registration.is_registered else status.HTTP_400_BAD_REQUEST)
