from django.urls import path

from banking.views import BankNotificationView, BankPayoutCallbackView

app_name = "banking"

urlpatterns = [
    path("hooks/<str:schema_slug>/<uuid:token>/", BankNotificationView.as_view(), name="notification"),
    path("hooks/<str:schema_slug>/<uuid:token>/payout/<str:secret>/", BankPayoutCallbackView.as_view(),
         name="payout_callback"),
]
