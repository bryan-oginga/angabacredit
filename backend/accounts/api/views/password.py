from rest_framework.views import APIView
from rest_framework.permissions import IsAuthenticated, AllowAny
from rest_framework.response import Response
from django.contrib.auth import get_user_model
from django.contrib.auth.tokens import PasswordResetTokenGenerator
from django.template.loader import render_to_string
from django.utils.encoding import force_bytes
from django.utils.http import urlsafe_base64_decode, urlsafe_base64_encode
from django.db import connection
from django.conf import settings
import logging
from rest_framework import status
from rest_framework_simplejwt.tokens import RefreshToken
from accounts.api.serializers.password import PasswordChangeSerializer
from accounts.api.serializers.password import (

    PasswordChangeSerializer,
    PasswordResetRequestSerializer,
    PasswordResetConfirmSerializer,
)
from lendpoint.common.masking import mask_email

User = get_user_model()

logger = logging.getLogger('accounts')

# Any app on the platform (admin.lendpoint.africa, a tenant subdomain, the
# public site) can be the one requesting a reset — the link must send the
# user back to whichever app they were actually on, not a hardcoded one.
# Origin is browser-controlled for real requests (unspoofable client-side);
# still allowlisted against our own domain since a non-browser caller could
# set it to anything, and it ends up in an email we send on our behalf.
_RESET_LINK_ALLOWED_SUFFIX = f".{settings.BASE_DOMAIN}"
_RESET_LINK_FALLBACK_ORIGIN = f"https://clients.{settings.BASE_DOMAIN}"


def _safe_reset_origin(request) -> str:
    origin = request.META.get("HTTP_ORIGIN", "")
    if origin.startswith("https://") and origin.endswith(_RESET_LINK_ALLOWED_SUFFIX):
        return origin
    return _RESET_LINK_FALLBACK_ORIGIN



def build_reset_url(user, origin: str) -> str:
    """One-use reset link for user (valid PASSWORD_RESET_TIMEOUT, dies once the password changes)."""
    uid = urlsafe_base64_encode(force_bytes(user.pk))
    token = PasswordResetTokenGenerator().make_token(user)
    return f"{origin}/reset-password?uid={uid}&token={token}"


def send_reset_link_email(user, reset_url: str):
    """Email the reset link, branded for the current schema's lender. Raises on failure."""
    from notifications.services.email_service import EmailService
    from notifications.services.branding import tenant_brand
    from notifications.services.template_loader import platform_context
    brand = tenant_brand()  # a lender's staff/clients get the lender's branding
    body = render_to_string("shared/emails/password_reset_link.html", {
        **platform_context(),
        "name": getattr(user, "first_name", None) or "there",
        "reset_url": reset_url,
        "expires_minutes": settings.PASSWORD_RESET_TIMEOUT // 60,
        "brand": brand,
    })
    EmailService().send_raw(
        subject=f"Reset your {brand['name'] if brand else settings.PLATFORM_NAME} password",
        body=body,
        to_email=user.email,
    )


class PasswordChangeView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        serializer = PasswordChangeSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        old_password = serializer.validated_data["old_password"]
        new_password = serializer.validated_data["new_password"]

        if not request.user.check_password(old_password):
            return Response({"message": "Current password is incorrect"},status=status.HTTP_400_BAD_REQUEST)

        # Change password on GlobalUser (correct — this IS the auth model)
        request.user.set_password(new_password)
        request.user.save()

        # ✅ Issue fresh tokens — old ones are now invalid
        refresh = RefreshToken.for_user(request.user)
        
        # ✅ Add tenant profile claims to the new token (same as login serializer)
        from django.db import connection
        refresh["schema"] = connection.schema_name
        refresh["email"] = request.user.email

        return Response({
            "message": "Password changed successfully",
            "access": str(refresh.access_token),
            "refresh": str(refresh),
        }, status=status.HTTP_200_OK)


class PasswordResetRequestView(APIView):
    permission_classes = [AllowAny]
    throttle_scope = "password_reset_request"

    # Same wording regardless of outcome — never reveal whether an email
    # is registered on the platform.
    _GENERIC_RESPONSE = {"message": "If that email is registered, a password reset link has been sent."}

    def post(self, request):
        serializer = PasswordResetRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        email = serializer.validated_data["email"]

        # Scoped the same way login resolves an account (get_for_login),
        # not a bare email filter — the same email can legitimately belong
        # to more than one GlobalUser row (one per tenant_schema, see
        # GlobalUser docstring). An unscoped .filter().first() could reset
        # a *different* tenant's row than the one this request's schema
        # (the portal the user is actually on) will look up at login,
        # leaving the account they log into untouched — "invalid
        # credentials" on the exact password they just set.
        user = User.objects.get_for_login(email=email, schema_name=connection.schema_name)
        if user is None or not user.is_active:
            logger.info("[PasswordReset] Requested for unregistered/inactive email %s", mask_email(email))
            return Response(self._GENERIC_RESPONSE)

        reset_url = build_reset_url(user, _safe_reset_origin(request))
        try:
            send_reset_link_email(user, reset_url)
            logger.info("[PasswordReset] Reset email sent to %s", mask_email(email))
        except Exception:
            logger.exception("[PasswordReset] Failed to send reset email to %s", mask_email(email))

        return Response(self._GENERIC_RESPONSE)


class PasswordResetConfirmView(APIView):
    permission_classes = [AllowAny]
    throttle_scope = "password_reset_confirm"

    def post(self, request):
        serializer = PasswordResetConfirmSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        try:
            uid = urlsafe_base64_decode(serializer.validated_data["uid"]).decode()
            user = User.objects.get(pk=uid)
        except (ValueError, TypeError, OverflowError, User.DoesNotExist):
            return Response({"error": "Invalid or expired reset link."}, status=400)

        token = serializer.validated_data["token"]
        if not PasswordResetTokenGenerator().check_token(user, token):
            return Response({"error": "Invalid or expired reset link."}, status=400)

        user.set_password(serializer.validated_data["new_password"])
        user.save()
        # Proved they own the account — lift any "too many tries" pause now.
        from accounts.services.lockout import clear_login_lockouts
        from lendpoint.common.client_ip import get_client_ip
        clear_login_lockouts(user, ip=get_client_ip(request))
        return Response({"message": "Password reset successful"})
