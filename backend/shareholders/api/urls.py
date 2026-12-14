from django.urls import path

from shareholders.api import views as v

urlpatterns = [
    path("summary/", v.SummaryView.as_view(), name="shareholders-summary"),
    path("options/", v.OptionsView.as_view(), name="shareholders-options"),
    path("settings/", v.SettingsView.as_view(), name="shareholders-settings"),

    path("holders/", v.HolderListView.as_view(), name="shareholders-holders"),
    path("holders/<int:pk>/", v.HolderDetailView.as_view(), name="shareholders-holder"),
    path("holders/<int:pk>/exit/", v.HolderExitView.as_view(), name="shareholders-holder-exit"),
    path("holders/<int:pk>/transactions/", v.HolderTransactionView.as_view(), name="shareholders-holder-txn"),
    path("holders/<int:pk>/portal/", v.HolderPortalView.as_view(), name="shareholders-holder-portal"),
    path("transactions/", v.TransactionListView.as_view(), name="shareholders-transactions"),
    path("transactions/<int:pk>/", v.TransactionDetailView.as_view(), name="shareholders-transaction"),

    path("profit/", v.ProfitView.as_view(), name="shareholders-profit"),
    path("declarations/", v.DeclarationListView.as_view(), name="shareholders-declarations"),
    path("declarations/<int:pk>/", v.DeclarationDetailView.as_view(), name="shareholders-declaration"),
    path("declarations/<int:pk>/<str:action>/", v.DeclarationActionView.as_view(), name="shareholders-declaration-action"),

    path("payouts/due/", v.DueView.as_view(), name="shareholders-due"),
    path("payouts/", v.PayoutListView.as_view(), name="shareholders-payouts"),
    path("payouts/<int:pk>/", v.PayoutDetailView.as_view(), name="shareholders-payout"),
    path("payouts/<int:pk>/export/", v.PayoutExportView.as_view(), name="shareholders-payout-export"),
    path("payouts/<int:pk>/<str:action>/", v.PayoutActionView.as_view(), name="shareholders-payout-action"),
    path("payments/<int:pk>/", v.PaymentDetailView.as_view(), name="shareholders-payment"),

    path("me/", v.MeView.as_view(), name="shareholders-me"),
]
