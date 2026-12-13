from django.urls import path
from settings.api.views.organization_view import OrganizationSettingsView
from settings.api.views.localization import CountriesView
from settings.api.views.business_settings import BusinessSettingsView
from settings.api.views.features_view import TenantFeaturesView
from settings.api.views.daily_summary_view import DailySummaryView, DailySummarySendView
from settings.api.views.guarantor_details_view import GuarantorDetailsView
from settings.api.views.required_fields_view import RequiredClientFieldsView
from settings.api.views.notification_events_view import (
    NotificationEventPreferenceListView,
    NotificationEventPreferenceDetailView,
)

urlpatterns = [
    path("organization-settings/", OrganizationSettingsView.as_view(), name="organization-settings"),
    path("countries/",             CountriesView.as_view(),            name="countries"),
    path("business-settings/",     BusinessSettingsView.as_view(),     name="business-settings"),
    path("features/",              TenantFeaturesView.as_view(),       name="tenant-features"),
    path("daily-summary/",         DailySummaryView.as_view(),         name="daily-summary"),
    path("daily-summary/send/",    DailySummarySendView.as_view(),     name="daily-summary-send"),
    path("guarantor-details/", GuarantorDetailsView.as_view(), name="guarantor-details"),
    path("required-client-fields/", RequiredClientFieldsView.as_view(), name="required-client-fields"),
    path("notification-events/",  NotificationEventPreferenceListView.as_view(),   name="notification-event-list"),
    path("notification-events/<slug:event_key>/", NotificationEventPreferenceDetailView.as_view(), name="notification-event-detail"),
]
