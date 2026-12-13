import secrets
import logging
from datetime import timedelta

from django.utils import timezone
from django.core.cache import cache
from django.db import connections
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.permissions import AllowAny
from rest_framework import status

from clients.models import Client

logger = logging.getLogger(__name__)

SET_PASSWORD_TOKEN_TTL = 3600       # 1 hour
PROVISIONING_EXPIRY_BUFFER = timedelta(minutes=30)  # extends token after first click


class VerifyEmailView(APIView):
    """
    GET /api/v1/onboarding/verify-email/?token=<token>

    Four-phase flow:
      Phase 1 (first click, email_verified=False):
        - Confirm the token is valid + not expired
        - Mark email_verified=True and extend expiry by 30 min
        - Trigger create_client_schema (provisioning starts HERE, not at signup)
        - Return 202 {"status": "provisioning"}  — token NOT cleared
      Phase 2 (subsequent polls, provisioning still running):
        - Token still in DB, email_verified=True, status != ACTIVE
        - Return 202 {"status": "provisioning"}
      Phase 3 (provisioning complete: status=ACTIVE, schema exists):
        - Issue setup_token → cache
        - Clear email_verification_token (only here, never earlier)
        - Set is_active=True
        - Return 200 with setup_token
      Already-used (token cleared = phase 3 already completed):
        - Return 200 {"already_verified": True} so frontend shows "please log in"
    """

    permission_classes = [AllowAny]
    throttle_scope = "verify_email"

    def get(self, request):
        token = request.query_params.get("token", "").strip()
        if not token:
            return Response(
                {"error": "Verification token is required."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        # ── Find client by token ──────────────────────────────────────
        try:
            client = Client.objects.get(email_verification_token=token)
        except Client.DoesNotExist:
            # Token cleared = phase 3 already ran successfully.
            # Give a friendly response instead of "invalid link".
            return Response(
                {
                    "message": "Your email was already verified and your workspace is active. Please log in.",
                    "already_verified": True,
                },
                status=status.HTTP_200_OK,
            )

        # ── Token expiry ──────────────────────────────────────────────
        if (
            client.email_verification_expires_at
            and timezone.now() > client.email_verification_expires_at
        ):
            return Response(
                {
                    "error": "This verification link has expired. Please sign up again or contact support.",
                    "expired": True,
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        # ── Hard failure ──────────────────────────────────────────────
        if client.status == Client.Status.ERROR:
            logger.error(
                "[Verify] Client %s has ERROR status — provisioning failed",
                client.account_number,
            )
            return Response(
                {
                    "error": (
                        "Your workspace could not be set up automatically. "
                        "Please contact support and quote your email address."
                    ),
                    "code": "provisioning_failed",
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        # ── Phase 1: first click — email not yet confirmed ────────────
        if not client.email_verified:
            client.email_verified = True
            # Extend expiry so provisioning has headroom (original 24 h
            # was set at signup; provisioning may take up to a few minutes).
            client.email_verification_expires_at = timezone.now() + PROVISIONING_EXPIRY_BUFFER
            client.save(update_fields=["email_verified", "email_verification_expires_at"])

            from onboarding.tasks.create_client_schema import create_client_schema
            create_client_schema.delay(client.id)

            logger.info(
                "[Verify] Email confirmed for %s — provisioning task queued",
                client.account_number,
            )
            return Response(
                {"status": "provisioning", "retry_after": 5},
                status=status.HTTP_202_ACCEPTED,
            )

        # ── Phase 2: email confirmed, provisioning still running ──────
        if client.status != Client.Status.ACTIVE:
            logger.debug(
                "[Verify] Provisioning in progress for %s (status=%s)",
                client.account_number, client.status,
            )
            return Response(
                {"status": "provisioning", "retry_after": 5},
                status=status.HTTP_202_ACCEPTED,
            )

        # ── Phase 2b: status=ACTIVE but schema not in Postgres yet ───
        # (shouldn't happen in normal operation, guards against task bugs)
        with connections["default"].cursor() as cursor:
            cursor.execute(
                "SELECT 1 FROM information_schema.schemata WHERE schema_name = %s",
                [client.schema_name],
            )
            schema_exists = cursor.fetchone() is not None

        if not schema_exists:
            logger.error(
                "[Verify] Schema '%s' missing despite ACTIVE status for %s — waiting",
                client.schema_name, client.account_number,
            )
            return Response(
                {"status": "provisioning", "retry_after": 5},
                status=status.HTTP_202_ACCEPTED,
            )

        # ── Phase 3: provisioning complete — finalise account ─────────
        # Issue the setup_token BEFORE clearing the verification token so
        # a concurrent duplicate request can't produce "invalid link".
        setup_token = secrets.token_urlsafe(32)
        cache.set(
            f"setup_token:{setup_token}",
            {"client_id": client.id, "email": client.organization_email},
            timeout=SET_PASSWORD_TOKEN_TTL,
        )

        # Clear the verification token and activate the account atomically.
        client.is_active = True
        client.email_verification_token = None
        client.email_verification_expires_at = None
        client.save(update_fields=[
            "is_active",
            "email_verification_token",
            "email_verification_expires_at",
        ])

        logger.info(
            "[Verify] Workspace activated for %s (%s)",
            client.account_number, client.subdomain,
        )

        return Response(
            {
                "message": "Email verified. Please set your password to continue.",
                "setup_token": setup_token,
                "subdomain": client.subdomain,
                "org_name": client.organization_name,
            },
            status=status.HTTP_200_OK,
        )
