from rest_framework import serializers

from communications.models import MessageTemplate


class MessageTemplateSerializer(serializers.ModelSerializer):
    updated_by_email = serializers.EmailField(source="updated_by.email", read_only=True, default=None)

    class Meta:
        model = MessageTemplate
        fields = [
            "id", "event_key", "name", "description", "default_subject",
            "email_body", "sms_body", "merge_fields", "is_automated", "is_active",
            "updated_by_email", "created_at", "updated_at",
        ]
        read_only_fields = ["id", "is_automated", "updated_by_email", "created_at", "updated_at"]

    def update(self, instance, validated_data):
        # event_key is the dispatcher lookup key for automated templates —
        # changing it on an existing row would silently detach it from its
        # trigger. Only mutable on creation of a new (ad-hoc) template.
        validated_data.pop("event_key", None)
        return super().update(instance, validated_data)
