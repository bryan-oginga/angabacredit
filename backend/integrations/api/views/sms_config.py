from django.conf import settings
from rest_framework.views import APIView
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework import status
from rest_framework.exceptions import PermissionDenied

from integrations.models.sms_configs import SMSConfig
from integrations.api.serializers.sms_config_serializer import (
    SMSConfigSerializer,
    SMSConfigCreateSerializer,
    SMSConfigUpdateSerializer,
)


def _authorize_business_admin(request):
    try:
        tenant_user = request.user.tenant_profile
    except Exception:
        raise PermissionDenied("No tenant profile found.")
    if not tenant_user.is_active:
        raise PermissionDenied("Your account is inactive.")
    if tenant_user.role != "business_admin":
        raise PermissionDenied("Only business admins can access this resource.")
    return tenant_user


class SMSConfigView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        _authorize_business_admin(request)
        try:
            config = SMSConfig.objects.get(tenant=request.tenant)
        except SMSConfig.DoesNotExist:
            return Response(None, status=status.HTTP_200_OK)
        return Response(SMSConfigSerializer(config).data)

    def post(self, request):
        _authorize_business_admin(request)
        if SMSConfig.objects.filter(tenant=request.tenant).exists():
            return Response(
                {"detail": "SMS configuration already exists. Use PATCH to update."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        serializer = SMSConfigCreateSerializer(
            data=request.data,
            context={"tenant": request.tenant},
        )
        if serializer.is_valid():
            config = serializer.save()
            return Response(SMSConfigSerializer(config).data, status=status.HTTP_201_CREATED)
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)


class SMSConfigTestView(APIView):
    """Send a one-off SMS through the tenant's configured provider, to verify it actually works."""

    permission_classes = [IsAuthenticated]

    def post(self, request):
        _authorize_business_admin(request)
        phone_number = request.data.get("phone_number")
        if not phone_number:
            return Response(
                {"detail": "phone_number is required."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        message = request.data.get("message") or f"This is a test SMS from {settings.PLATFORM_NAME} to confirm your SMS configuration is working."

        from notifications.services.sms_service import SMSService
        from integrations.exceptions import IntegrationNotConfigured

        try:
            SMSService().send_raw(phone_number=phone_number, message=message)
        except IntegrationNotConfigured:
            return Response(
                {"detail": "No SMS configuration found for this organisation."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        except ValueError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        except Exception as exc:
            return Response(
                {"detail": f"SMS provider request failed: {exc}"},
                status=status.HTTP_502_BAD_GATEWAY,
            )

        return Response({"detail": "Test SMS sent."}, status=status.HTTP_200_OK)


class SMSConfigDetailView(APIView):
    permission_classes = [IsAuthenticated]

    def _get_config(self, request, pk):
        _authorize_business_admin(request)
        try:
            return SMSConfig.objects.get(pk=pk, tenant=request.tenant)
        except SMSConfig.DoesNotExist:
            return None

    def get(self, request, pk):
        config = self._get_config(request, pk)
        if not config:
            return Response({"detail": "Not found."}, status=status.HTTP_404_NOT_FOUND)
        return Response(SMSConfigSerializer(config).data)

    def patch(self, request, pk):
        config = self._get_config(request, pk)
        if not config:
            return Response({"detail": "Not found."}, status=status.HTTP_404_NOT_FOUND)
        serializer = SMSConfigUpdateSerializer(config, data=request.data, partial=True)
        if serializer.is_valid():
            updated = serializer.save()
            return Response(SMSConfigSerializer(updated).data)
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

    def delete(self, request, pk):
        config = self._get_config(request, pk)
        if not config:
            return Response({"detail": "Not found."}, status=status.HTTP_404_NOT_FOUND)
        config.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)
