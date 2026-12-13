from django.urls import path
from .views.onboard_client_view import AdminOnboardClientView

urlpatterns = [
    path("onboard-client/", AdminOnboardClientView.as_view(), name="admin-onboard-client"),
]
