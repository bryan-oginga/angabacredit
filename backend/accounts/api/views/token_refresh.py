from rest_framework.exceptions import AuthenticationFailed
from rest_framework.throttling import ScopedRateThrottle
from django.db import connection
from rest_framework_simplejwt.exceptions import InvalidToken
from rest_framework_simplejwt.serializers import TokenRefreshSerializer
from rest_framework_simplejwt.tokens import RefreshToken
from rest_framework_simplejwt.views import TokenRefreshView


class TenantTokenRefreshSerializer(TokenRefreshSerializer):
    """
    Refuse to refresh a token issued for another tenant. TenantJWTAuthentication
    would reject the resulting access token anyway; failing here keeps a stale
    token from another workspace from being rotated (and blacklisted) at all.
    """

    def validate(self, attrs):
        token_schema = RefreshToken(attrs["refresh"]).get("schema")
        if token_schema and token_schema != connection.schema_name:
            raise InvalidToken("Token tenant mismatch")
        data = super().validate(attrs)
        # Staff whose sign-in was switched off or whose working hours ended
        # don't get a new token: the app signs them out with this message.
        if connection.schema_name != "public":
            message = self._block_message(RefreshToken(data.get("refresh") or attrs["refresh"], verify=False))
            if message:
                raise AuthenticationFailed(message, code="sign_in_blocked")
        return data

    @staticmethod
    def _block_message(token):
        from django.contrib.auth import get_user_model
        from rest_framework_simplejwt.settings import api_settings
        user = get_user_model().objects.filter(
            **{api_settings.USER_ID_FIELD: token.get(api_settings.USER_ID_CLAIM)}).first()
        tenant_user = getattr(user, "tenant_profile", None) if user else None
        return tenant_user.sign_in_block_message() if tenant_user else None


class TenantTokenRefreshView(TokenRefreshView):
    """
    POST /api/v1/auth/token/refresh/ — {"refresh"} -> {"access", "refresh"}.
    Refresh tokens rotate (ROTATE_REFRESH_TOKENS) and the old one is blacklisted,
    so clients must store the returned refresh token.
    """

    serializer_class = TenantTokenRefreshSerializer
    # Its own per-IP budget, not the shared "anon" one (see base.py "token_refresh").
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "token_refresh"
