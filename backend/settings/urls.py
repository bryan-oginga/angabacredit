from django.urls import path
from settings.api.views.localization import LocalizationSettingsView

urlpatterns = [
    path("localization/", LocalizationSettingsView.as_view(), name="localization-settings"),
]