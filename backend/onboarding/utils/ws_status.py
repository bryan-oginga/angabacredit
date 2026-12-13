import logging
from channels.layers import get_channel_layer
from asgiref.sync import async_to_sync

logger = logging.getLogger("clients")


def push_status(client_id, status, message, error=None):
    """
    Push a provisioning status update to the frontend via Django Channels.
    Group name must match ClientProvisioningConsumer.group_name.
    Safe to call even when Channels / Redis is unavailable.

    Shared by create_client_schema and create_business_admin — kept in its
    own module so neither task file has to import the other just for this.
    """
    try:
        layer = get_channel_layer()
        async_to_sync(layer.group_send)(
            f"client_{client_id}_status",
            {
                "type":    "provisioning_status",
                "status":  status,
                "message": message,
                "error":   error,
            },
        )
        logger.debug(f"[WS] Pushed status '{status}' for client {client_id}")
    except Exception as exc:
        logger.warning(f"[WS] Could not push status for client {client_id}: {exc}")
