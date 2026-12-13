from rest_framework.views import APIView
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework import status
from rest_framework.exceptions import PermissionDenied

from integrations.models.ussd_configs import USSDProviderConfig
from integrations.api.serializers.ussd_config_serializer import (
    USSDConfigSerializer,
    USSDConfigCreateSerializer,
    USSDConfigUpdateSerializer,
)
from lendpoint.common.permissions.base import requires_feature


def _authorize_business_admin(request):
    """
    Verifies request.user has an active business_admin TenantUser profile.
    Uses OneToOne reverse accessor — no filter needed.
    """
    try:
        tenant_user = request.user.tenant_profile
    except Exception:
        raise PermissionDenied("No tenant profile found.")

    if not tenant_user.is_active:
        raise PermissionDenied("Your account is inactive.")

    if tenant_user.role != "business_admin":
        raise PermissionDenied("Only business admins can access this resource.")

    return tenant_user


class USSDConfigView(APIView):
    permission_classes = [IsAuthenticated, requires_feature("ussd")]

    def get(self, request):
        _authorize_business_admin(request)
        tenant = request.tenant

        try:
            config = USSDProviderConfig.objects.get(tenant=tenant)
        except USSDProviderConfig.DoesNotExist:
            return Response(None, status=status.HTTP_200_OK)

        return Response(USSDConfigSerializer(config).data)

    def post(self, request):
        _authorize_business_admin(request)
        tenant = request.tenant

        if USSDProviderConfig.objects.filter(tenant=tenant).exists():
            return Response(
                {"detail": "USSD configuration already exists. Use PATCH to update."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        serializer = USSDConfigCreateSerializer(
            data=request.data,
            context={"tenant": tenant},
        )
        if serializer.is_valid():
            config = serializer.save()
            return Response(USSDConfigSerializer(config).data, status=status.HTTP_201_CREATED)

        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)


class USSDConfigDetailView(APIView):
    permission_classes = [IsAuthenticated, requires_feature("ussd")]

    def _get_config(self, request, pk):
        _authorize_business_admin(request)
        try:
            return USSDProviderConfig.objects.get(pk=pk, tenant=request.tenant)
        except USSDProviderConfig.DoesNotExist:
            return None

    def get(self, request, pk):
        config = self._get_config(request, pk)
        if not config:
            return Response({"detail": "Not found."}, status=status.HTTP_404_NOT_FOUND)
        return Response(USSDConfigSerializer(config).data)

    def patch(self, request, pk):
        config = self._get_config(request, pk)
        if not config:
            return Response({"detail": "Not found."}, status=status.HTTP_404_NOT_FOUND)

        serializer = USSDConfigUpdateSerializer(config, data=request.data, partial=True)
        if serializer.is_valid():
            updated = serializer.save()
            return Response(USSDConfigSerializer(updated).data)

        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

    def delete(self, request, pk):
        config = self._get_config(request, pk)
        if not config:
            return Response({"detail": "Not found."}, status=status.HTTP_404_NOT_FOUND)
        config.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)