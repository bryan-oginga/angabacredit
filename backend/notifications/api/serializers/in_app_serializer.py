from rest_framework import serializers

from notifications.models.in_app import InAppNotification


class InAppNotificationSerializer(serializers.ModelSerializer):
    class Meta:
        model = InAppNotification
        fields = [
            "id", "event_type", "priority", "title", "message", "data",
            "is_read", "read_at", "is_dismissed", "dismissed_at", "created_at",
        ]
        read_only_fields = fields
