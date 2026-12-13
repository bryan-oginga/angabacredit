from django.urls import path

from partner_api.views import manage, onboarding, partner, profile, sms

urlpatterns = [
    # Called by the lender's own systems with an API key
    path("ping/", partner.PingView.as_view()),
    path("members/", partner.MemberListCreateView.as_view()),
    path("members/<int:pk>/", partner.MemberDetailView.as_view()),
    path("members/<int:pk>/activate/", partner.MemberActivateView.as_view()),
    path("members/<int:pk>/profile/", profile.MemberProfileView.as_view()),
    path("products/", partner.ProductListView.as_view()),
    path("loans/", partner.LoanListCreateView.as_view()),
    path("loans/<int:pk>/", partner.LoanDetailView.as_view()),
    path("loans/<int:pk>/repayments/", partner.LoanRepaymentsView.as_view()),
    path("loans/<int:pk>/payoff/", partner.LoanPayoffView.as_view()),
    path("members/<int:pk>/documents/", onboarding.MemberDocumentsView.as_view()),
    path("loans/<int:pk>/documents/", onboarding.LoanDocumentsView.as_view()),
    path("loans/<int:pk>/collateral/", onboarding.LoanCollateralView.as_view()),
    path("loans/<int:pk>/collateral/<int:cid>/", onboarding.LoanCollateralDetailView.as_view()),
    path("loans/<int:pk>/collateral/<int:cid>/documents/", onboarding.CollateralDocumentsView.as_view()),
    path("loans/<int:pk>/guarantors/", onboarding.LoanGuarantorsView.as_view()),
    path("loans/<int:pk>/guarantors/<int:gid>/", onboarding.LoanGuarantorDetailView.as_view()),
    path("loans/<int:pk>/stk-push/", onboarding.LoanStkPushView.as_view()),
    path("stk-push/<uuid:stk_id>/", onboarding.StkPushStatusView.as_view()),
    path("sms/", sms.SendSmsView.as_view()),

    # Admin screens (staff login)
    path("manage/catalog/", manage.CatalogView.as_view()),
    path("manage/keys/", manage.ApiKeyListCreateView.as_view()),
    path("manage/keys/<int:pk>/", manage.ApiKeyDetailView.as_view()),
    path("manage/keys/<int:pk>/revoke/", manage.ApiKeyRevokeView.as_view()),
    path("manage/logs/", manage.ApiRequestLogView.as_view()),
    path("manage/webhooks/", manage.WebhookListCreateView.as_view()),
    path("manage/webhooks/<int:pk>/", manage.WebhookDetailView.as_view()),
    path("manage/webhooks/<int:pk>/rotate-secret/", manage.WebhookRotateSecretView.as_view()),
    path("manage/webhooks/<int:pk>/test/", manage.WebhookTestView.as_view()),
    path("manage/webhooks/<int:pk>/deliveries/", manage.WebhookDeliveryListView.as_view()),
    path("manage/webhooks/<int:pk>/deliveries/<uuid:delivery_id>/redeliver/", manage.WebhookRedeliverView.as_view()),
]
