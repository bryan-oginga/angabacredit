from django.urls import path

from notifications.api.views.in_app_views import (
    NotificationListView, NotificationUnreadCountView,
    NotificationMarkReadView, NotificationMarkAllReadView,
    NotificationDismissView, NotificationDismissAllView,
)
from notifications.api.views.device_token_views import RegisterDeviceView, UnregisterDeviceView
from notifications.api.views.bulk_sms_views import (
    BulkSMSOptionsView, BulkSMSPreviewView, BulkSMSCampaignListView, BulkSMSCampaignDetailView,
    BulkSMSRecipientListView, BulkSMSCancelView, BulkSMSRetryFailedView,
    SMSTemplateListView, SMSTemplateDetailView, SMSAllowanceView,
)

urlpatterns = [
    # Bulk SMS (Messages menu)
    path("bulk-sms/", BulkSMSCampaignListView.as_view(), name="bulk-sms-list"),
    path("bulk-sms/options/", BulkSMSOptionsView.as_view(), name="bulk-sms-options"),
    path("bulk-sms/preview/", BulkSMSPreviewView.as_view(), name="bulk-sms-preview"),
    path("bulk-sms/<int:pk>/", BulkSMSCampaignDetailView.as_view(), name="bulk-sms-detail"),
    path("bulk-sms/<int:pk>/recipients/", BulkSMSRecipientListView.as_view(), name="bulk-sms-recipients"),
    path("bulk-sms/<int:pk>/cancel/", BulkSMSCancelView.as_view(), name="bulk-sms-cancel"),
    path("bulk-sms/<int:pk>/retry-failed/", BulkSMSRetryFailedView.as_view(), name="bulk-sms-retry"),
    path("sms-allowance/", SMSAllowanceView.as_view(), name="sms-allowance"),
    path("sms-templates/", SMSTemplateListView.as_view(), name="sms-template-list"),
    path("sms-templates/<int:pk>/", SMSTemplateDetailView.as_view(), name="sms-template-detail"),
    # Mobile app push tokens (Expo)
    path("devices/register/", RegisterDeviceView.as_view(), name="device-register"),
    path("devices/unregister/", UnregisterDeviceView.as_view(), name="device-unregister"),
    path("", NotificationListView.as_view(), name="notification-list"),
    path("unread-count/", NotificationUnreadCountView.as_view(), name="notification-unread-count"),
    path("mark-all-read/", NotificationMarkAllReadView.as_view(), name="notification-mark-all-read"),
    path("dismiss-all/", NotificationDismissAllView.as_view(), name="notification-dismiss-all"),
    path("<int:id>/mark-read/", NotificationMarkReadView.as_view(), name="notification-mark-read"),
    path("<int:id>/dismiss/", NotificationDismissView.as_view(), name="notification-dismiss"),
]
