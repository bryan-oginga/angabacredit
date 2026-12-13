# api/urls/tenant_mpesa.py
from django.urls import path, include
from rest_framework.routers import DefaultRouter
from integrations.api.views.mpesa_configs import TenantMpesaConfigViewSet
from integrations.api.views.ussd_views import USSDConfigView, USSDConfigDetailView
from integrations.api.views.sms_config import SMSConfigView, SMSConfigDetailView, SMSConfigTestView
from integrations.api.views.status import IntegrationsStatusView
from integrations.api.views import kopokopo as k2
from integrations.api.views import payment_providers as pp

router = DefaultRouter()
router.register(r'tenant-mpesa-config', TenantMpesaConfigViewSet, basename='tenant-mpesa-config')

urlpatterns = [
    path('', include(router.urls)),
    path("status/", IntegrationsStatusView.as_view()),
    path("ussd/", USSDConfigView.as_view()),
    path("ussd/<int:pk>/", USSDConfigDetailView.as_view()),
    path("sms/", SMSConfigView.as_view()),
    path("sms/test/", SMSConfigTestView.as_view()),
    path("sms/<int:pk>/", SMSConfigDetailView.as_view()),
    path("kopokopo/config/", k2.ConfigView.as_view()),
    path("kopokopo/config/test/", k2.TestView.as_view()),
    path("kopokopo/config/register-webhooks/", k2.RegisterWebhooksView.as_view()),
    path("kopokopo/payments/", k2.PaymentsView.as_view()),
    path("kopokopo/payouts/", k2.PayoutsView.as_view()),
    path("kopokopo/payouts/<int:pk>/resolve/", k2.PayoutResolveView.as_view()),
    path("kopokopo/payout-options/", k2.PayoutOptionsView.as_view()),
    path("payment-providers/", pp.ListView.as_view()),
    path("payment-providers/catalogue/", pp.CatalogueView.as_view()),
    path("payment-providers/<int:pk>/", pp.DetailView.as_view()),
]
