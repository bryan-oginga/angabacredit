from django.conf import settings
from django.db import connection as db_connection
from rest_framework import serializers

from banking.models import BankConnection, BankPayout, BankTransaction
from banking.providers.registry import get_provider_class

MASK = "••••••••"


class BankConnectionSerializer(serializers.ModelSerializer):
    # Write: the provider's fields as {key: value}. Read: the same, secrets masked.
    credentials = serializers.DictField(child=serializers.CharField(allow_blank=True), required=False)
    provider_name = serializers.SerializerMethodField()
    capabilities = serializers.SerializerMethodField()
    webhook_url = serializers.SerializerMethodField()
    public_details = serializers.SerializerMethodField()

    class Meta:
        model = BankConnection
        fields = [
            "id", "provider", "provider_name", "capabilities", "label", "account_number", "account_name",
            "short_code", "collections_enabled", "payouts_enabled", "is_active", "credentials",
            "webhook_url", "webhook_username", "webhook_password", "public_details", "ledger_account_code",
            "last_synced_at", "sync_error", "created_at", "updated_at",
        ]
        read_only_fields = ["webhook_username", "webhook_password", "ledger_account_code", "last_synced_at",
                            "sync_error", "created_at", "updated_at"]

    def get_provider_name(self, obj):
        cls = obj.provider_class
        return cls.name if cls else obj.provider

    def get_capabilities(self, obj):
        cls = obj.provider_class
        return sorted(cls.capabilities) if cls else []

    def get_webhook_url(self, obj):
        domain = getattr(settings, "MPESA_CALLBACK_DOMAIN", f"api.{settings.BASE_DOMAIN}")
        return f"https://{domain}/banking/hooks/{db_connection.schema_name}/{obj.callback_token}/"

    def get_public_details(self, obj):
        cls = obj.provider_class
        return cls.public_details(obj.credentials) if cls else {}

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
            raise serializers.ValidationError("Unknown bank.")
        if not cls.available:
            raise serializers.ValidationError(f"{cls.name} isn't available yet.")
        if self.instance and self.instance.provider != value:
            raise serializers.ValidationError("A bank account can't be moved to another bank — add a new one.")
        return value

    def validate_account_number(self, value):
        value = "".join((value or "").split())
        if not value:
            raise serializers.ValidationError("Enter the account number.")
        return value

    def validate_short_code(self, value):
        return (value or "").strip().upper()

    def validate(self, attrs):
        provider = attrs.get("provider") or (self.instance.provider if self.instance else None)
        cls = get_provider_class(provider)
        if cls is None:
            raise serializers.ValidationError({"provider": "Choose a bank."})
        submitted = attrs.pop("credentials", None)
        stored = dict(self.instance.credentials) if self.instance else {}
        if submitted is not None or not self.instance:
            submitted = submitted or {}
            known = {f.key: f for f in cls.fields}
            unknown = set(submitted) - set(known)
            if unknown:
                raise serializers.ValidationError({"credentials": f"Not a {cls.short_name or cls.name} setting: "
                                                                  f"{', '.join(sorted(unknown))}"})
            errors = {}
            for f in cls.fields:
                value = (submitted.get(f.key) or "").strip()
                if f.secret and (not value or value == MASK):
                    value = stored.get(f.key, "")           # left blank on edit = keep the saved secret
                if not value and f.default:
                    value = f.default
                if f.choices and value and value not in [v for v, _ in f.choices]:
                    errors[f.key] = f"Choose one of: {', '.join(v for v, _ in f.choices)}."
                if f.required and not value:
                    errors[f.key] = f"{f.label} is required."
                stored[f.key] = value
            if errors:
                raise serializers.ValidationError({"credentials": errors})
        attrs["_credentials"] = cls.prepare_credentials(stored)

        payouts_on = attrs.get("payouts_enabled", self.instance.payouts_enabled if self.instance else False)
        missing = cls.check_settings(attrs["_credentials"], payouts_on)
        if missing:
            raise serializers.ValidationError({"credentials": missing})

        if attrs.get("payouts_enabled") and "payout_mobile" not in cls.capabilities \
                and "payout_bank" not in cls.capabilities:
            raise serializers.ValidationError({"payouts_enabled": f"{cls.name} can't send money yet."})

        account = attrs.get("account_number") or (self.instance.account_number if self.instance else None)
        clash = BankConnection.objects.filter(provider=provider, account_number=account)
        if self.instance:
            clash = clash.exclude(pk=self.instance.pk)
        if clash.exists():
            raise serializers.ValidationError({"account_number": "This account is already connected."})
        return attrs

    def create(self, validated_data):
        creds = validated_data.pop("_credentials")
        conn = BankConnection(**validated_data)
        conn.credentials = creds
        conn.save()
        return conn

    def update(self, instance, validated_data):
        creds = validated_data.pop("_credentials")
        for k, v in validated_data.items():
            setattr(instance, k, v)
        instance.credentials = creds
        instance.save()
        return instance


class BankTransactionSerializer(serializers.ModelSerializer):
    bank = serializers.CharField(source="connection.display_name", read_only=True)
    loan_ref = serializers.CharField(source="loan.application_ref", read_only=True, default=None)
    status_display = serializers.CharField(source="get_status_display", read_only=True)

    class Meta:
        model = BankTransaction
        fields = ["id", "bank", "bank_reference", "amount", "currency", "received_at", "account_reference",
                  "parsed_reference", "payer_name", "payer_phone", "payment_mode", "status", "status_display",
                  "loan", "loan_ref", "note"]


class BankPayoutSerializer(serializers.ModelSerializer):
    bank = serializers.CharField(source="connection.display_name", read_only=True)
    loan_ref = serializers.CharField(source="loan.application_ref", read_only=True)
    destination = serializers.CharField(source="destination_label", read_only=True)
    status_display = serializers.CharField(source="get_status_display", read_only=True)

    class Meta:
        model = BankPayout
        fields = ["id", "bank", "loan", "loan_ref", "reference", "channel", "amount", "destination",
                  "destination_name", "status", "status_display", "bank_transaction_id", "result_code",
                  "result_message", "created_at", "sent_at", "completed_at"]
