from rest_framework import serializers
from integrations.models.sms_configs import SMSConfig


def _strip_credential_fields(validated_data):
    """
    Trim whitespace from hand-typed/copy-pasted credential fields.
    A trailing space or newline pasted from a provider dashboard turns an
    otherwise-correct api_key/username into a silent auth failure at the
    gateway — strip before it ever reaches the encrypted field or the
    provider request.
    """
    for field in ("provider_name", "api_key", "username", "sender_id", "api_endpoint"):
        if field in validated_data and isinstance(validated_data[field], str):
            validated_data[field] = validated_data[field].strip()
    return validated_data


class SMSConfigSerializer(serializers.ModelSerializer):
    """Read — masks the encrypted API key, never returns the raw value."""
    api_key = serializers.SerializerMethodField()

    class Meta:
        model  = SMSConfig
        fields = [
            "id",
            "provider_name",
            "api_endpoint",
            "api_key",
            "username",
            "sender_id",
            "callback_url",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "created_at", "updated_at"]

    def get_api_key(self, obj):
        return "••••••••" if obj.api_key else None


class SMSConfigCreateSerializer(serializers.ModelSerializer):
    """Write — POST. Sets tenant from serializer context."""

    class Meta:
        model  = SMSConfig
        fields = [
            "provider_name",
            "api_endpoint",
            "api_key",
            "username",
            "sender_id",
            "callback_url",
        ]

    def create(self, validated_data):
        validated_data = _strip_credential_fields(validated_data)
        tenant = self.context["tenant"]
        return SMSConfig.objects.create(tenant=tenant, **validated_data)


class SMSConfigUpdateSerializer(serializers.ModelSerializer):
    """Write — PATCH. Blank api_key is dropped to preserve existing encrypted value."""
    api_key = serializers.CharField(required=False, allow_blank=True)

    class Meta:
        model  = SMSConfig
        fields = [
            "provider_name",
            "api_endpoint",
            "api_key",
            "username",
            "sender_id",
            "callback_url",
        ]

    def update(self, instance, validated_data):
        if not validated_data.get("api_key"):
            validated_data.pop("api_key", None)
        validated_data = _strip_credential_fields(validated_data)
        for attr, value in validated_data.items():
            setattr(instance, attr, value)
        instance.save()
        return instance
