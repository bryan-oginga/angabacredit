from django.urls import re_path

from notifications.websocket import consumers
from notifications.websocket.provisioning_consumer import ClientProvisioningConsumer

websocket_urlpatterns = [
    # Tenant portal — creditsacco.lendpoint.africa/ws/notifications/
    re_path(r"^ws/notifications/$", consumers.TenantNotificationConsumer.as_asgi()),

    # Super admin — admin.lendpoint.africa/ws/admin/notifications/
    re_path(r"^ws/admin/notifications/$", consumers.AdminNotificationConsumer.as_asgi()),

    # Client provisioning progress (public schema, admin dashboard)
    # e.g. wss://admin.lendpoint.africa/ws/clients/42/provisioning/
    re_path(
        r"^ws/clients/(?P<client_id>\d+)/provisioning/$",
        ClientProvisioningConsumer.as_asgi(),
    ),
]