from django_filters.rest_framework import DjangoFilterBackend
from rest_framework import filters, viewsets
from rest_framework.permissions import IsAdminUser

from communications.models import PlatformNotificationLog
from communications.api.serializers.log_serializer import PlatformNotificationLogSerializer


class PlatformNotificationLogViewSet(viewsets.ReadOnlyModelViewSet):
    """
    /api/v1/communications/logs/

    Delivery log for every platform → tenant send — system-triggered
    (trial expiry, suspend/reactivate, billing reminders) and manual
    (Communications → Send Message).
    """
    queryset = PlatformNotificationLog.objects.select_related("client", "sent_by")
    serializer_class = PlatformNotificationLogSerializer
    permission_classes = [IsAdminUser]

    filter_backends = [DjangoFilterBackend, filters.OrderingFilter]
    filterset_fields = {
        "event": ["exact"],
        "status": ["exact"],
        "channel": ["exact"],
        "client": ["exact"],
        "created_at": ["gte", "lte"],
    }
    ordering_fields = ["created_at"]
    ordering = ["-created_at"]
