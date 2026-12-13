import ipaddress

from rest_framework import serializers
from integrations.models.ussd_configs import USSDProviderConfig

Provider = USSDProviderConfig.Provider

WRITE_FIELDS = [
    "provider",
    "provider_name",
    "ussd_code",
    "api_username",
    "api_key",
    "callback_secret",
    "sandbox_callback_secret",
    "allowed_ips",
    "is_live",
    "is_active",
]


class USSDConfigSerializer(serializers.ModelSerializer):
    """Read — never returns raw secrets, only whether each one is set."""
    api_key             = serializers.SerializerMethodField()
    has_api_key         = serializers.SerializerMethodField()
    has_callback_secret = serializers.SerializerMethodField()
    has_sandbox_callback_secret = serializers.SerializerMethodField()

    class Meta:
        model  = USSDProviderConfig
        fields = [
            "id",
            "provider",
            "provider_name",
            "ussd_code",
            "api_username",
            "api_key",
            "has_api_key",
            "has_callback_secret",
            "has_sandbox_callback_secret",
            "allowed_ips",
            "is_live",
            "is_active",
            "callback_url",
            "created_at",
            "updated_at",
        ]
        read_only_fields = fields

    def get_api_key(self, obj):
        return "••••••••" if obj.api_key else None

    def get_has_api_key(self, obj):
        return bool(obj.api_key)

    def get_has_callback_secret(self, obj):
        return bool(obj.callback_secret)

    def get_has_sandbox_callback_secret(self, obj):
        return bool(obj.sandbox_callback_secret)


class _USSDConfigWriteMixin:
    """
    Requires the active provider's credentials — Africa's Talking needs an
    API username + key; Brilio and other gateways need the callback secret
    (and a name, for other). On update, a blank secret keeps the stored one,
    so a value only counts as missing when it's neither sent nor saved.
    """

    def validate_allowed_ips(self, value):
        if value in (None, ""):
            return []
        if isinstance(value, str):
            value = value.replace(",", "\n").splitlines()
        if not isinstance(value, list):
            raise serializers.ValidationError("Enter IP addresses, one per line.")
        cleaned = []
        for raw in value:
            entry = str(raw).strip()
            if not entry:
                continue
            try:
                net = ipaddress.ip_network(entry, strict=False)
            except ValueError:
                raise serializers.ValidationError(f"'{entry}' isn't a valid IP address or range.")
            # Store single hosts as plain IPs, ranges in CIDR form
            cleaned.append(str(net.network_address) if net.num_addresses == 1 else str(net))
        if len(cleaned) > 50:
            raise serializers.ValidationError("At most 50 entries.")
        return list(dict.fromkeys(cleaned))

    def validate(self, attrs):
        instance = getattr(self, "instance", None)

        def value(field):
            sent = attrs.get(field)
            if sent:
                return sent
            return getattr(instance, field, "") if instance else ""

        provider = attrs.get("provider") or (instance.provider if instance else Provider.AFRICAS_TALKING)
        # A stored secret belongs to the provider it was saved for
        switching = instance is not None and instance.provider != provider
        errors = {}
        if provider in USSDProviderConfig.SECRET_PROVIDERS:
            secret = attrs.get("callback_secret") or ("" if switching else value("callback_secret"))
            if not secret:
                errors["callback_secret"] = "Enter the callback secret your gateway sends."
            if provider == Provider.OTHER and not (attrs.get("provider_name") or "").strip() \
                    and (switching or not instance or not instance.provider_name.strip()):
                errors["provider_name"] = "Enter the provider's name."
        else:
            if not value("api_username"):
                errors["api_username"] = "API username is required for Africa's Talking."
            if not (attrs.get("api_key") or ("" if switching else value("api_key"))):
                errors["api_key"] = "API key is required for Africa's Talking."
        if errors:
            raise serializers.ValidationError(errors)
        return attrs


class USSDConfigCreateSerializer(_USSDConfigWriteMixin, serializers.ModelSerializer):
    """Write — POST. callback_url is set in model.save()."""
    api_key         = serializers.CharField(required=False, allow_blank=True)
    callback_secret = serializers.CharField(required=False, allow_blank=True)
    sandbox_callback_secret = serializers.CharField(required=False, allow_blank=True)
    allowed_ips     = serializers.JSONField(required=False)

    class Meta:
        model  = USSDProviderConfig
        fields = WRITE_FIELDS
        extra_kwargs = {"provider_name": {"required": False, "allow_blank": True}}

    def create(self, validated_data):
        tenant = self.context["tenant"]
        return USSDProviderConfig.objects.create(tenant=tenant, **validated_data)


class USSDConfigUpdateSerializer(_USSDConfigWriteMixin, serializers.ModelSerializer):
    """
    Write — PATCH. Blank secrets are dropped to preserve existing encrypted
    values; `clear_sandbox_callback_secret: true` removes the sandbox secret.
    """
    clear_sandbox_callback_secret = serializers.BooleanField(required=False, write_only=True)
    api_key         = serializers.CharField(required=False, allow_blank=True)
    callback_secret = serializers.CharField(required=False, allow_blank=True)
    sandbox_callback_secret = serializers.CharField(required=False, allow_blank=True)
    allowed_ips     = serializers.JSONField(required=False)

    class Meta:
        model  = USSDProviderConfig
        fields = WRITE_FIELDS + ["clear_sandbox_callback_secret"]
        extra_kwargs = {"provider_name": {"required": False, "allow_blank": True}}

    def update(self, instance, validated_data):
        clear_sandbox = validated_data.pop("clear_sandbox_callback_secret", False)
        for secret in ("api_key", "callback_secret", "sandbox_callback_secret"):
            if not validated_data.get(secret):
                validated_data.pop(secret, None)
        if clear_sandbox and "sandbox_callback_secret" not in validated_data:
            validated_data["sandbox_callback_secret"] = ""
        for attr, value in validated_data.items():
            setattr(instance, attr, value)
        instance.save()
        return instance
