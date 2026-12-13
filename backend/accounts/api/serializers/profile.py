# accounts/api/serializers/profile.py
from rest_framework import serializers
from django.db import connection
from django.contrib.auth import get_user_model

User = get_user_model()

# System-wide fallback brand colors — used whenever a tenant has not
# configured (or cleared) their own branding in Organization Settings.
DEFAULT_BRAND_PRIMARY_COLOR = "#194335"
DEFAULT_BRAND_SECONDARY_COLOR = "#9AD147"
DEFAULT_BRAND_ACCENT_COLOR = "#042C22"


def _hexa_to_hex(color, default):
    """ColorField stores hexa (#RRGGBBAA); CSS vars want #RRGGBB."""
    if not color:
        return default
    return color[:7] if len(color) == 9 else color


class UserProfileSerializer(serializers.ModelSerializer):
    class Meta:
        model  = User
        fields = [
            "id", "email", "first_name", "last_name",
            "is_superuser", "is_staff", "date_joined", "last_login",
        ]

    def to_representation(self, instance):
        data   = super().to_representation(instance)
        schema = connection.schema_name

        if schema == "public":
            return data

        from tenant_accounts.models import TenantUser
        try:
            tenant_user = instance.tenant_profile
        except TenantUser.DoesNotExist:
            return data

        data.update({
            "staff_id":        tenant_user.staff_id,
            "role":            tenant_user.role,
            "role_display":    tenant_user.get_role_display(),
            "allowed_apps":    tenant_user.allowed_apps,
            "allowed_actions": tenant_user.allowed_actions,
            "permissions":     tenant_user.effective_permissions(),
            "admin_restrictions": list(tenant_user.admin_restrictions or []) if tenant_user.role == "business_admin" else [],
            "is_active":       tenant_user.is_active,
            "first_name":      tenant_user.first_name,
            "last_name":       tenant_user.last_name,
            "phone_number":    tenant_user.phone_number,
            "tenant_schema":   schema,
            "otp_login_enabled": tenant_user.otp_login_enabled,
        })

        # ── Org branding — every tenant-side session carries its own
        # brand colors + logo so the UI can theme itself on load.
        # Falls back to system defaults when the tenant hasn't configured
        # (or has cleared) their branding.
        from settings.models.organization_profile import OrganizationProfile
        org_profile = OrganizationProfile.objects.filter(pk=1).first()

        request = self.context.get("request")
        logo_url = None
        if org_profile and org_profile.logo:
            logo_url = (
                request.build_absolute_uri(org_profile.logo.url)
                if request else org_profile.logo.url
            )

        data.update({
            "organization_name": org_profile.organization_name if org_profile else None,
            # The institution's own contact details — the mobile app's
            # "Your institution" card (call / email buttons).
            "organization_phone": (org_profile.primary_phone or None) if org_profile else None,
            "organization_email": (org_profile.primary_email or None) if org_profile else None,
            # Where the app's "Contact support" goes: the institution's own
            # support desk (Settings → Organization), falling back to its main
            # contact. Not LendPoint's — clients' questions are for their
            # institution.
            "organization_support_email": (
                (org_profile.support_email or org_profile.primary_email or None) if org_profile else None
            ),
            "organization_support_phone": (
                (org_profile.support_phone or org_profile.primary_phone or None) if org_profile else None
            ),
            "brand_primary_color": _hexa_to_hex(
                org_profile.brand_primary_color if org_profile else None,
                DEFAULT_BRAND_PRIMARY_COLOR,
            ),
            "brand_secondary_color": _hexa_to_hex(
                org_profile.brand_secondary_color if org_profile else None,
                DEFAULT_BRAND_SECONDARY_COLOR,
            ),
            "brand_accent_color": _hexa_to_hex(
                org_profile.brand_accent_color if org_profile else None,
                DEFAULT_BRAND_ACCENT_COLOR,
            ),
            "logo_url": logo_url,
        })

        # profile_picture lives on TenantUser — applies to all roles
        try:
            request = self.context.get("request")
            if tenant_user.profile_picture:
                data["profile_picture"] = (
                    request.build_absolute_uri(tenant_user.profile_picture.url)
                    if request else tenant_user.profile_picture.url
                )
            else:
                data["profile_picture"] = None
        except Exception:
            data["profile_picture"] = None

        return data


class UserProfileUpdateSerializer(serializers.ModelSerializer):
    """
    Handles PUT/PATCH to auth/profile/
    - Writes first_name, last_name, email to GlobalUser
    - Writes first_name, last_name, phone_number, profile_picture to TenantUser
    """
    phone_number  = serializers.CharField(required=False, allow_blank=True)
    profile_picture = serializers.ImageField(required=False, allow_null=True)
    otp_login_enabled = serializers.BooleanField(required=False)

    class Meta:
        model  = User
        fields = ["first_name", "last_name", "email", "phone_number", "profile_picture", "otp_login_enabled"]

    def update(self, instance, validated_data):
        schema          = connection.schema_name
        phone_number    = validated_data.pop("phone_number", None)
        profile_picture = validated_data.pop("profile_picture", None)
        otp_login_enabled = validated_data.pop("otp_login_enabled", None)

        # Update GlobalUser fields
        for attr, value in validated_data.items():
            setattr(instance, attr, value)
        instance.save()

        # Update TenantUser fields
        if schema != "public":
            from tenant_accounts.models import TenantUser
            try:
                tenant_user = instance.tenant_profile
                if "first_name" in validated_data:
                    tenant_user.first_name = instance.first_name
                if "last_name" in validated_data:
                    tenant_user.last_name = instance.last_name
                if phone_number is not None:
                    tenant_user.phone_number = phone_number
                if profile_picture is not None:
                    tenant_user.profile_picture = profile_picture

                otp_changed = (
                    otp_login_enabled is not None
                    and otp_login_enabled != tenant_user.otp_login_enabled
                )
                if otp_changed:
                    tenant_user.otp_login_enabled = otp_login_enabled

                tenant_user.save()

                if otp_changed:
                    try:
                        from tenantaudit.utils import log_admin_action
                        log_admin_action(
                            user=instance, action="update", request=self.context.get("request"),
                            content_object=tenant_user,
                            metadata={"field": "otp_login_enabled", "value": otp_login_enabled},
                        )
                    except Exception:
                        pass
            except TenantUser.DoesNotExist:
                pass

        return instance