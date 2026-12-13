import logging

from rest_framework import status
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated

from settings.models.notification_event_preference import NotificationEventPreference
from settings.api.serializers.notification_event_serializer import NotificationEventPreferenceSerializer
from notifications.event_catalog import CONFIGURABLE_EVENT_KEYS

logger = logging.getLogger(__name__)


class NotificationEventPreferenceListView(APIView):
    """
    GET /api/v1/settings/notification-events/

    Every configurable notification event (notifications/event_catalog.py),
    lazily creating a default preference row for any event a tenant hasn't
    touched yet — same pattern as NotificationPreferences.for_tenant().
    """
    permission_classes = [IsAuthenticated]

    def get(self, request):
        try:
            prefs = [
                NotificationEventPreference.for_event(event_key)
                for event_key in CONFIGURABLE_EVENT_KEYS
            ]
            data = NotificationEventPreferenceSerializer(prefs, many=True).data
            return Response(data, status=status.HTTP_200_OK)
        except Exception:
            logger.exception("Failed to load notification event preferences")
            return Response(
                {"error": "Failed to load notification event preferences"},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )


class NotificationEventPreferenceDetailView(APIView):
    """
    PATCH /api/v1/settings/notification-events/<event_key>/

    Partial update of one event's preferences — toggling a channel pill,
    or saving a custom template from the Templates modal.
    """
    permission_classes = [IsAuthenticated]

    def get_object(self, event_key):
        if event_key not in CONFIGURABLE_EVENT_KEYS:
            return None
        return NotificationEventPreference.for_event(event_key)

    def get(self, request, event_key):
        instance = self.get_object(event_key)
        if instance is None:
            return Response({"error": "Unknown or non-configurable event"}, status=status.HTTP_404_NOT_FOUND)
        return Response(NotificationEventPreferenceSerializer(instance).data)

    def patch(self, request, event_key):
        instance = self.get_object(event_key)
        if instance is None:
            return Response({"error": "Unknown or non-configurable event"}, status=status.HTTP_404_NOT_FOUND)

        serializer = NotificationEventPreferenceSerializer(instance, data=request.data, partial=True)
        if not serializer.is_valid():
            return Response({"errors": serializer.errors}, status=status.HTTP_400_BAD_REQUEST)

        serializer.save()

        try:
            from tenantaudit.utils import log_admin_action
            log_admin_action(
                user=request.user, action="update", request=request,
                content_object=instance,
                metadata={"field": "notification_event_preference", "event_key": event_key},
            )
        except Exception:
            logger.exception("Audit log failed for notification event preference update")

        return Response(serializer.data, status=status.HTTP_200_OK)
