# clients/api/urls.py
from django.urls import path
from clients.api.views.feature_views import ClientFeaturesView
from clients.api.views.sms_allowance_views import ClientSMSAllowanceView
from clients.api.views.client_views import (
    OnboardClientView,
    ClientListView,
    ClientDetailView,
    ClientStatusView,
)
from clients.api.views.lifecycle_views import (
    SuspendClientView,
    ReactivateClientView,
    ArchiveClientView,
    DeleteSchemaView,
    DeleteClientView,
    SetTrialExpiryView,
    SetGracePeriodView,
    ClientResendLoginView,
)
from clients.api.views.subscription_views import (
    ClientSubscriptionView,
    ClientSubscriptionDiscountView,
    ClientInvoiceMarkPaidView,
)
from clients.api.views.activity_views import ClientActivityView
from clients.api.views.subdomain_views import ClientSubdomainView
from clients.api.views.billing_admin_views import (
    AdminInvoiceListView,
    AdminInvoiceDetailView,
    AdminPaymentListView,
    AdminSubscriptionListView,
    AdminBillingSummaryView,
)

urlpatterns = [
    path("",                              ClientListView.as_view(),      name="client-list"),
    path("onboard/",                      OnboardClientView.as_view(),   name="client-onboard"),

    # ── Platform-wide billing (must come before <int:id>/ to avoid clash) ──
    path("invoices/",                     AdminInvoiceListView.as_view(),   name="admin-invoice-list"),
    path("invoices/<int:pk>/",            AdminInvoiceDetailView.as_view(), name="admin-invoice-detail"),
    path("payments/",                     AdminPaymentListView.as_view(),   name="admin-payment-list"),
    path("subscriptions/",                AdminSubscriptionListView.as_view(), name="admin-subscription-list"),
    path("billing-summary/",              AdminBillingSummaryView.as_view(), name="admin-billing-summary"),

    path("<int:id>/",                     ClientDetailView.as_view(),    name="client-detail"),
    path("<int:id>/status/",              ClientStatusView.as_view(),    name="client-status"),
    path("<int:id>/activity/",            ClientActivityView.as_view(),  name="client-activity"),

    # ── Lifecycle controls ────────────────────────────────────────────
    path("<int:id>/suspend/",             SuspendClientView.as_view(),   name="client-suspend"),
    path("<int:id>/reactivate/",          ReactivateClientView.as_view(),name="client-reactivate"),
    path("<int:id>/archive/",             ArchiveClientView.as_view(),   name="client-archive"),
    path("<int:id>/schema/",              DeleteSchemaView.as_view(),    name="client-delete-schema"),
    path("<int:id>/delete/",              DeleteClientView.as_view(),    name="client-delete"),
    path("<int:id>/trial/",               SetTrialExpiryView.as_view(),  name="client-set-trial"),
    path("<int:id>/features/",            ClientFeaturesView.as_view(),  name="client-features"),
    path("<int:id>/sms-allowance/",       ClientSMSAllowanceView.as_view(), name="client-sms-allowance"),
    path("<int:id>/grace-period/",        SetGracePeriodView.as_view(),  name="client-grace-period"),
    path("<int:id>/resend-login/",        ClientResendLoginView.as_view(), name="client-resend-login"),
    path("<int:id>/subdomain/",           ClientSubdomainView.as_view(), name="client-subdomain"),

    # ── Subscription management (admin) ───────────────────────────────
    path("<int:id>/subscription/",        ClientSubscriptionView.as_view(),        name="client-subscription"),
    path("<int:id>/subscription/discount/", ClientSubscriptionDiscountView.as_view(), name="client-subscription-discount"),
    path("<int:id>/invoices/<int:invoice_id>/paid/", ClientInvoiceMarkPaidView.as_view(), name="client-invoice-paid"),
]


