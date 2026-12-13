from rest_framework import serializers
from support.models.support_ticket import SupportTicket


class SupportTicketSerializer(serializers.ModelSerializer):
    """Full read serializer — used for listing and retrieving tickets."""

    class Meta:
        model = SupportTicket
        fields = [
            "id",
            "ticket_number",
            "name",
            "email",
            "subject",
            "description",
            "category",
            "priority",
            "status",
            "slack_notified",
            "created_at",
            "updated_at",
        ]
        read_only_fields = [
            "id",
            "ticket_number",
            "status",
            "slack_notified",
            "created_at",
            "updated_at",
        ]


class SupportTicketCreateSerializer(serializers.ModelSerializer):
    """Write serializer — used when a client submits a new ticket."""

    class Meta:
        model = SupportTicket
        fields = [
            "name",
            "email",
            "subject",
            "description",
            "category",
            "priority",
        ]

    def validate_subject(self, value):
        if len(value.strip()) < 5:
            raise serializers.ValidationError("Subject must be at least 5 characters.")
        return value.strip()

    def validate_description(self, value):
        if len(value.strip()) < 10:
            raise serializers.ValidationError("Description must be at least 10 characters.")
        return value.strip()


class SupportTicketStatusUpdateSerializer(serializers.ModelSerializer):
    """Partial update serializer — for changing ticket status only."""

    class Meta:
        model = SupportTicket
        fields = ["status"]