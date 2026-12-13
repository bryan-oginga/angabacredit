# members/api/serializers/guarantor_serializer.py
import logging
from rest_framework import serializers
from members.models.member_gaurantor import MemberGuarantor

logger = logging.getLogger(__name__)


class GuarantorReadSerializer(serializers.ModelSerializer):
    """Full read representation, including document URLs."""

    id_document_url        = serializers.SerializerMethodField()
    secondary_document_url = serializers.SerializerMethodField()
    other_document_url     = serializers.SerializerMethodField()

    class Meta:
        model  = MemberGuarantor
        fields = [
            "id", "full_name", "phone_number", "relationship",
            "id_number", "address", "is_primary",
            "id_document_url", "secondary_document_url", "other_document_url",
            "created_at", "updated_at",
        ]

    def _url(self, obj, field_name):
        # Proxy through an authenticated view instead of exposing
        # Cloudinary's raw, permanent, unauthenticated URL directly — see
        # members/api/views/secure_document.py.
        if not getattr(obj, field_name, None):
            return None
        from django.urls import reverse
        path = reverse("guarantor-document", kwargs={"guarantor_id": obj.id, "field_name": field_name})
        request = self.context.get("request")
        return request.build_absolute_uri(path) if request else path

    def get_id_document_url(self, obj):        return self._url(obj, "id_document")
    def get_secondary_document_url(self, obj): return self._url(obj, "secondary_document")
    def get_other_document_url(self, obj):     return self._url(obj, "other_document")


class GuarantorWriteSerializer(serializers.ModelSerializer):
    """Used for CREATE and UPDATE of a single guarantor via the dedicated endpoint."""

    id_document        = serializers.FileField(required=False, allow_null=True)
    secondary_document = serializers.FileField(required=False, allow_null=True)
    other_document     = serializers.FileField(required=False, allow_null=True)

    class Meta:
        model  = MemberGuarantor
        fields = [
            "id", "full_name", "phone_number", "relationship",
            "id_number", "address", "is_primary",
            "id_document", "secondary_document", "other_document",
        ]
        read_only_fields = ["id"]

    def validate_phone_number(self, value):
        """
        Normalize if possible, but never reject — guarantors can be
        from any country and may have formats the normalizer doesn't know.
        """
        if not value:
            return value
        try:
            from members.utils.normalize_phone import normalize_phone
            normalized = normalize_phone(value)
            if not normalized.startswith("Invalid"):
                return normalized
        except Exception:
            pass
        return value   # keep as-is if normalization fails

    def validate(self, attrs):
        """The organisation's "no loan of their own" rule (loans.services.guarantor_rules)."""
        from loans.services.guarantor_rules import open_loan_block
        attrs = super().validate(attrs)
        inst = self.instance
        details = {
            "id_number": attrs.get("id_number", getattr(inst, "id_number", "")),
            "phone_number": attrs.get("phone_number", getattr(inst, "phone_number", "")),
        }
        changed = inst is None or any(details[k] != getattr(inst, k, "") for k in details)
        if changed:
            applicant = getattr(inst, "member", None) or self.context.get("member")
            blocked = open_loan_block(details, applicant)
            if blocked:
                raise serializers.ValidationError(blocked)
        return attrs

    def create(self, validated_data):
        instance = MemberGuarantor.objects.create(**validated_data)
        logger.info(f"[Guarantor] Created {instance.full_name} for member {validated_data.get('member')}")
        return instance

    def update(self, instance, validated_data):
        file_fields = ["id_document", "secondary_document", "other_document"]
        for field in file_fields:
            if field in validated_data and validated_data[field] is None:
                pass   # explicit null → clear
            elif field not in validated_data:
                validated_data.pop(field, None)   # not supplied → leave alone

        for attr, value in validated_data.items():
            setattr(instance, attr, value)
        instance.save()
        return instance


class GuarantorInlineSerializer(serializers.Serializer):
    """
    Lightweight serializer used inside AddMemberSerializer when creating a
    member with guarantor data in the same request (JSON array in FormData).
    Phone number is NEVER rejected — normalize if possible, keep raw otherwise.
    """

    full_name    = serializers.CharField(max_length=150)
    phone_number = serializers.CharField(max_length=30, required=False, allow_blank=True, default="")
    relationship = serializers.CharField(max_length=50,  required=False, allow_blank=True, default="")
    id_number    = serializers.CharField(max_length=30,  required=False, allow_blank=True, default="")
    address      = serializers.CharField(max_length=255, required=False, allow_blank=True, default="")
    is_primary   = serializers.BooleanField(required=False, default=False)

    def validate_phone_number(self, value):
        if not value:
            return value
        try:
            from members.utils.normalize_phone import normalize_phone
            normalized = normalize_phone(value)
            if not normalized.startswith("Invalid"):
                return normalized
        except Exception:
            pass
        return value   # keep as-is — don't reject foreign numbers