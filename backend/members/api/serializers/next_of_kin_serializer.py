# members/api/serializers/next_of_kin_serializer.py
import logging
from rest_framework import serializers
from members.models.member_next_of_kin import MemberNextOfKin

logger = logging.getLogger(__name__)


class NextOfKinReadSerializer(serializers.ModelSerializer):
    # Through the signed-in document view, never the storage URL.
    photo = serializers.SerializerMethodField()

    def get_photo(self, obj):
        if not obj.photo:
            return None
        from django.urls import reverse
        path = reverse("next-of-kin-photo", kwargs={"kin_id": obj.pk})
        request = self.context.get("request")
        return request.build_absolute_uri(path) if request else path

    class Meta:
        model  = MemberNextOfKin
        fields = [
            "id", "full_name", "phone_number", "alt_phone", "relationship",
            "address", "photo", "is_primary", "created_at", "updated_at",
        ]


class NextOfKinWriteSerializer(serializers.ModelSerializer):
    """Used for CREATE and UPDATE of a single next-of-kin via the dedicated endpoint."""

    # Picked from existing clients: their profile photo is copied (members.services.kin_photo).
    photo_from_member = serializers.IntegerField(required=False, allow_null=True, write_only=True)

    class Meta:
        model  = MemberNextOfKin
        fields = ["id", "full_name", "phone_number", "alt_phone", "relationship", "address", "photo", "is_primary",
                  "photo_from_member"]
        read_only_fields = ["id"]

    def validate(self, attrs):
        from members.services.kin_photo import apply_client_photo
        return apply_client_photo(attrs)

    def validate_full_name(self, value):
        # New entries only; an older one-name contact can still be edited.
        if self.instance is None and len(value.split()) < 2:
            raise serializers.ValidationError("Enter the next of kin's first and last name.")
        return value

    def validate_alt_phone(self, value):
        return self.validate_phone_number(value)

    def validate_phone_number(self, value):
        """Normalize if possible, but never reject — next-of-kin can be from any country."""
        if not value:
            return value
        try:
            from members.utils.normalize_phone import normalize_phone
            normalized = normalize_phone(value)
            if not normalized.startswith("Invalid"):
                return normalized
        except Exception:
            pass
        return value

    def create(self, validated_data):
        instance = MemberNextOfKin.objects.create(**validated_data)
        logger.info(f"[NextOfKin] Created {instance.full_name} for member {validated_data.get('member')}")
        return instance

    def update(self, instance, validated_data):
        for attr, value in validated_data.items():
            setattr(instance, attr, value)
        instance.save()
        return instance
