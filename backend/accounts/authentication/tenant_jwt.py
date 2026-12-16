from rest_framework_simplejwt.authentication import JWTAuthentication
from rest_framework.exceptions import AuthenticationFailed
from django.core.exceptions import ObjectDoesNotExist
from django.db import connection


class TenantJWTAuthentication(JWTAuthentication):

    def authenticate(self, request):
        result = super().authenticate(request)

        if result is None:
            return None

        user, validated_token = result

        current_schema = connection.schema_name
        token_schema   = validated_token.get("schema")
        header_tenant  = request.headers.get("X-Tenant")

        # Public schema (super-admin / platform endpoints): only tokens issued
        # there. A tenant token carries its tenant's schema claim — without
        # this check, any tenant user (a member, from the mobile app) could
        # call platform endpoints by sending X-Tenant: public. Tokens with no
        # schema claim (minted directly in tests) are left to the views'
        # own permission classes.
        if current_schema == "public":
            if token_schema and token_schema != "public":
                raise AuthenticationFailed("Token tenant mismatch")
            return (user, validated_token)

        # ❌ No header
        if not header_tenant:
            raise AuthenticationFailed("X-Tenant header required")

        # ❌ Header doesn't match actual schema
        if header_tenant != current_schema:
            raise AuthenticationFailed("Tenant header mismatch")

        # ❌ Token doesn't match schema
        if token_schema != current_schema:
            raise AuthenticationFailed("Token tenant mismatch")

        # ❌ User not linked to tenant
        tenant_user = getattr(user, "tenant_profile", None)
        if not tenant_user:
            raise AuthenticationFailed("User not linked to tenant")

        # ❌ Staff sign-in switched off, or their working hours ended, after this
        # token was issued: out at once.
        blocked = tenant_user.sign_in_block_message()
        if blocked:
            raise AuthenticationFailed(blocked)

        # ❌ Institution switched off for the mobile app after this token was
        # issued (Client.mobile_app_enabled) — staff and clients alike.
        if validated_token.get("channel") == "MOBILE" and not getattr(connection.tenant, "mobile_app_enabled", True):
            raise AuthenticationFailed("Your institution doesn't use the mobile app.")

        # ❌ Member's channel disabled after the token was issued — revoke
        # access immediately rather than waiting for the token to expire
        # and the member to be blocked only on their next login.
        # Note: member_profile is a reverse OneToOneField accessor, which
        # raises DoesNotExist (not AttributeError) for staff/non-member
        # users, so getattr(..., None) alone would not catch it.
        try:
            member_profile = tenant_user.member_profile
        except ObjectDoesNotExist:
            member_profile = None

        if member_profile is not None:
            # The "channel" claim says which client issued the token (web
            # login vs the mobile app's IdentityLoginView). Without it a
            # mobile-only member would be blocked on every request by the
            # web check. Tokens from before the claim existed are WEB.
            channel = validated_token.get("channel", "WEB")
            channel_ok = (
                member_profile.can_use_mobile() if channel == "MOBILE"
                else member_profile.can_use_web()
            )
            if not channel_ok:
                raise AuthenticationFailed(
                    f"{channel.title()} access has been disabled for your account."
                )

        self._touch_client_activity(current_schema, user, tenant_user, validated_token)

        return (user, validated_token)

    def _touch_client_activity(self, schema_name, user, tenant_user, validated_token):
        """
        Note who used this tenant and how, for the admin portal's "Last
        seen" (clients.services.activity_tracker, throttled there).
        A suspended tenant still reaches login/settings/billing to see the
        paywall — those visits are flagged blocked rather than dropped.
        """
        from clients.services.activity_tracker import record_activity, actor_for_role, MOBILE, WEB

        tenant = connection.tenant
        blocked = (not getattr(tenant, "is_active", True)) or getattr(tenant, "status", "") == "suspended"
        record_activity(
            schema_name,
            actor=actor_for_role(tenant_user.role),
            channel=MOBILE if validated_token.get("channel") == "MOBILE" else WEB,
            user=user.email or tenant_user.phone_number or "",
            blocked=blocked,
        )
