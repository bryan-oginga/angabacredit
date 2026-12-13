from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import generics
from rest_framework.response import Response
from rest_framework.views import APIView

from lendpoint.common.permissions.base import IsAuthenticated, HasTenantProfile
from notifications.models.in_app import InAppNotification
from notifications.api.serializers.in_app_serializer import InAppNotificationSerializer


class NotificationListView(generics.ListAPIView):
    """
    GET /api/v1/notifications/ — the logged-in user's own notification
    inbox (staff or member — this is role-agnostic, filtered by user_id
    only, same as the WebSocket consumer). Dismissed notifications are
    excluded by default; pass ?include_dismissed=1 to see them.
    """

    serializer_class = InAppNotificationSerializer
    permission_classes = [IsAuthenticated, HasTenantProfile]

    def get_queryset(self):
        qs = InAppNotification.objects.filter(user_id=self.request.user.id)
        if self.request.query_params.get("include_dismissed") != "1":
            qs = qs.filter(is_dismissed=False)
        is_read = self.request.query_params.get("is_read")
        if is_read is not None:
            qs = qs.filter(is_read=is_read.lower() in ("1", "true"))
        return qs


class NotificationUnreadCountView(APIView):
    """GET /api/v1/notifications/unread-count/"""

    permission_classes = [IsAuthenticated, HasTenantProfile]

    def get(self, request):
        count = InAppNotification.objects.filter(
            user_id=request.user.id, is_read=False, is_dismissed=False,
        ).count()
        return Response({"count": count})


class NotificationMarkReadView(APIView):
    """POST /api/v1/notifications/<id>/mark-read/"""

    permission_classes = [IsAuthenticated, HasTenantProfile]

    def post(self, request, id):
        notification = get_object_or_404(InAppNotification, pk=id, user_id=request.user.id)
        notification.mark_read()
        return Response(InAppNotificationSerializer(notification).data)


class NotificationMarkAllReadView(APIView):
    """POST /api/v1/notifications/mark-all-read/"""

    permission_classes = [IsAuthenticated, HasTenantProfile]

    def post(self, request):
        InAppNotification.objects.filter(
            user_id=request.user.id, is_read=False,
        ).update(is_read=True, read_at=timezone.now())
        return Response({"detail": "All notifications marked as read."})


class NotificationDismissView(APIView):
    """POST /api/v1/notifications/<id>/dismiss/ — soft-dismiss ("Clear").
    Kept in the DB (not deleted) for later audit/reporting; just excluded
    from the default inbox list."""

    permission_classes = [IsAuthenticated, HasTenantProfile]

    def post(self, request, id):
        notification = get_object_or_404(InAppNotification, pk=id, user_id=request.user.id)
        notification.dismiss()
        return Response(InAppNotificationSerializer(notification).data)


class NotificationDismissAllView(APIView):
    """POST /api/v1/notifications/dismiss-all/ — "Clear all"."""

    permission_classes = [IsAuthenticated, HasTenantProfile]

    def post(self, request):
        InAppNotification.objects.filter(
            user_id=request.user.id, is_dismissed=False,
        ).update(is_dismissed=True, dismissed_at=timezone.now())
        return Response({"detail": "All notifications cleared."})
