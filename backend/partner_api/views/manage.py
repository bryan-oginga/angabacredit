"""
Admin screens for the partner API — /api/v1/partner/manage/. Staff JWT,
business admin only, and the tenant's plan must include "api_access".
"""
from django.conf import settings
import ipaddress

from django.db import connection
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import serializers, status
from rest_framework.response import Response

from partner_api.models import ApiKey, ApiRequestLog, WebhookDelivery, WebhookEndpoint
from partner_api.scopes import EVENT_KEYS, EVENTS, SCOPE_KEYS, SCOPES
from partner_api.views.base import ManageAPIView, PartnerPagination
from partner_api.webhooks import UnsafeWebhookUrl, check_webhook_url, forget_endpoints


# ── Serializers ───────────────────────────────────────────────────────────────

class ApiKeySerializer(serializers.ModelSerializer):
    status = serializers.CharField(read_only=True)
    created_by_name = serializers.SerializerMethodField()

    class Meta:
        model = ApiKey
        fields = [
            "id", "name", "prefix", "scopes", "allowed_ips", "rate_limit_per_minute", "status",
            "created_by_name", "created_at", "expires_at", "last_used_at", "last_used_ip", "revoked_at",
        ]
        read_only_fields = ["prefix", "created_at", "last_used_at", "last_used_ip", "revoked_at"]
        extra_kwargs = {
            "rate_limit_per_minute": {"min_value": 1, "max_value": 1000},
            "scopes": {"required": True},
        }

    def get_created_by_name(self, obj):
        user = obj.created_by
        return f"{user.first_name} {user.last_name}".strip() if user else None

    def validate_scopes(self, value):
        if not isinstance(value, list) or not value:
            raise serializers.ValidationError("Pick at least one scope.")
        unknown = sorted(set(value) - set(SCOPE_KEYS))
        if unknown:
            raise serializers.ValidationError(f"Unknown scope(s): {', '.join(unknown)}")
        return [s for s in SCOPE_KEYS if s in value]

    def validate_allowed_ips(self, value):
        if not isinstance(value, list):
            raise serializers.ValidationError("Must be a list of IP addresses.")
        cleaned = []
        for ip in value:
            try:
                cleaned.append(str(ipaddress.ip_address(str(ip).strip())))
            except ValueError:
                raise serializers.ValidationError(f"'{ip}' isn't a valid IP address.")
        return cleaned

    def validate_expires_at(self, value):
        if value and value <= timezone.now():
            raise serializers.ValidationError("Expiry must be in the future.")
        return value


class WebhookEndpointSerializer(serializers.ModelSerializer):
    class Meta:
        model = WebhookEndpoint
        fields = [
            "id", "url", "description", "events", "is_active", "consecutive_failures",
            "disabled_reason", "created_at", "updated_at",
        ]
        read_only_fields = ["consecutive_failures", "disabled_reason", "created_at", "updated_at"]

    def validate_url(self, value):
        try:
            check_webhook_url(value)
        except UnsafeWebhookUrl as exc:
            raise serializers.ValidationError(str(exc))
        return value

    def validate_events(self, value):
        if not isinstance(value, list) or not value:
            raise serializers.ValidationError("Pick at least one event.")
        unknown = sorted(set(value) - set(EVENT_KEYS))
        if unknown:
            raise serializers.ValidationError(f"Unknown event(s): {', '.join(unknown)}")
        return [e for e in EVENT_KEYS if e in value]


class ApiRequestLogSerializer(serializers.ModelSerializer):
    key_name = serializers.CharField(source="api_key.name", default=None, read_only=True)

    class Meta:
        model = ApiRequestLog
        fields = ["id", "key_name", "key_prefix", "method", "path", "status_code", "ip_address",
                  "duration_ms", "created_at"]


class WebhookDeliverySerializer(serializers.ModelSerializer):
    class Meta:
        model = WebhookDelivery
        fields = ["id", "event", "status", "attempts", "response_code", "response_body", "error",
                  "next_retry_at", "created_at", "delivered_at", "payload"]


def _page(request, view, qs, serializer_class):
    paginator = PartnerPagination()
    page = paginator.paginate_queryset(qs, request, view=view)
    return paginator.get_paginated_response(serializer_class(page, many=True).data)


# ── Views ─────────────────────────────────────────────────────────────────────

class CatalogView(ManageAPIView):
    """GET — the scopes and events the admin screen offers."""

    def get(self, request):
        return Response({
            "scopes": [{"key": k, "label": l} for k, l in SCOPES],
            "events": [{"key": k, "label": l} for k, l in EVENTS],
            "tenant": connection.schema_name,
        })


class ApiKeyListCreateView(ManageAPIView):

    def get(self, request):
        qs = ApiKey.objects.select_related("created_by").all()
        return Response(ApiKeySerializer(qs, many=True).data)

    def post(self, request):
        serializer = ApiKeySerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        key, raw_key = ApiKey.generate(created_by=request.tenant_user, **serializer.validated_data)
        data = ApiKeySerializer(key).data
        # The only time the full key is ever returned.
        data["key"] = raw_key
        return Response(data, status=status.HTTP_201_CREATED)


class ApiKeyDetailView(ManageAPIView):

    def patch(self, request, pk):
        key = get_object_or_404(ApiKey, pk=pk)
        serializer = ApiKeySerializer(key, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(ApiKeySerializer(key).data)


class ApiKeyRevokeView(ManageAPIView):

    def post(self, request, pk):
        key = get_object_or_404(ApiKey, pk=pk)
        if not key.revoked_at:
            key.revoked_at = timezone.now()
            key.revoked_by = request.tenant_user
            key.save(update_fields=["revoked_at", "revoked_by"])
        return Response(ApiKeySerializer(key).data)


class ApiRequestLogView(ManageAPIView):
    """GET ?key=<id>&status=<code>&errors=1"""

    def get(self, request):
        qs = ApiRequestLog.objects.select_related("api_key").all()
        params = request.query_params
        if params.get("key"):
            qs = qs.filter(api_key_id=params["key"])
        if params.get("status"):
            qs = qs.filter(status_code=params["status"])
        if params.get("errors") == "1":
            qs = qs.filter(status_code__gte=400)
        return _page(request, self, qs, ApiRequestLogSerializer)


class WebhookListCreateView(ManageAPIView):

    def get(self, request):
        return Response(WebhookEndpointSerializer(WebhookEndpoint.objects.all(), many=True).data)

    def post(self, request):
        serializer = WebhookEndpointSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        secret = WebhookEndpoint.new_secret()
        endpoint = serializer.save(created_by=request.tenant_user, secret=secret)
        forget_endpoints(connection.schema_name)
        data = WebhookEndpointSerializer(endpoint).data
        data["secret"] = secret  # shown once; rotate-secret issues a new one
        return Response(data, status=status.HTTP_201_CREATED)


class WebhookDetailView(ManageAPIView):

    def patch(self, request, pk):
        endpoint = get_object_or_404(WebhookEndpoint, pk=pk)
        serializer = WebhookEndpointSerializer(endpoint, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        extra = {}
        if serializer.validated_data.get("is_active"):
            extra = {"consecutive_failures": 0, "disabled_reason": ""}
        serializer.save(**extra)
        forget_endpoints(connection.schema_name)
        return Response(WebhookEndpointSerializer(endpoint).data)

    def delete(self, request, pk):
        get_object_or_404(WebhookEndpoint, pk=pk).delete()
        forget_endpoints(connection.schema_name)
        return Response(status=status.HTTP_204_NO_CONTENT)


class WebhookRotateSecretView(ManageAPIView):

    def post(self, request, pk):
        endpoint = get_object_or_404(WebhookEndpoint, pk=pk)
        endpoint.secret = WebhookEndpoint.new_secret()
        endpoint.save(update_fields=["secret", "updated_at"])
        return Response({"id": endpoint.id, "secret": endpoint.secret})


class WebhookTestView(ManageAPIView):
    """POST — send a `ping` event to this endpoint now."""

    def post(self, request, pk):
        from partner_api.tasks import deliver_webhook
        endpoint = get_object_or_404(WebhookEndpoint, pk=pk)
        delivery = WebhookDelivery(endpoint=endpoint, event="ping")
        delivery.payload = {
            "id": str(delivery.id),
            "event": "ping",
            "created_at": timezone.now().isoformat(),
            "tenant": connection.schema_name,
            "data": {"message": f"Test event from {settings.PLATFORM_NAME}."},
        }
        delivery.save()
        deliver_webhook.delay(connection.schema_name, str(delivery.id))
        return Response(WebhookDeliverySerializer(delivery).data, status=status.HTTP_202_ACCEPTED)


class WebhookDeliveryListView(ManageAPIView):

    def get(self, request, pk):
        endpoint = get_object_or_404(WebhookEndpoint, pk=pk)
        qs = endpoint.deliveries.all()
        if request.query_params.get("status"):
            qs = qs.filter(status=request.query_params["status"])
        return _page(request, self, qs, WebhookDeliverySerializer)


class WebhookRedeliverView(ManageAPIView):
    """POST — send a failed delivery again (same payload, fresh attempts)."""

    def post(self, request, pk, delivery_id):
        from partner_api.tasks import deliver_webhook
        delivery = get_object_or_404(WebhookDelivery, pk=delivery_id, endpoint_id=pk)
        delivery.status = WebhookDelivery.Status.PENDING
        delivery.attempts = 0
        delivery.next_retry_at = None
        delivery.save(update_fields=["status", "attempts", "next_retry_at"])
        deliver_webhook.delay(connection.schema_name, str(delivery.id))
        return Response(WebhookDeliverySerializer(delivery).data, status=status.HTTP_202_ACCEPTED)
