# api/serializers/tenant_mpesa.py
from rest_framework import serializers
from integrations.models.mpesa_config import TenantMpesaConfig

# Daraja hosts. Every endpoint of a paybill lives on one of them.
DARAJA_HOSTS = {
    "sandbox": "https://sandbox.safaricom.co.ke",
    "live": "https://api.safaricom.co.ke",
}


def _environment_urls(host):
    return {
        "base_url": host,
        "access_token_url": f"{host}/oauth/v1/generate?grant_type=client_credentials",
        "c2b_register_url": f"{host}/mpesa/c2b/v2/registerurl",
        "b2c_payment_url": f"{host}/mpesa/b2c/v3/paymentrequest",
        "stk_push_url": f"{host}/mpesa/stkpush/v1/processrequest",
    }


class TenantMpesaConfigSerializer(serializers.ModelSerializer):
    url_registration = serializers.SerializerMethodField()
    # Sandbox or Live — sets every Daraja endpoint of the paybill at once.
    environment = serializers.ChoiceField(choices=list(DARAJA_HOSTS), required=False, write_only=True)

    class Meta:
        model = TenantMpesaConfig
        exclude = ("tenant",)
        # A till's store number defaults to its till number (see validate).
        extra_kwargs = {"shortcode": {"required": False, "allow_blank": True}}

        read_only_fields = [
            "id",
            "created_at",
            "updated_at",
            # auto-generated URLs
            "b2c_callback_url",
            "b2c_timeout_url",
            "c2b_confirmation_url",
            "c2b_validation_url",
            "stk_callback_url",
        ]

    def get_url_registration(self, obj):
        from integrations.models.register_urls import TenantMpesaURLRegistration
        reg = TenantMpesaURLRegistration.objects.filter(short_code=obj.shortcode).first()
        if not reg:
            return None
        return {
            "is_registered": reg.is_registered,
            "registered_at": reg.registered_at,
            "response_description": reg.response_description,
        }

    def validate(self, attrs):
        env = attrs.pop("environment", None)
        if env:
            attrs.update(_environment_urls(DARAJA_HOSTS[env]))

        def current(field):
            if field in attrs:
                return attrs[field]
            return getattr(self.instance, field, "") if self.instance else ""

        account_type = current("account_type") or TenantMpesaConfig.PAYBILL
        if account_type == TenantMpesaConfig.TILL:
            till = (current("till_number") or "").strip()
            if not till:
                raise serializers.ValidationError({"till_number": "Enter the till number customers pay to."})
            attrs["till_number"] = till
            # Store number defaults to the till when the business has one till.
            if not (current("shortcode") or "").strip():
                attrs["shortcode"] = till
            clash = TenantMpesaConfig.objects.filter(till_number=till)
            if self.instance:
                clash = clash.exclude(pk=self.instance.pk)
            if clash.exists():
                raise serializers.ValidationError({"till_number": "This till is already set up."})
        else:
            attrs["till_number"] = ""
            if not (current("shortcode") or "").strip():
                raise serializers.ValidationError({"shortcode": "Enter the paybill number."})
            # B2C credentials — paybills send disbursements.
            for field, label in (("initiator_name", "Initiator name"), ("initiator_password", "Initiator password")):
                if not current(field):
                    raise serializers.ValidationError({field: f"{label} is required for a paybill."})

        shortcode = (current("shortcode") or "").strip()
        attrs["shortcode"] = shortcode
        clash = TenantMpesaConfig.objects.filter(shortcode=shortcode)
        if self.instance:
            clash = clash.exclude(pk=self.instance.pk)
        if clash.exists():
            raise serializers.ValidationError({"shortcode": "This shortcode is already set up."})
        return attrs

  
    def to_representation(self, instance):
        data = super().to_representation(instance)
        data["environment"] = "sandbox" if "sandbox." in (instance.base_url or "") else "live"

        # mask secrets
        sensitive = [
            "passkey",
            "consumer_key",
            "consumer_secret",
            "initiator_password",
            "security_credential",
            "stk_passkey",
        ]

        for field in sensitive:
            if field in data:
                data[field] = "********"

        return data

 
    def create(self, validated_data):
        tenant = self.context["request"].tenant
        validated_data["tenant"] = tenant
        return super().create(validated_data)

    def update(self, instance, validated_data):
        tenant = self.context["request"].tenant

        if instance.tenant != tenant:
            raise serializers.ValidationError("You cannot modify another tenant's config.")

        return super().update(instance, validated_data)
