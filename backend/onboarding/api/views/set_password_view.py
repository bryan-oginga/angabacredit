from django.conf import settings
import logging
from django.core.cache import cache
from django_tenants.utils import schema_context
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.permissions import AllowAny
from rest_framework import status
from rest_framework_simplejwt.tokens import RefreshToken

from clients.models import Client
from accounts.models import GlobalUser

logger = logging.getLogger(__name__)

MIN_PASSWORD_LENGTH = 8


class SetPasswordView(APIView):
    """
    POST /api/v1/onboarding/set-password/

    Final step of self-serve signup. Validates the setup_token issued
    by the verify-email endpoint, sets the user's chosen password, and
    returns JWT access + refresh tokens so the frontend can log the
    user straight in.

    Body:
        setup_token       — short-lived token from verify-email response
        password          — new password
        password_confirm  — must match password
    """

    permission_classes = [AllowAny]
    throttle_scope = "set_password"

    def post(self, request):
        data = request.data

        setup_token = data.get("setup_token", "").strip()
        password = data.get("password", "")
        password_confirm = data.get("password_confirm", "")

        # ── Basic validation ──────────────────────────────────────────
        if not setup_token:
            return Response({"error": "setup_token is required."}, status=status.HTTP_400_BAD_REQUEST)

        if not password:
            return Response({"error": "Password is required."}, status=status.HTTP_400_BAD_REQUEST)

        if password != password_confirm:
            return Response({"error": "Passwords do not match."}, status=status.HTTP_400_BAD_REQUEST)

        if len(password) < MIN_PASSWORD_LENGTH:
            return Response(
                {"error": f"Password must be at least {MIN_PASSWORD_LENGTH} characters."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        # ── Validate setup_token from Redis ───────────────────────────
        cache_key = f"setup_token:{setup_token}"
        token_data = cache.get(cache_key)
        if not token_data:
            return Response(
                {"error": "This setup link has expired or is invalid. Please contact support."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        client_id = token_data["client_id"]
        email = token_data["email"]

        # ── Fetch client and GlobalUser ───────────────────────────────
        try:
            client = Client.objects.get(pk=client_id)
        except Client.DoesNotExist:
            return Response({"error": "Account not found."}, status=status.HTTP_404_NOT_FOUND)

        if not client.is_active:
            return Response(
                {"error": "Your workspace is not yet active. Please contact support."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        # Find the GlobalUser created during provisioning, scoped to this
        # tenant — the same email may independently exist in another tenant.
        user = GlobalUser.objects.filter(
            email__iexact=email, tenant_schema=client.schema_name
        ).first()
        if user is None:
            # Provisioning might still be running — signal it gracefully
            return Response(
                {
                    "error": "Your workspace is still being set up. Please try again in 30 seconds.",
                    "retry": True,
                },
                status=status.HTTP_202_ACCEPTED,
            )

        # ── Set the password ──────────────────────────────────────────
        user.set_password(password)
        user.save(update_fields=["password"])

        # Consume the token — can only set password once via this flow
        cache.delete(cache_key)

        # ── Issue JWT tokens ──────────────────────────────────────────
        refresh = RefreshToken.for_user(user)
        # Embed schema claim so TenantJWTAuthentication can validate it
        refresh["schema"] = client.schema_name

        dashboard_url = f"https://{client.subdomain}.{settings.BASE_DOMAIN}/dashboard"

        logger.info(
            f"[SetPassword] Password set for {email} — client={client.subdomain}"
        )

        return Response(
            {
                "message": "Password set successfully. Welcome to Lendpoint!",
                "access":        str(refresh.access_token),
                "refresh":       str(refresh),
                "subdomain":     client.subdomain,
                "dashboard_url": dashboard_url,
                "org_name":      client.organization_name,
            },
            status=status.HTTP_200_OK,
        )
