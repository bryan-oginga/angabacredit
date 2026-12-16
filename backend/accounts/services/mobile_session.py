"""
The mobile app's sign-in rules and token issuing, shared by the password
login (accounts.api.views.identity_login) and the PIN login
(accounts.services.pin_login_service), so both apply exactly the same checks.

Both run with the connection already on the client's tenant (connection.set_tenant).
"""
from django.contrib.auth.models import update_last_login

from accounts.api.serializers.login import TenantTokenObtainPairSerializer

# The institution hasn't been switched on for the app (Client.mobile_app_enabled).
MOBILE_APP_DISABLED = ("Your institution doesn't use the mobile app. "
                       "Please use its web portal or contact your institution.")
PENDING_APPROVAL = ("Your registration is waiting for approval by your institution. "
                    "Your login details will arrive by SMS once it's approved.")
CHANNEL_DISABLED = "App access hasn't been enabled for your account. Contact your institution."


def login_serializer(request):
    return TenantTokenObtainPairSerializer(context={"request": request})


def access_error(serializer, user, tenant, channel="MOBILE"):
    """Why this account may not sign in on `channel` right now, or None."""
    if channel == "MOBILE" and not tenant.mobile_app_enabled:
        serializer._log_attempt("login", success=False, user=user, metadata={"reason": "mobile_app_disabled"})
        return MOBILE_APP_DISABLED

    tenant_user = getattr(user, "tenant_profile", None)
    blocked = tenant_user.sign_in_block_message() if tenant_user is not None else None
    if blocked:
        reason = "login_disabled" if tenant_user.login_blocked else "outside_working_hours"
        serializer._log_attempt("login", success=False, user=user, metadata={"reason": reason})
        return blocked

    member_profile = serializer._get_member_profile(user)
    if member_profile is not None:
        channel_ok = member_profile.can_use_mobile() if channel == "MOBILE" else member_profile.can_use_web()
        if not channel_ok and not member_profile.is_activated and not member_profile.deactivated_at:
            # Signed up in the app (or on the web) and not approved yet.
            return PENDING_APPROVAL
        if not channel_ok:
            serializer._log_attempt("login", success=False, user=user,
                                    metadata={"reason": f"{channel.lower()}_channel_disabled"})
            return CHANNEL_DISABLED
    return None


def issue_session(serializer, user, channel="MOBILE", method="password"):
    """The JWT pair + user payload the app stores, same shape as the web login."""
    token = TenantTokenObtainPairSerializer.get_token(user)
    token["channel"] = channel
    update_last_login(None, user)
    serializer._log_attempt("login", success=True, user=user, metadata={"channel": channel, "method": method})
    return {
        "refresh": str(token),
        "access": str(token.access_token),
        "schema": user.tenant_schema,
        "user": serializer._build_user_payload(user),
    }
