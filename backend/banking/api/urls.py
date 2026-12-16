from django.urls import path

from banking.api import views

urlpatterns = [
    path("providers/", views.ProvidersView.as_view()),
    path("connections/", views.ConnectionListView.as_view()),
    path("connections/<int:pk>/", views.ConnectionDetailView.as_view()),
    path("connections/<int:pk>/test/", views.ConnectionTestView.as_view()),
    path("connections/<int:pk>/rotate-webhook/", views.ConnectionRotateWebhookView.as_view()),
    path("connections/<int:pk>/sync/", views.ConnectionSyncView.as_view()),
    path("transactions/", views.TransactionListView.as_view()),
    path("payouts/", views.PayoutListView.as_view()),
    path("payouts/<int:pk>/resolve/", views.PayoutResolveView.as_view()),
    path("payout-options/", views.PayoutOptionsView.as_view()),
    path("request-options/", views.RequestOptionsView.as_view()),
    path("requests/", views.RequestCreateView.as_view()),
    path("requests/<uuid:pk>/", views.RequestStatusView.as_view()),
]
