"""
Payment providers a lender collects on (integrations.PaymentProvider):

    GET    /api/v1/integrations/payment-providers/catalogue/  — every provider, by country
    GET    /api/v1/integrations/payment-providers/            — this lender's
    POST   /api/v1/integrations/payment-providers/
    PATCH  /api/v1/integrations/payment-providers/<id>/
    DELETE /api/v1/integrations/payment-providers/<id>/
"""
from django.shortcuts import get_object_or_404
from rest_framework import serializers, status
from rest_framework.response import Response
from rest_framework.views import APIView

from integrations.models.payment_provider import PaymentProvider
from integrations.payment_providers import CUSTOM_NAME_PROVIDERS, providers_payload
from lendpoint.common.permissions.base import HasTenantProfile, IsAuthenticated
from tenant_accounts.permissions.staff import IsBusinessAdmin

ADMIN = [IsAuthenticated, HasTenantProfile, IsBusinessAdmin]


class PaymentProviderSerializer(serializers.ModelSerializer):
    name = serializers.CharField(read_only=True)
    instructions = serializers.CharField(read_only=True)

    class Meta:
        model = PaymentProvider
        fields = ["id", "provider", "display_name", "name", "account_type", "account_number", "account_name",
                  "is_primary", "is_active", "instructions", "created_at"]
        read_only_fields = ["id", "name", "instructions", "created_at"]

    def validate_account_number(self, value):
        value = (value or "").strip()
        if not value:
            raise serializers.ValidationError("Enter the number clients pay to.")
        return value

    def validate(self, attrs):
        provider = attrs.get("provider", getattr(self.instance, "provider", None))
        name = attrs.get("display_name", getattr(self.instance, "display_name", ""))
        if provider in CUSTOM_NAME_PROVIDERS and not (name or "").strip():
            raise serializers.ValidationError({"display_name": "Enter the name clients know it by."})
        return attrs


class CatalogueView(APIView):
    permission_classes = ADMIN

    def get(self, request):
        return Response({"providers": providers_payload()})


class ListView(APIView):
    permission_classes = ADMIN

    def get(self, request):
        return Response(PaymentProviderSerializer(PaymentProvider.objects.all(), many=True).data)

    def post(self, request):
        ser = PaymentProviderSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        ser.save()
        return Response(ser.data, status=status.HTTP_201_CREATED)


class DetailView(APIView):
    permission_classes = ADMIN

    def patch(self, request, pk):
        obj = get_object_or_404(PaymentProvider, pk=pk)
        ser = PaymentProviderSerializer(obj, data=request.data, partial=True)
        ser.is_valid(raise_exception=True)
        ser.save()
        return Response(ser.data)

    def delete(self, request, pk):
        obj = get_object_or_404(PaymentProvider, pk=pk)
        was_primary = obj.is_primary
        obj.delete()
        if was_primary:
            nxt = PaymentProvider.objects.filter(is_active=True).first()
            if nxt:
                nxt.is_primary = True
                nxt.save()
        return Response(status=status.HTTP_204_NO_CONTENT)
