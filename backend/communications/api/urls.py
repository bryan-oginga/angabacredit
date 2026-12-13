from django.urls import path, include
from rest_framework.routers import DefaultRouter

from communications.api.views.template_views import MessageTemplateViewSet
from communications.api.views.log_views import PlatformNotificationLogViewSet
from communications.api.views.send_views import SegmentListView, TemplatePreviewView, ManualSendView
from communications.api.views.conversation_views import (
    ConversationSendView, ConversationTemplatesView, ConversationView, InboxView,
)

router = DefaultRouter()
router.register(r"templates", MessageTemplateViewSet, basename="communication-template")
router.register(r"logs", PlatformNotificationLogViewSet, basename="communication-log")

urlpatterns = [
    path("segments/", SegmentListView.as_view(), name="communication-segments"),
    path("preview/",  TemplatePreviewView.as_view(), name="communication-preview"),
    path("send/",     ManualSendView.as_view(), name="communication-send"),
    path("conversation/",            ConversationView.as_view(), name="communication-conversation"),
    path("conversation/send/",       ConversationSendView.as_view(), name="communication-conversation-send"),
    path("conversation/templates/",  ConversationTemplatesView.as_view(), name="communication-conversation-templates"),
    path("inbox/",                   InboxView.as_view(), name="communication-inbox"),
    path("", include(router.urls)),
]
