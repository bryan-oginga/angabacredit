from django.urls import path

from banking.views import BankNotificationView, BankPayoutCallbackView, CollectionRequestCallbackView

app_name = "banking"

urlpatterns = [
    path("hooks/<str:schema_slug>/<uuid:token>/", BankNotificationView.as_view(), name="notification"),
    path("hooks/<str:schema_slug>/<uuid:token>/payout/<str:secret>/", BankPayoutCallbackView.as_view(),
         name="payout_callback"),
    path("hooks/<str:schema_slug>/<uuid:token>/request/<uuid:request_id>/", CollectionRequestCallbackView.as_view(),
         name="request_callback"),
]
