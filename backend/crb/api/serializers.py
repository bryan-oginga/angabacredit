import json

from rest_framework import serializers

from crb.models import CRBConnection, CreditCheck
from crb.providers.registry import get_provider_class

MASK = "••••••••"


class CRBConnectionSerializer(serializers.ModelSerializer):
    # Write: the provider's fields as {key: value}. Read: the same, secrets masked.
    credentials = serializers.DictField(child=serializers.CharField(allow_blank=True), required=False)
    provider_name = serializers.SerializerMethodField()

    class Meta:
        model = CRBConnection
        fields = ["id", "provider", "provider_name", "label", "is_active", "is_default", "credentials",
                  "created_at", "updated_at"]
        read_only_fields = ["created_at", "updated_at"]

    def get_provider_name(self, obj):
        cls = obj.provider_class
        return cls.name if cls else obj.provider

    def to_representation(self, obj):
        data = super().to_representation(obj)
        cls = obj.provider_class
        stored = obj.credentials
        data["credentials"] = {
            f.key: (MASK if stored.get(f.key) else "") if f.secret else stored.get(f.key, f.default)
            for f in (cls.fields if cls else [])
        }
        return data

    def validate_provider(self, value):
        cls = get_provider_class(value)
        if cls is None:
            raise serializers.ValidationError("Unknown credit bureau.")
        if self.instance and self.instance.provider != value:
            raise serializers.ValidationError("A connection can't be moved to another bureau — add a new one.")
        if not self.instance and CRBConnection.objects.filter(provider=value).exists():
            raise serializers.ValidationError(f"{cls.name} is already connected — edit that connection instead.")
        return value

    def validate(self, attrs):
        provider = attrs.get("provider") or (self.instance.provider if self.instance else None)
        cls = get_provider_class(provider)
        if cls is None:
            raise serializers.ValidationError({"provider": "Choose a credit bureau."})
        submitted = attrs.pop("credentials", None)
        stored = dict(self.instance.credentials) if self.instance else {}
        if submitted is not None or not self.instance:
            submitted = submitted or {}
            merged = {}
            missing = []
            for f in cls.fields:
                value = (submitted.get(f.key) or "").strip()
                if f.secret and (not value or value == MASK):
                    value = stored.get(f.key, "")       # blank secret = keep the saved one
                if not value:
                    value = f.default
                if f.type == "choice" and value and value not in {v for v, _ in f.choices}:
                    raise serializers.ValidationError({"credentials": {f.key: "Pick one of the listed options."}})
                if f.required and not value:
                    missing.append(f.label)
                merged[f.key] = value
            if missing:
                raise serializers.ValidationError({"credentials": {"missing": "Fill in: " + ", ".join(missing)}})
            attrs["credentials_json"] = json.dumps(merged)
        return attrs

    def save(self, **kwargs):
        obj = super().save(**kwargs)
        if obj.is_default:
            CRBConnection.objects.exclude(pk=obj.pk).filter(is_default=True).update(is_default=False)
        elif not CRBConnection.objects.filter(is_default=True).exists():
            obj.is_default = True
            obj.save(update_fields=["is_default"])
        return obj


class CreditCheckSerializer(serializers.ModelSerializer):
    provider_name = serializers.CharField(read_only=True)
    status_label = serializers.CharField(source="get_status_display", read_only=True)
    listing_label = serializers.CharField(source="get_listing_display", read_only=True)
    requested_by_name = serializers.SerializerMethodField()
    member_name = serializers.SerializerMethodField()
    loan_ref = serializers.CharField(source="loan.application_ref", read_only=True, default=None)

    class Meta:
        model = CreditCheck
        fields = [
            "id", "member", "member_name", "loan", "loan_ref", "provider", "provider_name", "source",
            "status", "status_label", "identity_type", "identity_number", "score", "grade", "listing",
            "listing_label", "open_accounts", "non_performing_accounts", "total_outstanding", "total_arrears",
            "bureau_reference", "summary", "error", "consent_confirmed", "note", "requested_by_name", "created_at",
        ]

    def get_requested_by_name(self, obj):
        u = obj.requested_by
        return f"{u.first_name} {u.last_name}".strip() if u else ""

    def get_member_name(self, obj):
        tu = obj.member.tenant_user
        return f"{tu.first_name} {tu.last_name}".strip()


class CreditCheckDetailSerializer(CreditCheckSerializer):
    class Meta(CreditCheckSerializer.Meta):
        fields = CreditCheckSerializer.Meta.fields + ["raw_response"]
