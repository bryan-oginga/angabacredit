import logging

from rest_framework.throttling import UserRateThrottle
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status

from rest_framework.permissions import IsAdminUser

from clients.api.serializers.onboard_client import OnboardClientSerializer
from clients.api.serializers.client_list import ClientListSerializer
from clients.api.serializers.client_detail import ClientDetailSerializer
from clients.models.client import Client

logger = logging.getLogger("clients")


class OnboardingRateThrottle(UserRateThrottle):
    """10 onboarding requests per hour per authenticated user."""
    scope = "onboarding"


class OnboardClientView(APIView):
    """
    POST /api/v1/clients/onboard/

    Creates Client + ClientProfile + ClientSubscription atomically.
    Schema provisioning is triggered automatically by the post_save signal
    on Client (handle_client_creation → create_client_schema.delay).
    This view does NOT queue the task — the signal owns that.
    """
    permission_classes = [IsAdminUser]
    throttle_classes = [OnboardingRateThrottle]

    def post(self, request):
        logger.info("=" * 60)
        logger.info("🏢 ONBOARD CLIENT REQUEST")
        logger.info("=" * 60)
        logger.info(f"User: {request.user.email}")

        # ── Parse multipart/form-data ─────────────────────────────────
        data = {}
        for key in request.data:
            values = request.data.getlist(key)
            data[key] = values[0] if len(values) == 1 else values
        for key in request.FILES:
            data[key] = request.FILES[key]

        serializer = OnboardClientSerializer(data=data, context={"request": request})

        if not serializer.is_valid():
            logger.error(f"❌ Validation failed: {serializer.errors}")
            return Response(
                {
                    "success": False,
                    "message": "Please fix the errors below and try again.",
                    "errors":  serializer.errors,
                    "readable": _flatten_errors(serializer.errors),
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            client = serializer.save()
            # NOTE: do NOT call _trigger_provisioning here.
            # The post_save signal on Client already queued the Celery task
            # via transaction.on_commit. Calling it here would run the task twice.
            logger.info(
                f"✅ Client onboarded: {client.account_number} — "
                f"{client.organization_name} ({client.subdomain})"
            )
            return Response(
                {
                    "success": True,
                    "message": (
                        f"{client.organization_name} onboarded successfully. "
                        "Schema provisioning has started."
                    ),
                    "data": serializer.to_representation(client),
                },
                status=status.HTTP_201_CREATED,
            )

        except Exception as exc:
            logger.exception("❌ Unexpected error onboarding client")
            return Response(
                {
                    "success": False,
                    "message": "Something went wrong on our end. Please try again.",
                    "detail":  str(exc),
                },
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )


class ClientListView(APIView):
    """
    GET /api/v1/clients/
    Returns paginated list of all clients with lightweight serializer.
    """
    permission_classes = [IsAdminUser]

    def get(self, request):
        qs = (
            Client.objects
            .select_related("profile", "subscription__plan")
            .order_by("-created_at")
        )

        q = request.query_params.get("q", "").strip()
        if q:
            from django.db.models import Q
            qs = qs.filter(
                Q(organization_name__icontains=q) |
                Q(subdomain__icontains=q)          |
                Q(organization_email__icontains=q) |
                Q(account_number__icontains=q)
            )

        status_filter = request.query_params.get("status", "").strip()
        if status_filter:
            qs = qs.filter(status=status_filter)

        activity_filter = request.query_params.get("activity", "").strip()
        if activity_filter:
            from django.utils import timezone
            now = timezone.now()
            week_ago = now - timezone.timedelta(days=7)
            month_ago = now - timezone.timedelta(days=30)
            if activity_filter == "active":
                qs = qs.filter(last_activity_at__gte=week_ago)
            elif activity_filter == "idle":
                qs = qs.filter(last_activity_at__lt=week_ago, last_activity_at__gte=month_ago)
            elif activity_filter == "dormant":
                from django.db.models import Q
                qs = qs.filter(Q(last_activity_at__lt=month_ago) | Q(last_activity_at__isnull=True))

        serializer = ClientListSerializer(qs, many=True, context={"request": request})
        return Response(
            {
                "success": True,
                "count":   qs.count(),
                "data":    serializer.data,
            }
        )


class ClientDetailView(APIView):
    """
    GET  /api/v1/clients/<int:id>/   — full tenant detail page data
    PATCH /api/v1/clients/<int:id>/  — inline field updates (trial_ends_at, grace_period_ends_at, billing_address, etc.)
    """
    permission_classes = [IsAdminUser]

    # mpesa_config / ussd_config / sms_config are TENANT-only tables —
    # prefetching them from the public schema raises ProgrammingError before
    # the serializer's schema guard can fire. Fetch only public-schema relations here;
    # the serializer skips integration queries when schema == public.
    _PREFETCH = [
        "domains",
        "onboarding_logs",
    ]

    def _get_client(self, id):
        try:
            return (
                Client.objects
                .select_related(
                    "profile",
                    "subscription__plan",
                    "suspended_by",
                )
                .prefetch_related(*self._PREFETCH)
                .get(pk=id)
            )
        except Client.DoesNotExist:
            return None

    def get(self, request, id):
        client = self._get_client(id)
        if client is None:
            return Response(
                {"success": False, "message": "Client not found."},
                status=status.HTTP_404_NOT_FOUND,
            )
        serializer = ClientDetailSerializer(client, context={"request": request})
        return Response({"success": True, "data": serializer.data})

    def patch(self, request, id):
        """
        Lightweight inline updates for the detail page:
        billing_address, organization_email, phone_number,
        trial_ends_at, grace_period_ends_at, mobile_app_enabled (switch the
        LendPoint mobile app on for this institution once its lending
        licence is checked).
        Use the dedicated lifecycle endpoints for suspend/archive/delete.
        """
        client = self._get_client(id)
        if client is None:
            return Response(
                {"success": False, "message": "Client not found."},
                status=status.HTTP_404_NOT_FOUND,
            )

        EDITABLE = {
            "billing_address", "organization_email", "phone_number",
            "trial_ends_at", "grace_period_ends_at", "mobile_app_enabled",
        }
        update_fields = []
        errors = {}

        for field in EDITABLE:
            if field not in request.data:
                continue
            value = request.data[field]

            if field in ("trial_ends_at", "grace_period_ends_at"):
                from django.utils.dateparse import parse_datetime
                parsed = parse_datetime(value) if value else None
                if value and not parsed:
                    errors[field] = "Invalid datetime format. Use ISO 8601."
                    continue
                setattr(client, field, parsed)
            elif field == "mobile_app_enabled":
                if not isinstance(value, bool):
                    errors[field] = "Must be true or false."
                    continue
                setattr(client, field, value)
            elif field == "phone_number" and value:
                from clients.utils import client_phone_variants, normalize_client_phone
                try:
                    value = normalize_client_phone(value)
                except ValueError as exc:
                    errors[field] = str(exc)
                    continue
                if Client.objects.filter(phone_number__in=client_phone_variants(value)).exclude(pk=client.pk).exists():
                    errors[field] = "Another client already uses this phone number."
                    continue
                setattr(client, field, value)
            else:
                setattr(client, field, value)
            update_fields.append(field)

        if errors:
            return Response({"success": False, "errors": errors}, status=status.HTTP_400_BAD_REQUEST)

        if update_fields:
            client.save(update_fields=update_fields)
            logger.info(
                f"[ClientDetail] Inline update on {client.account_number}: {update_fields} "
                f"by {request.user.email}"
            )

        serializer = ClientDetailSerializer(client, context={"request": request})
        return Response({"success": True, "data": serializer.data})


class ClientStatusView(APIView):
    """
    GET /api/v1/clients/<int:id>/status/
    REST fallback for when WebSocket is unavailable.
    Returns { success, id, status, error, completed_at }
    """
    permission_classes = [IsAdminUser]

    def get(self, request, id):
        try:
            client = Client.objects.only(
                "id", "status", "last_error_message",
                "provisioning_started_at", "onboarding_completed_at",
            ).get(pk=id)
        except Client.DoesNotExist:
            return Response(
                {"success": False, "message": "Client not found."},
                status=status.HTTP_404_NOT_FOUND,
            )

        return Response(
            {
                "success":     True,
                "id":          client.id,
                "status":      client.status,
                "error":       client.last_error_message or None,
                "completed_at": (
                    client.onboarding_completed_at.isoformat()
                    if client.onboarding_completed_at else None
                ),
            }
        )


# ─── Helpers ──────────────────────────────────────────────────────────────────

def _flatten_errors(errors, prefix=""):
    """Recursively flatten DRF error dicts into a readable string."""
    messages = []
    for field, error in errors.items():
        label = field.replace("_", " ").capitalize()
        full_label = f"{prefix}{label}" if prefix else label
        if isinstance(error, dict):
            messages.extend(_flatten_errors(error, prefix=f"{full_label} - "))
        elif isinstance(error, list):
            for i, item in enumerate(error):
                if isinstance(item, dict):
                    messages.extend(_flatten_errors(item, prefix=f"{full_label} #{i + 1} - "))
                else:
                    messages.append(f"{full_label}: {item}")
        else:
            messages.append(f"{full_label}: {error}")
    return " | ".join(messages)