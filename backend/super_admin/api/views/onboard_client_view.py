import logging
from datetime import timedelta

from django.utils import timezone
from django.db import transaction
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.permissions import IsAdminUser
from rest_framework import status

from clients.models import Client
from subscriptions.models.subscription_plans import SubscriptionPlan

logger = logging.getLogger(__name__)


class AdminOnboardClientView(APIView):
    """
    POST /api/v1/super-admin/onboard-client/

    Manual tenant creation by a superadmin after a call or meeting.
    Skips email verification — admin has already confirmed the client.
    The client receives a generated password by email (existing welcome flow).

    Body:
        org_name      — organization name (required)
        first_name    — owner first name (required)
        last_name     — owner last name (required)
        email         — owner email (required)
        phone         — phone number (required)
        plan_slug     — "microfinance" | "professional" | "enterprise" (required)
        is_trial      — boolean, default true
                        false = paid plan, sets grace_period_ends_at
        address       — billing address (optional)
        subdomain     — preferred subdomain (optional — auto-generated if omitted)
        trial_days    — override trial length, default 7 (only when is_trial=true)
    """

    permission_classes = [IsAdminUser]

    def post(self, request):
        data = request.data

        # ── Required fields ───────────────────────────────────────────
        required = ["org_name", "first_name", "last_name", "email", "phone", "plan_slug"]
        missing = [f for f in required if not str(data.get(f, "")).strip()]
        if missing:
            return Response(
                {"error": f"Missing required fields: {', '.join(missing)}"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        email      = data["email"].strip().lower()
        phone      = data["phone"].strip()
        org_name   = data["org_name"].strip()
        first_name = data["first_name"].strip()
        last_name  = data["last_name"].strip()
        address    = data.get("address", "").strip()
        plan_slug  = data["plan_slug"].strip().lower()
        is_trial   = bool(data.get("is_trial", True))
        trial_days = int(data.get("trial_days", 7))

        # ── Validate plan slug ────────────────────────────────────────
        valid_slugs = ("microfinance", "professional", "enterprise")
        if plan_slug not in valid_slugs:
            return Response(
                {"error": f"Invalid plan_slug. Must be one of: {', '.join(valid_slugs)}"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        # ── Uniqueness checks ─────────────────────────────────────────
        if Client.objects.filter(organization_email__iexact=email).exists():
            return Response(
                {"error": "A client with this email already exists."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if Client.objects.filter(phone_number=phone).exists():
            return Response(
                {"error": "A client with this phone number already exists."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        # ── Resolve subdomain ─────────────────────────────────────────
        subdomain = data.get("subdomain", "").strip().lower()
        if not subdomain:
            subdomain = self._generate_subdomain(org_name)

        if Client.objects.filter(subdomain=subdomain).exists():
            return Response(
                {"error": f"Subdomain '{subdomain}' is already taken."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        # ── Compute lifecycle dates ───────────────────────────────────
        now = timezone.now()
        trial_ends_at = now + timedelta(days=trial_days) if is_trial else None
        # For paid plans: give a 7-day grace period from today
        grace_period_ends_at = now + timedelta(days=7) if not is_trial else None

        # ── Create the Client ─────────────────────────────────────────
        try:
            with transaction.atomic():
                client = Client.objects.create(
                    subdomain=subdomain,
                    organization_name=org_name,
                    organization_email=email,
                    first_name=first_name,
                    last_name=last_name,
                    phone_number=phone,
                    billing_address=address,
                    plan_slug=plan_slug,
                    # Admin path: skip email verification
                    status=Client.Status.PENDING,
                    is_active=True,
                    email_verified=True,
                    trial_ends_at=trial_ends_at,
                    grace_period_ends_at=grace_period_ends_at,
                )
        except Exception as exc:
            logger.error(f"[AdminOnboard] Failed to create client {email}: {exc}", exc_info=True)
            return Response(
                {"error": "Could not create client. Please try again."},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )

        logger.info(
            f"[AdminOnboard] Created by {request.user.email}: "
            f"{org_name} ({subdomain}) plan={plan_slug} trial={is_trial}"
        )

        return Response(
            {
                "message": f"Client '{org_name}' is being provisioned. They will receive a welcome email with login credentials.",
                "client_id":  client.id,
                "subdomain":  client.subdomain,
                "plan_slug":  plan_slug,
                "is_trial":   is_trial,
                "trial_ends_at": trial_ends_at.isoformat() if trial_ends_at else None,
            },
            status=status.HTTP_201_CREATED,
        )

    def _generate_subdomain(self, org_name: str) -> str:
        from clients.utils import make_unique_subdomain
        return make_unique_subdomain(
            org_name, lambda s: Client.objects.filter(subdomain=s).exists()
        )
