import json
import logging

from channels.generic.websocket import AsyncWebsocketConsumer

logger = logging.getLogger(__name__)


class ClientProvisioningConsumer(AsyncWebsocketConsumer):
    """
    Public-schema WebSocket consumer.

    Frontend connects to:
        ws(s)://<host>/ws/clients/<client_id>/provisioning/

    The Celery task pushes status updates via channel_layer.group_send to
    the group  "client_{client_id}_status".  This consumer receives those
    events and forwards them to the connected browser.

    Authentication: any authenticated user may listen (superusers watch the
    admin dashboard; in the future you can restrict to the owning user or
    staff only by checking self.user.is_staff).
    """

    async def connect(self):
        self.user = self.scope.get("user")

        if not self.user or not getattr(self.user, "is_authenticated", False):
            await self.close(code=4001)
            return

        self.client_id = self.scope["url_route"]["kwargs"]["client_id"]
        self.group_name = f"client_{self.client_id}_status"

        await self.channel_layer.group_add(self.group_name, self.channel_name)
        await self.accept()
        logger.info(
            f"[WS] Provisioning socket opened — client_id={self.client_id} "
            f"user={self.user.id}"
        )

    async def disconnect(self, close_code):
        if hasattr(self, "group_name"):
            await self.channel_layer.group_discard(self.group_name, self.channel_name)
        logger.info(
            f"[WS] Provisioning socket closed — client_id={getattr(self, 'client_id', '?')} "
            f"code={close_code}"
        )

    # No receive() needed — this is a server-push-only channel.
    # The browser only listens; it never sends messages here.

    # ── Channel layer event handlers ──────────────────────────────────

    async def provisioning_status(self, event):
        """
        Receives messages sent by _push_status() in the Celery task.
        The 'type' key ("provisioning_status") maps to this method name
        (dots replaced by underscores by Channels).
        """
        await self.send(text_data=json.dumps({
            "type":    "provisioning_status",
            "status":  event.get("status"),
            "message": event.get("message", ""),
            "error":   event.get("error"),
        }))