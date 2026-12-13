"""
notifications/services/expo_push_service.py

Sends real OS-level push notifications (FCM on Android, APNs on iOS) via
Expo's push API (https://exp.host/--/api/v2/push/send) — the standard
transport for an Expo-managed app, and the only one that needs no direct
Firebase/Apple credential wiring in this codebase (Expo's own service
handles that using the credentials configured at EAS build time).

Deliberately a separate module from push_service.py's DB write + WebSocket
push: a device losing its token, Expo's API being briefly down, or a
malformed payload must never break the loan or payment action that
triggered the notification in the first place — every call here is
best-effort and swallows its own errors.
"""

import logging

import requests

logger = logging.getLogger("notifications.expo_push")

EXPO_PUSH_URL = "https://exp.host/--/api/v2/push/send"
_MAX_TOKENS_PER_REQUEST = 100  # Expo's documented batch limit


def send_expo_push(user_id: int, title: str, message: str, data: dict | None = None, priority: str = "normal") -> None:
    """Look up this user's active device tokens and push to all of them.
    Never raises — a push failure is logged, not propagated, so it can
    never break the caller's actual business operation."""
    try:
        from notifications.models.device_token import DeviceToken

        tokens = list(
            DeviceToken.objects.filter(user_id=user_id, is_active=True).values_list("token", flat=True)
        )
        if not tokens:
            return

        expo_priority = "high" if priority == "high" else "default"
        messages = [
            {
                "to": token,
                "title": title,
                "body": message,
                "data": data or {},
                "priority": expo_priority,
                "sound": "default",
            }
            for token in tokens
        ]

        for i in range(0, len(messages), _MAX_TOKENS_PER_REQUEST):
            batch = messages[i:i + _MAX_TOKENS_PER_REQUEST]
            _send_batch(batch)

    except Exception as exc:
        logger.warning("[ExpoPush] Failed to send push to user=%s: %s", user_id, exc)


def _send_batch(messages: list[dict]) -> None:
    try:
        response = requests.post(
            EXPO_PUSH_URL,
            json=messages,
            headers={"Content-Type": "application/json", "Accept": "application/json"},
            timeout=10,
        )
        response.raise_for_status()
        result = response.json()
        _deactivate_invalid_tokens(messages, result.get("data", []))
    except Exception as exc:
        logger.warning("[ExpoPush] Batch send failed (%d messages): %s", len(messages), exc)


def _deactivate_invalid_tokens(messages: list[dict], receipts: list[dict]) -> None:
    """Expo reports DeviceNotRegistered for a token that's been uninstalled
    or reset — deactivate it so future sends stop wasting a call on it."""
    from notifications.models.device_token import DeviceToken

    for msg, receipt in zip(messages, receipts):
        if receipt.get("status") == "error" and receipt.get("details", {}).get("error") == "DeviceNotRegistered":
            DeviceToken.objects.filter(token=msg["to"]).update(is_active=False)
            logger.info("[ExpoPush] Deactivated stale token (DeviceNotRegistered)")
