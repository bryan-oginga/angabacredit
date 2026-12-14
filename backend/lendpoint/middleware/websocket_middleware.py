import logging
from urllib.parse import parse_qs
from channels.db import database_sync_to_async
from django.contrib.auth.models import AnonymousUser
from django.db import connection

logger = logging.getLogger(__name__)


@database_sync_to_async
def get_user_and_tenant(token_key, schema_name):
    """
    Validates JWT token and returns (user, tenant).
    Sets the correct schema before querying.
    """
    from rest_framework_simplejwt.tokens import AccessToken
    from rest_framework_simplejwt.exceptions import InvalidToken, TokenError
    from clients.models.client import Client

    try:
        # Resolve tenant from schema_name
        tenant = Client.objects.get(schema_name=schema_name)
        connection.set_tenant(tenant)

        # Validate JWT
        token  = AccessToken(token_key)
        user_id = token["user_id"]

        # Import user model after schema is set
        from django.contrib.auth import get_user_model
        User = get_user_model()
        user = User.objects.get(id=user_id)
        return user, tenant

    except Exception as e:
        logger.warning(f"[WS Auth] Failed: {e}")
        return AnonymousUser(), None


@database_sync_to_async
def get_superuser(token_key):
    """Validate JWT for public schema (super admin)."""
    from rest_framework_simplejwt.tokens import AccessToken
    from django.contrib.auth import get_user_model
    from django_tenants.utils import get_public_schema_name

    try:
        connection.set_schema_to_public()
        token   = AccessToken(token_key)
        user_id = token["user_id"]
        User    = get_user_model()
        user    = User.objects.get(id=user_id, is_superuser=True)
        return user
    except Exception as e:
        logger.warning(f"[WS Admin Auth] Failed: {e}")
        return AnonymousUser()


class JWTTenantWebsocketMiddleware:
    """
    Authenticates WebSocket connections using JWT query param.
    Sets scope["user"] and scope["tenant"] before consumer runs.

    Usage:  ws://creditsacco.lendpoint.africa/ws/notifications/?token=eyJ...
    """

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "websocket":
            return await self.app(scope, receive, send)

        # Extract token from query string
        query_string = scope.get("query_string", b"").decode()
        params       = parse_qs(query_string)
        token_key    = params.get("token", [None])[0]

        if not token_key:
            scope["user"]   = AnonymousUser()
            scope["tenant"] = None
            return await self.app(scope, receive, send)

        # Determine if this is admin or tenant WS from the path
        path = scope.get("path", "")

        if path.startswith("/ws/admin/"):
            user          = await get_superuser(token_key)
            scope["user"] = user
        else:
            # Extract schema_name from Host header
            headers     = dict(scope.get("headers", []))
            host        = headers.get(b"host", b"").decode().split(":")[0]
            schema_name = host.split(".")[0]  # creditsacco.lendpoint.africa → creditsacco
            # Single organisation: admin./clients.<domain> (and the API host)
            # serve the one workspace.
            if schema_name in ("admin", "clients", "shareholders", "api", "www") or "." not in host:
                from django.conf import settings as dj_settings
                schema_name = dj_settings.SINGLE_TENANT_SCHEMA

            user, tenant    = await get_user_and_tenant(token_key, schema_name)
            scope["user"]   = user
            scope["tenant"] = tenant

        return await self.app(scope, receive, send)