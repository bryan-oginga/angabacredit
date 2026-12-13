
from django.urls import path
from integrations.views.b2c_callback import MpesaB2CCallbackView
from integrations.views.b2c_timeout import MpesaB2CTimeoutView
from integrations.views.c2b_callback import MpesaConfirmationView
from integrations.views.c2b_validate import MpesaValidationView
from integrations.views.stk_callback import MpesaSTKCallbackView
from integrations.views.settings import SettingsView
from integrations.views.kopokopo_webhooks import KopoKopoCallbackView
from ussd.views import ussd_session_view, ussd_intouch_session_view
from billing.api.views.paystack_views import BillingPaystackWebhookView
from billing.api.views.mpesa_views import BillingC2BForwardView, BillingSTKCallbackView

from lendpoint.common.security_call import security_call_callback
from communications.api.views.conversation_views import brevo_events_webhook, brevo_inbound_webhook

app_name = 'integrations'

urlpatterns = [
    # Africa's Talking voice callback for operator security-alert calls
    # (lendpoint.common.security_call) — the secret in the URL is the auth.
    path('security-call/<str:secret>/', security_call_callback, name='security_call_callback'),
    # Brevo webhooks for admin email conversations (communications.conversation_service):
    # delivery/open events, and replies via Inbound Parsing. Secret in the URL.
    path('brevo/events/<str:secret>/', brevo_events_webhook, name='brevo_events_webhook'),
    path('brevo/inbound/<str:secret>/', brevo_inbound_webhook, name='brevo_inbound_webhook'),
    # B2C URLs
    path('b2c/result/<str:schema_slug>/', MpesaB2CCallbackView.as_view(), name='mpesa_b2c_callback'),
    path('b2c/timeout/<str:schema_slug>/', MpesaB2CTimeoutView.as_view(), name='mpesa_b2c_timeout'),
    # C2B URLs
    path('c2b/confirmation/<str:schema_slug>/', MpesaConfirmationView.as_view(), name='mpesa_c2b_confirmation'),
    path('c2b/validation/<str:schema_slug>/', MpesaValidationView.as_view(), name='mpesa_c2b_validation'),
    # Same callbacks for newer tenants, whose URLs end in a random token
    # (Client.mpesa_callback_token) so they can't be guessed from the name.
    path('b2c/result/<str:schema_slug>/<str:token>/', MpesaB2CCallbackView.as_view(), name='mpesa_b2c_callback_t'),
    path('b2c/timeout/<str:schema_slug>/<str:token>/', MpesaB2CTimeoutView.as_view(), name='mpesa_b2c_timeout_t'),
    path('c2b/confirmation/<str:schema_slug>/<str:token>/', MpesaConfirmationView.as_view(),
         name='mpesa_c2b_confirmation_t'),
    path('c2b/validation/<str:schema_slug>/<str:token>/', MpesaValidationView.as_view(),
         name='mpesa_c2b_validation_t'),
    path('stk/callback/<str:schema_slug>/<str:token>/', MpesaSTKCallbackView.as_view(), name='mpesa_stk_callback_t'),
    # USSD URLs
    path("ussd/session/<str:schema_slug>/", ussd_session_view, name="ussd-session"),
    # Brilio USSD gateway (Intouch VAS relay) — same tenant, JSON wire format
    path("ussd/intouch/session/<str:schema_slug>/", ussd_intouch_session_view, name="ussd-intouch-session"),
    # Any other JSON gateway — same contract, provider-neutral URL
    path("ussd/gateway/session/<str:schema_slug>/", ussd_intouch_session_view, name="ussd-gateway-session"),
    # Tenant STK URLs (loan repayments)
    path('stk/callback/<str:schema_slug>/', MpesaSTKCallbackView.as_view(), name='mpesa_stk_callback'),
    # Platform billing Paystack webhook (card payments)
    path('billing-paystack/webhook/', BillingPaystackWebhookView.as_view(), name='billing_paystack_webhook'),
    # Platform billing M-Pesa: STK results, and paybill payments forwarded by Brilio
    path('billing-mpesa/stk-callback/', BillingSTKCallbackView.as_view(), name='billing_mpesa_stk_callback'),
    path('billing-mpesa/c2b/', BillingC2BForwardView.as_view(), name='billing_mpesa_c2b'),
    # Kopo Kopo: till payments, STK results, Send Money results, polling replays
    path('kopokopo/<str:schema_slug>/<uuid:token>/<str:kind>/', KopoKopoCallbackView.as_view(),
         name='kopokopo_callback'),
    # Settings URL
    path('settings/', SettingsView, name='settings'),
]