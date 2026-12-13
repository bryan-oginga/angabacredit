from django.urls import path

from publicaudit.api.views.support_views import (
    SupportAlertListView, SupportAlertResolveView, SupportAllowDetailView, SupportAllowListView,
    SupportBanDetailView, SupportBanListView, SupportLockoutClearView, SupportLockoutListView,
    SupportUserActionView, SupportUserLookupView, SupportDeliveryListView, SupportTestSendView,
)

# Mounted at /api/v1/admin-support/ — admin portal Support desk, super-admin only.
urlpatterns = [
    path("users/",                              SupportUserLookupView.as_view()),
    path("users/<int:user_id>/<slug:action>/",  SupportUserActionView.as_view()),
    path("lockouts/",                           SupportLockoutListView.as_view()),
    path("lockouts/<int:attempt_id>/",          SupportLockoutClearView.as_view()),
    path("bans/",                               SupportBanListView.as_view()),
    path("bans/<str:ip>/",                      SupportBanDetailView.as_view()),
    path("allowlist/",                          SupportAllowListView.as_view()),
    path("allowlist/<int:entry_id>/",           SupportAllowDetailView.as_view()),
    path("alerts/",                             SupportAlertListView.as_view()),
    path("alerts/resolve/",                     SupportAlertResolveView.as_view()),
    path("deliveries/",                         SupportDeliveryListView.as_view()),
    path("test-<slug:channel>/",                SupportTestSendView.as_view()),
]
