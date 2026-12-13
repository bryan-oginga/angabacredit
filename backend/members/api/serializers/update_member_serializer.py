# members/api/serializers/update_member_serializer.py
# Full replacement — adds business doc fields + guarantor read in to_representation
import json
import logging

logger = logging.getLogger(__name__)
from rest_framework import serializers
from members.models import Member
from members.models.member_access_channel import MemberAccessChannel
from tenant_accounts.models import TenantUser


class UpdateMemberSerializer(serializers.ModelSerializer):
    credit_score = serializers.IntegerField(required=False, min_value=0, max_value=100)
    loan_limit   = serializers.DecimalField(required=False, max_digits=12, decimal_places=2)
    CRB_status   = serializers.ChoiceField(choices=["Positive", "Negative"], required=False, allow_blank=True)

    # Read-only here — phone/email are the shared login identity (see
    # TenantUser._sync_auth_user), so changing them requires OTP
    # verification of the NEW value via the dedicated contact-change
    # endpoints, not a silent field edit on this generic update.
    email = serializers.EmailField(source="tenant_user.email", read_only=True)
    phone = serializers.CharField(source="tenant_user.phone_number", read_only=True)

    first_name  = serializers.CharField(source="tenant_user.first_name",  required=False)
    middle_name = serializers.CharField(source="tenant_user.middle_name", required=False, allow_blank=True)
    last_name   = serializers.CharField(source="tenant_user.last_name",   required=False)

    access_channels = serializers.JSONField(required=False, write_only=True)
    is_kyc_verified = serializers.BooleanField(required=False)
    profile_picture = serializers.ImageField(required=False, allow_null=True)

    class Meta:
        model  = Member
        fields = [
            "id", "membership_number",
            "first_name", "middle_name", "last_name",
            "email", "phone", "id_number",
            "city", "town", "landmark",
            "title", "gender", "date_of_birth", "business_name", "account_type", "address", "county", "postal_code",
            "district", "sub_county", "parish", "village",
            "alt_phone", "kra_pin_number", "employer", "payroll_number",
            "home_latitude", "home_longitude", "business_latitude", "business_longitude",
            "credit_score", "loan_limit", "CRB_status",
            "is_kyc_verified",
            "registration_fee_paid", "registration_fee_mode", "rollover_eligible", "overdue_strategy", "maturity_action",
            "sms_promotions_opt_out",
            # personal documents
            "identification_document", "id_document_front", "id_document_back", "profile_picture", "house_photo",
            # business documents
            "business_licence", "kra_pin", "business_other", "financial_statement",
            "access_channels",
            # who brought them in (commissions)
            "referred_by", "referred_by_staff",
        ]
        read_only_fields = ["id", "membership_number", "created_at", "updated_at"]
        extra_kwargs = {
            "referred_by_staff": {
                "queryset": TenantUser.objects.exclude(role__in=("member", "investor")),
            },
        }

    # ── Validators ────────────────────────────────────────────────────────────

    def validate_account_type(self, value):
        from members.services.required_fields import match_account_type
        value = (value or "").strip()
        # A label the organisation has since removed stays on the clients who have it.
        if self.instance is not None and value == self.instance.account_type:
            return value
        if not value:
            return ""
        match = match_account_type(value)
        if match is None:
            raise serializers.ValidationError("Choose one of your organisation's account types.")
        return match

    def validate_alt_phone(self, value):
        """Normalized if possible; numbers migrated from other systems are kept as they came."""
        from members.utils.normalize_phone import normalize_phone
        normalized = normalize_phone(value) if value else ""
        return value if normalized.startswith("Invalid") else normalized

    def validate_maturity_action(self, value):
        from loans.services.maturity_service import ACTIONS
        value = (value or "").strip()
        if value not in ACTIONS | {"", "none"}:
            raise serializers.ValidationError("Choose one of the at-maturity actions.")
        if value == "write_off":
            request = self.context.get("request")
            tu = getattr(request, "tenant_user", None)
            if tu is None or not tu.has_module_perm("loans", "write_off"):
                raise serializers.ValidationError("Only staff who can write off loans can choose write-off.")
        return value

    def validate(self, attrs):
        from lendpoint.common.geo import valid
        for prefix in ("home", "business"):
            lat_key, lng_key = f"{prefix}_latitude", f"{prefix}_longitude"
            if lat_key in attrs or lng_key in attrs:
                lat, lng = attrs.get(lat_key), attrs.get(lng_key)
                if (lat is None) != (lng is None):
                    raise serializers.ValidationError({lat_key: "Set both latitude and longitude, or clear both."})
                if lat is not None and not valid(lat, lng):
                    raise serializers.ValidationError({lat_key: "That isn't a valid map location."})
        # Who earns the commission is a money decision: changing it on an existing
        # client needs commissions.pay, so nobody can credit themselves by editing.
        if self.instance is not None:
            changed = [
                f for f in ("referred_by", "referred_by_staff")
                if f in attrs and getattr(attrs[f], "pk", None) != getattr(self.instance, f"{f}_id")
            ]
            request = self.context.get("request")
            tu = getattr(request, "tenant_user", None) or getattr(getattr(request, "user", None), "tenant_profile", None)
            if changed and not (tu and tu.has_module_perm("commissions", "pay")):
                raise serializers.ValidationError(
                    {f: "Only staff who manage commissions can change this." for f in changed}
                )
        return attrs

    def validate_referred_by(self, value):
        if value is not None and self.instance is not None:
            if value.pk == self.instance.pk:
                raise serializers.ValidationError("A client can't refer themselves.")
            if value.referred_by_id == self.instance.pk:
                raise serializers.ValidationError("That client was referred by this one.")
        return value

    def validate_access_channels(self, value):
        if isinstance(value, str):
            try:
                value = json.loads(value)
            except (json.JSONDecodeError, TypeError):
                raise serializers.ValidationError(
                    "access_channels must be a valid JSON array string."
                )
        if not isinstance(value, list):
            raise serializers.ValidationError("access_channels must be a list.")

        valid_channels = {"USSD", "MOBILE", "WEB"}
        seen = set()
        result = []
        for item in value:
            if not isinstance(item, dict):
                raise serializers.ValidationError("Each channel entry must be an object.")
            channel = item.get("channel")
            if channel not in valid_channels:
                raise serializers.ValidationError(
                    f"'{channel}' is not a valid channel. Choose from {valid_channels}."
                )
            if channel in seen:
                raise serializers.ValidationError(
                    f"Duplicate channel '{channel}' in access_channels."
                )
            seen.add(channel)
            raw_enabled = item.get("is_enabled", False)
            if isinstance(raw_enabled, str):
                is_enabled = raw_enabled.lower() in ("true", "1")
            else:
                is_enabled = bool(raw_enabled)
            result.append({"channel": channel, "is_enabled": is_enabled})
        return result

    def validate_is_kyc_verified(self, value):
        logger.debug(f"[UpdateMember] is_kyc_verified raw={repr(value)} type={type(value).__name__}")
        if isinstance(value, bool):
            return value
        if isinstance(value, str):
            return value.lower() in ("true", "1", "yes")
        return bool(value)

    # ── Update ────────────────────────────────────────────────────────────────

    def validate_registration_fee_mode(self, value):
        from django.core.exceptions import ValidationError as DjangoValidationError
        from members.services.registration_fee import validate_mode
        try:
            value = validate_mode(value)
        except DjangoValidationError as e:
            raise serializers.ValidationError(e.messages)
        inst = self.instance
        if inst is not None and value != inst.registration_fee_mode and inst.registration_fee_loan_id                 and inst.registration_fee_loan.loan_status != "Rejected":
            raise serializers.ValidationError(
                f"The fee is already on loan {inst.registration_fee_loan.application_ref}.")
        return value

    def update(self, instance, validated_data):
        tenant_user_data     = validated_data.pop("tenant_user", {})
        access_channels_data = validated_data.pop("access_channels", None)
        profile_picture      = validated_data.pop("profile_picture", None)

        # 1. Update Member scalar + file fields
        for attr, value in validated_data.items():
            setattr(instance, attr, value)
        instance.save()

        # 2. Update TenantUser fields
        tenant_user = instance.tenant_user
        if tenant_user_data:
            for attr, value in tenant_user_data.items():
                setattr(tenant_user, attr, value)
        if profile_picture is not None:
            tenant_user.profile_picture = profile_picture
        if tenant_user_data or profile_picture is not None:
            tenant_user.save()

        # 3. Upsert access channels
        if access_channels_data is not None:
            for ch_data in access_channels_data:
                channel_obj, _ = MemberAccessChannel.objects.get_or_create(
                    member=instance,
                    channel=ch_data["channel"],
                )
                channel_obj.is_enabled = ch_data["is_enabled"]
                channel_obj.save()

        return instance

    # ── Response ──────────────────────────────────────────────────────────────

    # Member document fields exposed through an authenticated proxy view
    # instead of Cloudinary's raw, permanent, unauthenticated URL — see
    # members/api/views/secure_document.py. Kept in Meta.fields (above) so
    # they stay writable for uploads; only the READ side is replaced here.
    _PROXIED_DOCUMENT_FIELDS = (
        "identification_document", "id_document_front", "id_document_back",
        "business_licence", "kra_pin", "business_other", "financial_statement",
    )

    def to_representation(self, instance):
        rep = super().to_representation(instance)

        from django.urls import reverse
        request = self.context.get("request")

        for field_name in self._PROXIED_DOCUMENT_FIELDS:
            field_file = getattr(instance, field_name, None)
            if not field_file:
                rep[field_name] = None
                continue
            path = reverse("member-document", kwargs={"member_id": instance.id, "field_name": field_name})
            rep[field_name] = request.build_absolute_uri(path) if request else path

        # profile_picture now lives on TenantUser
        try:
            pic = instance.tenant_user.profile_picture
            if pic:
                rep["profile_picture"] = (
                    request.build_absolute_uri(pic.url) if request else pic.url
                )
            else:
                rep["profile_picture"] = None
        except Exception:
            rep["profile_picture"] = None

        # Who brought them in (commissions), with names for the edit form.
        ref, ref_staff = instance.referred_by, instance.referred_by_staff
        rep["referred_by_info"] = (
            {"id": ref.pk, "name": ref.full_name, "code": ref.membership_number} if ref else None
        )
        rep["referred_by_staff_info"] = (
            {"id": ref_staff.pk, "name": ref_staff.full_name, "code": ref_staff.staff_id} if ref_staff else None
        )

        # Required details still missing — the Edit page lists them so staff
        # know what to fill in before the client can be activated.
        from members.services.required_fields import missing
        rep["missing_details"] = missing(instance)
        rep["access_channels"] = [
            {
                "channel":    ch.channel,
                "is_enabled": ch.is_enabled,
                "enabled_at":  ch.enabled_at.isoformat()  if ch.enabled_at  else None,
                "disabled_at": ch.disabled_at.isoformat() if ch.disabled_at else None,
            }
            for ch in instance.access_channels.all().order_by("channel")
        ]

        def _guarantor_document_url(guarantor, field_name):
            if not getattr(guarantor, field_name, None):
                return None
            path = reverse(
                "guarantor-document",
                kwargs={"guarantor_id": guarantor.id, "field_name": field_name},
            )
            return request.build_absolute_uri(path) if request else path

        rep["next_of_kin"] = [
            {
                "id":           n.id,
                "full_name":    n.full_name,
                "phone_number": n.phone_number,
                "alt_phone":    n.alt_phone,
                "relationship": n.relationship,
                "address":      n.address,
                "is_primary":   n.is_primary,
            }
            for n in instance.next_of_kin.all()
        ]

        rep["guarantors"] = [
            {
                "id":                    g.id,
                "full_name":             g.full_name,
                "phone_number":          g.phone_number,
                "relationship":          g.relationship,
                "id_number":             g.id_number,
                "address":               g.address,
                "is_primary":            g.is_primary,
                "id_document_url":        _guarantor_document_url(g, "id_document"),
                "secondary_document_url": _guarantor_document_url(g, "secondary_document"),
                "other_document_url":     _guarantor_document_url(g, "other_document"),
            }
            for g in instance.guarantors.all()
        ]

        return rep