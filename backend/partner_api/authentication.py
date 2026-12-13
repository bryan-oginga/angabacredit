import logging

from django.db import connection
from django.utils import timezone
from rest_framework.authentication import BaseAuthentication, get_authorization_header
from rest_framework.exceptions import AuthenticationFailed

from partner_api.models import KEY_PREFIX, ApiKey

logger = logging.getLogger("partner_api")

KEYWORD = "Api-Key"


def client_ip(request):
    # nginx sets X-Real-IP to $remote_addr (overwriting anything the client sent).
    return request.META.get("HTTP_X_REAL_IP") or request.META.get("REMOTE_ADDR")


def presented_key(request):
    """The raw key from `Authorization: Api-Key <key>` or `X-Api-Key: <key>`, else None."""
    auth = get_authorization_header(request).decode("latin-1").split()
    if len(auth) == 2 and auth[0] == KEYWORD:
        return auth[1]
    return request.headers.get("X-Api-Key") or None


class ApiKeyAuthentication(BaseAuthentication):
    """
    Authenticates partner API calls. Only the partner views use this class,
    so an API key can never reach the staff or member endpoints, and a staff
    JWT can't reach the partner endpoints.

    request.user is the business admin who created the key (so existing
    serializers that read request.user/tenant_user keep working) and
    request.auth is the ApiKey, which carries the scopes.
    """

    def authenticate(self, request):
        raw_key = presented_key(request)
        if raw_key is None:
            return None

        if raw_key.startswith(KEY_PREFIX):
            request._partner_key_prefix = raw_key[len(KEY_PREFIX):].split("_", 1)[0][:16]

        if connection.schema_name == "public":
            raise AuthenticationFailed("Send your organisation's X-Tenant header with every call.")

        key = ApiKey.find(raw_key)
        if key is None:
            raise AuthenticationFailed("Invalid API key.")
        request._partner_api_key = key

        if key.status != "active":
            raise AuthenticationFailed(f"This API key has been {key.status}.")

        owner = key.created_by
        if owner is None or not owner.is_active or owner.role != "business_admin":
            raise AuthenticationFailed(
                "The admin who created this API key no longer has access. Create a new key."
            )

        ip = client_ip(request)
        if key.allowed_ips and ip not in key.allowed_ips:
            logger.warning("Partner API key %s used from unlisted IP %s", key.prefix, ip)
            raise AuthenticationFailed("This API key can't be used from this IP address.")

        self._touch(key, ip)
        request.tenant_user = owner
        return (owner.user, key)

    def authenticate_header(self, request):
        return KEYWORD

    @staticmethod
    def _touch(key, ip):
        """Record last use, at most once a minute per key."""
        now = timezone.now()
        if key.last_used_at and (now - key.last_used_at).total_seconds() < 60 and key.last_used_ip == ip:
            return
        ApiKey.objects.filter(pk=key.pk).update(last_used_at=now, last_used_ip=ip)
