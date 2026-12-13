from django.urls import path
from billing.api.views.billing_views import (
    BillingSubscriptionView,
    BillingPlanListView,
    BillingInvoiceListView,
    BillingInvoiceDetailView,
    BillingInvoiceDownloadView,
)
from billing.api.views.paystack_views import (
    BillingSubscribePaystackView,
    BillingRenewPaystackView,
    BillingInvoicePaystackView,
    BillingPaystackStatusView,
)
from billing.api.views.plan_change_views import BillingPlanChangeView
from billing.api.views.mpesa_views import BillingCheckoutView, BillingInvoiceMpesaView, BillingMpesaStatusView

urlpatterns = [
    path('plans/', BillingPlanListView.as_view(), name='billing-plans'),
    path('subscription/', BillingSubscriptionView.as_view(), name='billing-subscription'),
    path('subscribe/paystack/', BillingSubscribePaystackView.as_view(), name='billing-subscribe-paystack'),
    path('plan-change/', BillingPlanChangeView.as_view(), name='billing-plan-change'),
    path('renew/paystack/', BillingRenewPaystackView.as_view(), name='billing-renew-paystack'),
    path('invoices/', BillingInvoiceListView.as_view(), name='billing-invoice-list'),
    path('invoices/<int:pk>/', BillingInvoiceDetailView.as_view(), name='billing-invoice-detail'),
    path('invoices/<int:pk>/download/', BillingInvoiceDownloadView.as_view(), name='billing-invoice-download'),
    path('invoices/<int:pk>/paystack/', BillingInvoicePaystackView.as_view(), name='billing-invoice-paystack'),
    path('checkout/', BillingCheckoutView.as_view(), name='billing-checkout'),
    path('invoices/<int:pk>/mpesa/', BillingInvoiceMpesaView.as_view(), name='billing-invoice-mpesa'),
    path('mpesa/<str:checkout_id>/status/', BillingMpesaStatusView.as_view(), name='billing-mpesa-status'),
    path('paystack/<str:reference>/status/', BillingPaystackStatusView.as_view(), name='billing-paystack-status'),
]
