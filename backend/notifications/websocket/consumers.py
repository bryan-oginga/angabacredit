import json
import logging
from channels.generic.websocket import AsyncWebsocketConsumer
from channels.db import database_sync_to_async
from django.db import connection

logger = logging.getLogger(__name__)


class TenantNotificationConsumer(AsyncWebsocketConsumer):
    """
    Per-tenant WebSocket consumer.
    Connects authenticated users to their tenant's notification group.
    Group name: notifications_{schema_name}_{user_id}
    """

    async def connect(self):
        self.user      = self.scope.get("user")
        self.tenant    = self.scope.get("tenant")
        self.schema    = getattr(self.tenant, "schema_name", None)

        if not self.user or not self.schema:
            await self.close(code=4001)
            return

        # Personal group (user-specific)
        self.personal_group = f"notifications_{self.schema}_{self.user.id}"
        # Broadcast group (all staff in this tenant)
        self.broadcast_group = f"notifications_{self.schema}"

        await self.channel_layer.group_add(self.personal_group,  self.channel_name)
        await self.channel_layer.group_add(self.broadcast_group, self.channel_name)

        await self.accept()
        logger.info(f"[WS] Tenant user {self.user.id} connected → {self.schema}")

        # Send unread count on connect so the bell updates immediately
        unread = await self.get_unread_count()
        await self.send(text_data=json.dumps({
            "type":   "unread_count",
            "count":  unread,
        }))

    async def disconnect(self, close_code):
        if hasattr(self, "personal_group"):
            await self.channel_layer.group_discard(self.personal_group,  self.channel_name)
            await self.channel_layer.group_discard(self.broadcast_group, self.channel_name)

    async def receive(self, text_data):
        """Handle messages from the browser — e.g. mark_read."""
        try:
            data = json.loads(text_data)
        except json.JSONDecodeError:
            return

        action = data.get("action")

        if action == "mark_read":
            notification_id = data.get("id")
            if notification_id:
                await self.mark_notification_read(notification_id)
                unread = await self.get_unread_count()
                await self.send(text_data=json.dumps({
                    "type":  "unread_count",
                    "count": unread,
                }))

        elif action == "mark_all_read":
            await self.mark_all_read()
            await self.send(text_data=json.dumps({
                "type":  "unread_count",
                "count": 0,
            }))

    # ── Channel layer event handlers ──────────────────────────────────

    async def notification_message(self, event):
        """Push a notification to this WebSocket connection."""
        await self.send(text_data=json.dumps({
            "type":       "notification",
            "id":         event.get("id"),
            "event_type": event.get("event_type"),
            "priority":   event.get("priority"),
            "title":      event.get("title"),
            "message":    event.get("message"),
            "data":       event.get("data"),
            "created_at": event.get("created_at"),
        }))

    # ── DB helpers ────────────────────────────────────────────────────

    @database_sync_to_async
    def get_unread_count(self):
        from notifications.models.in_app import InAppNotification
        return InAppNotification.objects.filter(
            user_id=self.user.id,
            is_read=False
        ).count()

    @database_sync_to_async
    def mark_notification_read(self, notification_id):
        from notifications.models.in_app import InAppNotification
        try:
            n = InAppNotification.objects.get(id=notification_id, user_id=self.user.id)
            n.mark_read()
        except InAppNotification.DoesNotExist:
            pass

    @database_sync_to_async
    def mark_all_read(self):
        from notifications.models.in_app import InAppNotification
        from django.utils import timezone
        InAppNotification.objects.filter(
            user_id=self.user.id,
            is_read=False
        ).update(is_read=True, read_at=timezone.now())


class AdminNotificationConsumer(AsyncWebsocketConsumer):
    """
    Super admin WebSocket consumer — public schema.
    Only accessible to superusers at admin.lendpoint.africa
    """

    ADMIN_GROUP = "admin_notifications"

    async def connect(self):
        self.user = self.scope.get("user")

        if not self.user or not getattr(self.user, "is_superuser", False):
            await self.close(code=4001)
            return

        await self.channel_layer.group_add(self.ADMIN_GROUP, self.channel_name)
        await self.accept()
        logger.info(f"[WS] Super admin {self.user.id} connected")

    async def disconnect(self, close_code):
        await self.channel_layer.group_discard(self.ADMIN_GROUP, self.channel_name)

    async def notification_message(self, event):
        await self.send(text_data=json.dumps({
            "type":       "notification",
            "event_type": event.get("event_type"),
            "title":      event.get("title"),
            "message":    event.get("message"),
            "data":       event.get("data"),
            "created_at": event.get("created_at"),
        }))

