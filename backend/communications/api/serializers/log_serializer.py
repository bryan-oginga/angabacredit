from rest_framework import serializers

from communications.models import PlatformNotificationLog


class PlatformNotificationLogSerializer(serializers.ModelSerializer):
    client_name = serializers.CharField(source="client.organization_name", read_only=True, default=None)
    sent_by_email = serializers.EmailField(source="sent_by.email", read_only=True, default=None)

    class Meta:
        model = PlatformNotificationLog
        fields = [
            "id", "event", "client", "client_name", "channel", "status",
            "recipient_email", "recipient_phone", "error", "sent_by_email",
            "metadata", "created_at",
        ]
