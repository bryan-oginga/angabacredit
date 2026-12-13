from rest_framework.views import APIView
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from integrations.models.sms_configs import SMSConfig
from integrations.models.mpesa_config import TenantMpesaConfig
from integrations.models.ussd_configs import USSDProviderConfig


class IntegrationsStatusView(APIView):
    """
    Per-tenant configured/active status for every integration.

    Tenant credentials are never inherited from platform/system settings
    (see IntegrationNotConfigured), so "not configured" is a real blocking
    state — this endpoint lets the frontend surface that clearly instead of
    letting a user hit a runtime error mid-action.
    """
    permission_classes = [IsAuthenticated]

    def get(self, request):
        tenant = request.tenant

        sms_config = SMSConfig.objects.filter(tenant=tenant).first()
        mpesa_config = TenantMpesaConfig.primary()
        ussd_config = USSDProviderConfig.objects.filter(tenant=tenant).first()
        from integrations.models.kopokopo_config import TenantKopoKopoConfig
        k2 = TenantKopoKopoConfig.objects.first()
        from banking.models import BankConnection
        banks = list(BankConnection.objects.all())
        from crb.models import CRBConnection
        from crb.providers.registry import known_keys
        bureaus = list(CRBConnection.objects.filter(provider__in=known_keys()))

        from integrations.models.payment_provider import PaymentProvider
        providers = list(PaymentProvider.objects.all())

        return Response({
            "payment_providers": [
                {"id": p.id, "name": p.name, "provider": p.provider, "display_name": p.display_name,
                 "account_type": p.account_type, "account_number": p.account_number,
                 "account_name": p.account_name, "is_primary": p.is_primary,
                 "is_active": p.is_active, "instructions": p.instructions()}
                for p in providers
            ],
            "sms": {
                "configured": sms_config is not None,
                "active": sms_config is not None,
                "provider": sms_config.provider_name if sms_config else None,
            },
            "mpesa": {
                "configured": mpesa_config is not None,
                "active": mpesa_config is not None,
                "shortcode": mpesa_config.pay_number if mpesa_config else None,
                "account_type": mpesa_config.account_type if mpesa_config else None,
                "paybills": [
                    {"shortcode": c.pay_number, "label": c.label, "is_primary": c.is_primary,
                     "account_type": c.account_type}
                    for c in TenantMpesaConfig.objects.all()
                ],
            },
            "ussd": {
                "configured": ussd_config is not None,
                "active": bool(ussd_config and ussd_config.is_active),
                "ussd_code": ussd_config.ussd_code if ussd_config else None,
            },
            "kopokopo": {
                "configured": k2 is not None,
                "active": bool(k2 and k2.is_active),
                "till_number": k2.till_number if k2 else None,
                "webhooks_registered": bool(k2 and k2.webhooks_registered_at),
            },
            "bank": {
                "configured": bool(banks),
                "active": any(b.is_active for b in banks),
                "available": True,
                "banks": [b.display_name for b in banks if b.is_active],
            },
            "crb": {
                "configured": bool(bureaus),
                "active": any(b.is_active for b in bureaus),
                "available": True,
                "bureaus": [b.display_name for b in bureaus if b.is_active],
            },
        })
