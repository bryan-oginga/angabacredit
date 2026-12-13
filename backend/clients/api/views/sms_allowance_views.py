"""
SMS allowance on LendPoint's SMS account (admin panel → Clients → a client).

  GET    /api/v1/clients/<id>/sms-allowance/   own gateway?, limit, used this period, history
  PATCH  /api/v1/clients/<id>/sms-allowance/   {limit: 2000} custom cap · {limit: null} back to default
         also sms_billing (auto|monthly|wallet), sms_rate (null = default), sms_sender_id
"""
import re
from decimal import Decimal, InvalidOperation

from django_tenants.utils import schema_context
from rest_framework.permissions import IsAdminUser
from rest_framework.response import Response
from rest_framework.views import APIView

from billing import sms_billing
from clients.models import Client, PlatformSMSUsage
from clients.services import platform_sms
from publicaudit.utils import log_admin_action


def _own_gateway(client):
    if not client.schema_name:
        return False
    try:
        with schema_context(client.schema_name):
            from integrations.models.sms_configs import SMSConfig
            return SMSConfig.objects.exists()
    except Exception:
        return False


def _state(client):
    a = platform_sms.allowance_for(client)
    return {
        "own_gateway": _own_gateway(client),
        "sms_billing": client.sms_billing,
        "sms_rate": str(client.sms_rate) if client.sms_rate is not None else None,
        "sms_sender_id": client.sms_sender_id,
        "bill": sms_billing.summary(client),
        "custom_limit": client.platform_sms_limit,
        "default_limit": platform_sms.default_limit(client),   # None = no cap
        **a.as_dict(),
        "history": list(PlatformSMSUsage.objects.filter(client=client).order_by("-updated_at")
                        .values("period", "units", "warned_at", "limit_reached_at")[:12]),
    }


class ClientSMSAllowanceView(APIView):
    permission_classes = [IsAdminUser]

    def get(self, request, id):
        client = Client.objects.select_related("subscription").filter(pk=id).first()
        if client is None:
            return Response({"message": "Client not found."}, status=404)
        return Response(_state(client))

    def patch(self, request, id):
        client = Client.objects.select_related("subscription").filter(pk=id).first()
        if client is None:
            return Response({"message": "Client not found."}, status=404)
        data = request.data
        changes = {}
        if "sms_billing" in data:
            if data["sms_billing"] not in Client.SMSBilling.values:
                return Response({"message": "Choose automatic, bill monthly or own wallet."}, status=400)
            changes["sms_billing"] = data["sms_billing"]
        if "sms_rate" in data:
            rate = None
            if data["sms_rate"] not in (None, ""):
                try:
                    rate = Decimal(str(data["sms_rate"])).quantize(Decimal("0.01"))
                    valid = 0 <= rate < 100
                except InvalidOperation:
                    valid = False
                if not valid:
                    return Response({"message": "Enter a price per SMS in KES, or leave it blank for the default."},
                                    status=400)
            changes["sms_rate"] = rate
        if "sms_sender_id" in data:
            sender = str(data["sms_sender_id"] or "").strip()
            if sender and not re.fullmatch(r"[A-Za-z0-9 _.&-]{1,11}", sender):
                return Response({"message": "A sender ID is up to 11 letters or numbers."}, status=400)
            changes["sms_sender_id"] = sender

        raw = data.get("limit", client.platform_sms_limit)
        if raw in (None, ""):
            limit = None
        else:
            try:
                limit = int(raw)
                if limit < 0:
                    raise ValueError
            except (TypeError, ValueError):
                return Response({"message": "Enter a whole number of SMS, or leave it blank for the default."},
                                status=400)
        previous = client.platform_sms_limit
        client.platform_sms_limit = limit
        before = {f: str(getattr(client, f)) for f in changes}
        for field, value in changes.items():
            setattr(client, field, value)
        client.save(update_fields=["platform_sms_limit", *changes])

        # Raising the cap above what's used lets them be told again next time they near it.
        a = platform_sms.allowance_for(client)
        if a.limit is None or a.used < a.limit:
            PlatformSMSUsage.objects.filter(client=client, period=a.period).update(
                limit_reached_at=None,
                **({"warned_at": None} if a.limit is None or a.used < a.limit * platform_sms.WARN_AT else {}),
            )

        log_admin_action(
            user=request.user, action="update", request=request, content_object=client,
            metadata={"field": "platform_sms_limit", "organization_name": client.organization_name,
                      "previous": previous, "new": limit,
                      "sms_before": before, "sms_after": {f: str(v) for f, v in changes.items()}},
        )
        return Response(_state(client))
