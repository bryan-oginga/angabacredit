from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status

from lendpoint.common.permissions.base import IsAuthenticated, HasTenantProfile
from notifications.models.device_token import DeviceToken


class RegisterDeviceView(APIView):
    """
    POST /api/v1/notifications/devices/register/
    Body: {"token": "ExponentPushToken[...]", "platform": "ios"|"android"}

    Role-agnostic (staff or member) — same as the notification inbox
    itself. Upserts on token: a device reinstalling the app, or a
    different account signing in on the same phone, must end up with
    exactly one row per token, owned by whoever is signed in now, not two
    rows silently both receiving push.
    """

    permission_classes = [IsAuthenticated, HasTenantProfile]

    def post(self, request):
        token = (request.data.get("token") or "").strip()
        platform = (request.data.get("platform") or "").strip().lower()

        if not token:
            return Response({"error": "A device token is required."}, status=status.HTTP_400_BAD_REQUEST)
        if platform not in (DeviceToken.Platform.IOS, DeviceToken.Platform.ANDROID):
            return Response({"error": "platform must be 'ios' or 'android'."}, status=status.HTTP_400_BAD_REQUEST)

        DeviceToken.objects.update_or_create(
            token=token,
            defaults={"user_id": request.user.id, "platform": platform, "is_active": True},
        )
        return Response({"detail": "Device registered."}, status=status.HTTP_200_OK)


class UnregisterDeviceView(APIView):
    """
    POST /api/v1/notifications/devices/unregister/
    Body: {"token": "ExponentPushToken[...]"}

    Called on sign-out so a shared/reset device stops receiving push for
    an account that's no longer logged in on it. Deactivates rather than
    deletes — same soft-removal convention as InAppNotification.dismiss().
    """

    permission_classes = [IsAuthenticated, HasTenantProfile]

    def post(self, request):
        token = (request.data.get("token") or "").strip()
        if not token:
            return Response({"error": "A device token is required."}, status=status.HTTP_400_BAD_REQUEST)

        DeviceToken.objects.filter(token=token, user_id=request.user.id).update(is_active=False)
        return Response({"detail": "Device unregistered."}, status=status.HTTP_200_OK)
