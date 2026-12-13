from django.db import connection
from rest_framework.permissions import BasePermission
from rest_framework.throttling import SimpleRateThrottle

from partner_api.models import ApiKey


class HasScope(BasePermission):
    """Use scope() below. Read scope for safe methods, write scope otherwise."""
    read_scope = None
    write_scope = None

    def has_permission(self, request, view):
        key = request.auth
        if not isinstance(key, ApiKey):
            return False
        needed = self.read_scope if request.method in ("GET", "HEAD", "OPTIONS") else self.write_scope
        if needed is None:
            return False
        self.message = f"This API key doesn't have the '{needed}' scope."
        return key.has_scope(needed)


def scope(resource):
    """scope("members") → needs members:read for GET, members:write for POST/PATCH."""
    return type(f"Scope_{resource}", (HasScope,), {
        "read_scope": f"{resource}:read",
        "write_scope": f"{resource}:write",
    })


def require_scope(key):
    """require_scope("sms:send") → that one scope, whatever the method."""
    return type(f"Scope_{key.replace(':', '_')}", (HasScope,), {"read_scope": key, "write_scope": key})


class ApiKeyRateThrottle(SimpleRateThrottle):
    """Per-key limit, set on each key (ApiKey.rate_limit_per_minute)."""

    def __init__(self):
        # The rate comes from the key, so it isn't known until allow_request.
        pass

    def allow_request(self, request, view):
        key = request.auth
        if not isinstance(key, ApiKey):
            return True
        self.rate = f"{key.rate_limit_per_minute}/min"
        self.num_requests, self.duration = self.parse_rate(self.rate)
        return super().allow_request(request, view)

    def get_cache_key(self, request, view):
        return f"throttle_partner_api_{connection.schema_name}_{request.auth.pk}"
