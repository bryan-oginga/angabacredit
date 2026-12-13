import logging
from asgiref.sync import async_to_sync
from channels.layers import get_channel_layer
from django.utils import timezone

logger = logging.getLogger(__name__)


def push_notification(event_type, user_id, title, message,
                      data=None, priority="normal", schema_name=None):
    """
    Save an InAppNotification to DB and push it via WebSocket.

    For tenant events, schema_name is read from the current DB connection
    (already set by middleware) so you usually don't need to pass it.

    Args:
        event_type  : InAppNotification.EventType value e.g. "loan_applied"
        user_id     : int — recipient user id in current schema
        title       : notification title shown in the bell
        message     : short notification body
        data        : dict — deep-link payload e.g. {"loan_id": 42}
        priority    : "low" | "normal" | "high"
        schema_name : override schema (needed when called from Celery tasks)
    """
    from django.db import connection

    # Resolve schema — use current connection unless overridden
    schema = schema_name or connection.schema_name

    # 1️⃣ Save to DB so the notification inbox works even if WS is disconnected
    notification = _save_notification(
        event_type = event_type,
        user_id    = user_id,
        title      = title,
        message    = message,
        data       = data,
        priority   = priority,
        schema     = schema,
    )

    if notification is None:
        return  # save failed, already logged

    # 2️⃣ Push to WebSocket channel group
    _push_to_channel(notification, schema)

    # 3️⃣ Push to the user's phone (FCM/APNs via Expo) for the mobile app —
    # best-effort, see expo_push_service's docstring for why it never raises.
    if user_id is not None:
        from notifications.services.expo_push_service import send_expo_push
        send_expo_push(user_id=user_id, title=title, message=message, data=data, priority=priority)


def notify_tenant(schema_name, event_type, title, message,
                  user_id=None, data=None, priority="normal"):
    """
    Broadcast a notification to an entire tenant's staff group.
    Use this when you don't have a specific user_id
    (e.g. new loan application — notify all admins).

    If user_id is provided, also saves a personal InAppNotification.
    """
    channel_layer = get_channel_layer()
    payload = {
        "type":       "notification_message",  # maps to consumer method
        "event_type": event_type,
        "title":      title,
        "message":    message,
        "data":       data or {},
        "created_at": timezone.now().isoformat(),
    }

    # Broadcast group — all connected staff in this tenant
    broadcast_group = f"notifications_{schema_name}"
    try:
        async_to_sync(channel_layer.group_send)(broadcast_group, payload)
        logger.info(f"[WS] Broadcast to {broadcast_group} → {event_type}")
    except Exception as e:
        logger.error(f"[WS] Broadcast failed for {broadcast_group}: {e}")

    # Also save personal notification if user_id given
    if user_id:
        push_notification(
            event_type  = event_type,
            user_id     = user_id,
            title       = title,
            message     = message,
            data        = data,
            priority    = priority,
            schema_name = schema_name,
        )


def notify_admin(event_type, title, message, data=None):
    """
    Push a notification to the super admin WebSocket group.
    Called from public schema context — e.g. new tenant provisioned.
    """
    channel_layer = get_channel_layer()
    payload = {
        "type":       "notification_message",
        "event_type": event_type,
        "title":      title,
        "message":    message,
        "data":       data or {},
        "created_at": timezone.now().isoformat(),
    }
    try:
        async_to_sync(channel_layer.group_send)("admin_notifications", payload)
        logger.info(f"[WS] Admin notification sent → {event_type}")
    except Exception as e:
        logger.error(f"[WS] Admin notification failed: {e}")


# ── Private helpers ───────────────────────────────────────────────────────────

def _save_notification(event_type, user_id, title, message,
                       data, priority, schema):
    """Save InAppNotification in the correct schema."""
    from django.db import connection
    from notifications.models.in_app import InAppNotification
    from django_tenants.utils import get_public_schema_name

    try:
        # Switch schema if needed (e.g. called from Celery)
        if connection.schema_name != schema:
            if schema == get_public_schema_name():
                connection.set_schema_to_public()
            else:
                from clients.models.client import Client
                tenant = Client.objects.get(schema_name=schema)
                connection.set_tenant(tenant)

        return InAppNotification.objects.create(
            event_type = event_type,
            user_id    = user_id,
            title      = title,
            message    = message,
            data       = data or {},
            priority   = priority,
        )
    except Exception as e:
        logger.error(f"[InApp] Failed to save notification: {e}")
        return None


def _push_to_channel(notification, schema):
    """Send saved notification to the user's personal WebSocket group."""
    channel_layer = get_channel_layer()
    personal_group = f"notifications_{schema}_{notification.user_id}"
    payload = {
        "type":       "notification_message",
        "id":         notification.id,
        "event_type": notification.event_type,
        "priority":   notification.priority,
        "title":      notification.title,
        "message":    notification.message,
        "data":       notification.data or {},
        "created_at": notification.created_at.isoformat(),
    }
    try:
        async_to_sync(channel_layer.group_send)(personal_group, payload)
        logger.info(f"[WS] Pushed to {personal_group} → {notification.event_type}")
    except Exception as e:
        logger.error(f"[WS] Push failed for {personal_group}: {e}")