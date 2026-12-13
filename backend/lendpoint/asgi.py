import os

# MUST be set before any Django / app imports so the app registry
# initialises with the correct settings module.
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "lendpoint.settings.prod")

from django.core.asgi import get_asgi_application

# Calling get_asgi_application() triggers django.setup() internally.
# All app-specific imports (routing, middleware, models) MUST come after
# this line — they require the app registry to be ready.
django_asgi_app = get_asgi_application()

from channels.routing import ProtocolTypeRouter, URLRouter
from notifications.websocket.routing import websocket_urlpatterns
from lendpoint.middleware.websocket_middleware import JWTTenantWebsocketMiddleware

application = ProtocolTypeRouter({
    "http": django_asgi_app,
    "websocket": JWTTenantWebsocketMiddleware(
        URLRouter(websocket_urlpatterns)
    ),
})
