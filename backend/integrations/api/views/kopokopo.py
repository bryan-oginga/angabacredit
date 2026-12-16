"""
/api/v1/integrations/kopokopo/

  config/                     the lender's Kopo Kopo account (admin only)
  config/test/                check the credentials with Kopo Kopo
  config/register-webhooks/   subscribe our till-payment URL with Kopo Kopo
  payments/                   recent till payments and where they went
  payouts/                    disbursements sent through Kopo Kopo
  payouts/<id>/resolve/       settle a payout Kopo Kopo never confirmed
  payout-options/             for the disburse dialog (any staff who can disburse)
"""
from django.core.exceptions import ValidationError
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import serializers, status
from rest_framework.response import Response
from rest_framework.views import APIView

from integrations.models.kopokopo_config import TenantKopoKopoConfig
from integrations.services.kopokopo_service import KopoKopoClient, KopoKopoError
from lendpoint.common.permissions.base import HasTenantProfile, IsAuthenticated
from tenant_accounts.permissions.base import can
from tenant_accounts.permissions.staff import IsBusinessAdmin

ADMIN = [IsAuthenticated, HasTenantProfile, IsBusinessAdmin]
SECRETS = ("client_id", "client_secret", "api_key")
MASK = "********"
PAGE = 50


class KopoKopoConfigSerializer(serializers.ModelSerializer):
    client_id = serializers.CharField(write_only=True, required=False, allow_blank=True)
    client_secret = serializers.CharField(write_only=True, required=False, allow_blank=True)
    api_key = serializers.CharField(write_only=True, required=False, allow_blank=True)
    has_credentials = serializers.SerializerMethodField()
    callback_urls = serializers.SerializerMethodField()

    class Meta:
        model = TenantKopoKopoConfig
        fields = ["id", "environment", "account_type", "client_id", "client_secret", "api_key", "till_number", "stk_till_number",
                  "collections_enabled", "use_for_stk", "payouts_enabled", "prefer_from_amount", "is_active",
                  "webhooks_registered_at", "webhook_subscriptions", "has_credentials", "callback_urls",
                  "created_at", "updated_at"]
        read_only_fields = ["id", "webhooks_registered_at", "webhook_subscriptions", "created_at", "updated_at"]

    def get_has_credentials(self, obj):
        return {k: bool(getattr(obj, k)) for k in SECRETS}

    def get_callback_urls(self, obj):
        return {k: obj.callback_url(k) for k in ("payments", "stk", "payout")}

    def validate_till_number(self, value):
        value = (value or "").strip()
        if not value:
            raise serializers.ValidationError("Enter the till number customers pay.")
        return value

    def validate(self, attrs):
        # Secrets left blank or masked on edit keep their saved value.
        for key in SECRETS:
            if key in attrs and attrs[key].strip() in ("", MASK):
                attrs.pop(key)
            elif key in attrs:
                attrs[key] = attrs[key].strip()
        account_type = attrs.get("account_type", getattr(self.instance, "account_type", "till"))
        use_for_stk = attrs.get("use_for_stk", getattr(self.instance, "use_for_stk", False))
        stk_till = attrs.get("stk_till_number", getattr(self.instance, "stk_till_number", ""))
        if account_type == "paybill" and use_for_stk and not (stk_till or "").strip():
            raise serializers.ValidationError({"stk_till_number": (
                "Kopo Kopo can't send prompts to a paybill. Enter your Online Payments Account number, "
                "or switch prompts off.")})
        if self.instance is None:
            missing = [k for k in SECRETS if not attrs.get(k)]
            if missing:
                raise serializers.ValidationError(
                    {k: "Required — copy it from your Kopo Kopo application." for k in missing})
        return attrs


class ConfigView(APIView):
    permission_classes = ADMIN

    def get(self, request):
        config = TenantKopoKopoConfig.objects.first()
        return Response(KopoKopoConfigSerializer(config).data if config else None)

    def put(self, request):
        config = TenantKopoKopoConfig.objects.first()
        ser = KopoKopoConfigSerializer(config, data=request.data, partial=config is not None)
        ser.is_valid(raise_exception=True)
        config = ser.save(tenant=request.tenant) if config is None else ser.save()
        return Response(KopoKopoConfigSerializer(config).data)

    def delete(self, request):
        TenantKopoKopoConfig.objects.all().delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class TestView(APIView):
    permission_classes = ADMIN
    throttle_scope = "staff_write"

    def post(self, request):
        config = TenantKopoKopoConfig.objects.first()
        if config is None:
            return Response({"ok": False, "detail": "Save your Kopo Kopo details first."}, status=400)
        try:
            return Response({"ok": True, "detail": KopoKopoClient(config).test()})
        except KopoKopoError as e:
            return Response({"ok": False, "detail": str(e)}, status=400)


class RegisterWebhooksView(APIView):
    """Subscribe our payments URL for each till event (Kopo Kopo sends them nowhere until we do)."""
    permission_classes = ADMIN
    throttle_scope = "staff_write"

    def post(self, request):
        from integrations.services.kopokopo_payments import WEBHOOK_EVENTS

        config = TenantKopoKopoConfig.objects.first()
        if config is None:
            return Response({"ok": False, "detail": "Save your Kopo Kopo details first."}, status=400)
        client, url = KopoKopoClient(config), config.callback_url("payments")
        done, errors = dict(config.webhook_subscriptions or {}), {}
        for event in WEBHOOK_EVENTS:
            try:
                done[event] = client.subscribe(event, url, config.till_number) or "subscribed"
            except KopoKopoError as e:
                errors[event] = str(e)
        config.webhook_subscriptions = done
        if not errors:
            config.webhooks_registered_at = timezone.now()
        config.save(update_fields=["webhook_subscriptions", "webhooks_registered_at", "updated_at"])
        body = {"ok": not errors, "errors": errors, "config": KopoKopoConfigSerializer(config).data,
                "detail": "Kopo Kopo will now send till payments to this system." if not errors
                else "Some subscriptions failed: " + "; ".join(f"{k}: {v}" for k, v in errors.items())}
        return Response(body, status=200 if not errors else 400)


class PaymentsView(APIView):
    permission_classes = ADMIN

    def get(self, request):
        from finance.models.c2b_transactions import MpesaC2BTransaction
        from finance.models.general_ledger import GeneralLedger

        rows = list(MpesaC2BTransaction.objects.filter(provider="kopokopo").select_related("suspense_item")[:PAGE])
        posted = dict(GeneralLedger.objects.filter(mpesa_receipt__in=[r.trans_id for r in rows])
                      .values_list("mpesa_receipt", "loan_application__application_ref"))
        out = []
        for r in rows:
            suspense = getattr(r, "suspense_item", None)
            out.append({
                "id": str(r.pk), "receipt": r.trans_id, "amount": str(r.trans_amount),
                "received_at": r.trans_time, "payer": " ".join(p for p in (r.first_name, r.last_name) if p),
                "phone": r.msisdn if not len(r.msisdn or "") == 64 else "", "account": r.bill_ref_number or "",
                "loan": posted.get(r.trans_id) or "",
                "status": "posted" if r.trans_id in posted else ("unmatched" if suspense else "received"),
            })
        return Response(out)


def _payout_row(t):
    return {
        "id": t.pk, "loan": t.loan_application.application_ref, "loan_id": t.loan_application_id,
        "amount": str(t.amount), "to": t.destination_label, "status": t.status,
        "receipt": t.transaction_receipt or "", "message": t.error_message or t.result_description or "",
        "created_at": t.created_at, "completed_at": t.transaction_completed_at,
    }


class PayoutsView(APIView):
    permission_classes = ADMIN

    def get(self, request):
        from finance.models.b2c_transactions import MpesaB2CTransaction

        qs = MpesaB2CTransaction.objects.filter(provider="kopokopo").select_related("loan_application")
        if request.query_params.get("open") == "1":
            qs = qs.filter(status__in=["INITIATED", "PROCESSING"])
        return Response([_payout_row(t) for t in qs[:PAGE]])


class PayoutResolveView(APIView):
    permission_classes = ADMIN
    throttle_scope = "staff_write"

    def post(self, request, pk):
        from finance.models.b2c_transactions import MpesaB2CTransaction
        from integrations.services.kopokopo_payments import resolve_payout

        txn = get_object_or_404(MpesaB2CTransaction, pk=pk, provider="kopokopo")
        try:
            txn = resolve_payout(txn, outcome=request.data.get("outcome"),
                                 receipt=request.data.get("receipt") or "", note=request.data.get("note") or "")
        except ValidationError as e:
            return Response({"detail": e.messages[0]}, status=400)
        return Response(_payout_row(txn))


class PayoutOptionsView(APIView):
    """Disburse dialog: is Kopo Kopo available, and from what amount it's preselected."""
    permission_classes = [IsAuthenticated, HasTenantProfile, can("loans", "disburse")]

    def get(self, request):
        config = TenantKopoKopoConfig.active()
        available = bool(config and config.payouts_enabled)
        return Response({
            "available": available,
            "prefer_from_amount": str(config.prefer_from_amount) if available and config.prefer_from_amount else None,
            "pays_paybill_and_till": available,
        })
