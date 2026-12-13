"""
Bulk SMS API — compose, preview, send, history, templates.

  GET  bulk-sms/options/                 audiences, placeholders, groups, allowance
  POST bulk-sms/preview/                 who it reaches, skipped, SMS count, samples
  GET  bulk-sms/                         send history
  POST bulk-sms/                         send (queues it)
  GET  bulk-sms/<id>/                    one send
  GET  bulk-sms/<id>/recipients/         its recipients (?status=failed)
  POST bulk-sms/<id>/cancel/             stop what hasn't gone out yet
  POST bulk-sms/<id>/retry-failed/       resend the failed ones
  GET/POST sms-templates/  ·  GET/PUT/PATCH/DELETE sms-templates/<id>/
"""
from django.db import connection, transaction
from django.utils import timezone
from rest_framework import generics, serializers, status
from rest_framework.response import Response
from rest_framework.views import APIView

from lendpoint.common.permissions.base import IsAuthenticated, HasTenantProfile
from notifications.models import BulkSMSCampaign, BulkSMSRecipient, SMSTemplate
from notifications.services import bulk_sms as svc
from tenant_accounts.permissions.base import can

PERMS = [IsAuthenticated, HasTenantProfile, can("messaging", GET="view", POST="send", PUT="send",
                                                 PATCH="send", DELETE="send")]
KINDS = [k for k, _ in BulkSMSCampaign.Kind.choices]


# ── Serializers ──────────────────────────────────────────────────────────────

class CampaignSerializer(serializers.ModelSerializer):
    created_by_name = serializers.SerializerMethodField()
    pending_count = serializers.SerializerMethodField()

    class Meta:
        model = BulkSMSCampaign
        fields = ["id", "message", "kind", "audience", "audience_label", "filters", "status",
                  "total_recipients", "sent_count", "failed_count", "skipped_count", "pending_count",
                  "total_parts", "created_by_name", "created_at", "completed_at"]

    def get_created_by_name(self, obj):
        return obj.created_by.full_name if obj.created_by else ""

    def get_pending_count(self, obj):
        if obj.status not in (BulkSMSCampaign.Status.QUEUED, BulkSMSCampaign.Status.SENDING):
            return 0
        return obj.recipients.filter(
            status__in=[BulkSMSRecipient.Status.PENDING, BulkSMSRecipient.Status.SENDING]).count()


class RecipientSerializer(serializers.ModelSerializer):
    class Meta:
        model = BulkSMSRecipient
        fields = ["id", "member", "name", "phone", "text", "parts", "status", "error", "sent_at"]


class TemplateSerializer(serializers.ModelSerializer):
    class Meta:
        model = SMSTemplate
        fields = ["id", "name", "body", "kind", "created_at", "updated_at"]

    def validate_body(self, value):
        value = (value or "").strip()
        if not value:
            raise serializers.ValidationError("The message can't be empty.")
        bad = svc.unknown_placeholders(value)
        if bad:
            raise serializers.ValidationError(f"Unknown placeholder: {', '.join('{' + b + '}' for b in bad)}")
        return value


# ── Helpers ──────────────────────────────────────────────────────────────────

def _read_compose(data):
    """→ (audience, filters, message, kind) or raises AudienceError."""
    message = (data.get("message") or "").strip()
    kind = data.get("kind") or "service"
    if kind not in KINDS:
        raise svc.AudienceError("Choose whether this is a reminder or a promotion.")
    if message:
        bad = svc.unknown_placeholders(message)
        if bad:
            raise svc.AudienceError(f"Unknown placeholder: {', '.join('{' + b + '}' for b in bad)}")
    filters = data.get("filters") or {}
    if not isinstance(filters, dict):
        filters = {}
    return data.get("audience"), filters, message, kind


def _allowance():
    """SMS allowance on LendPoint's account, or None when the tenant has its own gateway."""
    from clients.services.platform_sms import current_allowance
    a = current_allowance()
    if a is None:
        return {"on_platform": False}
    from billing.sms_billing import is_billable, rate_for
    from clients.models import Client
    client = Client.objects.select_related("subscription").get(pk=a.client_id)
    return {**a.as_dict(), "billed": is_billable(client), "rate": str(rate_for(client))}


def _over(allowance, parts):
    """More SMS than are left? Never, on their own gateway or with no cap."""
    left = allowance.get("remaining")
    return bool(allowance.get("on_platform") and left is not None and parts > left)


def _summary(plan):
    msgs = plan["messages"]
    parts = sum(m["parts"] for m in msgs)
    allowance = _allowance()
    return {
        "allowance": allowance,
        "over_allowance": _over(allowance, parts),
        "audience_label": plan["label"],
        "count": len(msgs),
        "skipped": plan["skipped"],
        "skipped_total": sum(plan["skipped"].values()),
        "total_parts": parts,
    }


# ── Views ────────────────────────────────────────────────────────────────────

class BulkSMSOptionsView(APIView):
    permission_classes = PERMS

    def get(self, request):
        from settings.models.tenant_features import TenantFeatures
        groups = []
        if TenantFeatures.for_tenant().is_enabled("group_lending"):
            from group_lending.models import LendingGroup
            from lendpoint.common.scoping import scope_request
            groups = list(scope_request(LendingGroup.objects.filter(status="active"), request,
                                        branch_lookup="branch", officer_lookup="loan_officer")
                          .order_by("name").values("id", "name"))
        return Response({
            "audiences": [
                {"key": k, "label": label, "description": desc, "option": opt}
                for k, (label, desc, opt) in svc.AUDIENCES.items()
                if k != "group" or groups
            ],
            "placeholders": [{"key": k, "description": d} for k, d in svc.PLACEHOLDERS.items()],
            "groups": groups,
            "max_recipients": svc.MAX_RECIPIENTS,
            "allowance": _allowance(),
        })


class BulkSMSPreviewView(APIView):
    """What Send would do — nothing is sent. An empty message just counts the audience."""
    permission_classes = PERMS

    def post(self, request):
        try:
            audience, filters, message, kind = _read_compose(request.data)
            plan = svc.build_messages(request, audience, filters, message or " ", kind)
        except svc.AudienceError as e:
            return Response({"detail": str(e)}, status=status.HTTP_400_BAD_REQUEST)
        out = _summary(plan)
        if not message:
            out["total_parts"] = 0
            out["over_allowance"] = False
            out["samples"] = []
        else:
            out["samples"] = [{"name": m["name"], "phone": m["phone"], "text": m["text"], "parts": m["parts"]}
                              for m in plan["messages"][: svc.PREVIEW_SAMPLES]]
        return Response(out)


class BulkSMSCampaignListView(generics.ListAPIView):
    permission_classes = PERMS
    serializer_class = CampaignSerializer

    def get_queryset(self):
        return BulkSMSCampaign.objects.select_related("created_by").order_by("-created_at")

    def post(self, request):
        try:
            audience, filters, message, kind = _read_compose(request.data)
            if not message:
                raise svc.AudienceError("Write the message first.")
            plan = svc.build_messages(request, audience, filters, message, kind)
        except svc.AudienceError as e:
            return Response({"detail": str(e)}, status=status.HTTP_400_BAD_REQUEST)
        if not plan["messages"]:
            return Response({"detail": "Nobody in that list can receive an SMS."},
                            status=status.HTTP_400_BAD_REQUEST)
        parts = sum(m["parts"] for m in plan["messages"])
        allowance = _allowance()
        if _over(allowance, parts):
            return Response({"detail": (
                f"This send needs {parts:,} SMS but only {allowance['remaining']:,} are left on your "
                f"{allowance['period_label']} on LendPoint's SMS account. Add your own SMS account under "
                f"Integrations → SMS to send without limits, or send to fewer clients."
            ), "allowance": allowance}, status=status.HTTP_400_BAD_REQUEST)

        with transaction.atomic():
            campaign = BulkSMSCampaign.objects.create(
                message=message, kind=kind, audience=audience, audience_label=plan["label"],
                filters=plan["filters"], total_recipients=len(plan["messages"]),
                skipped_count=sum(plan["skipped"].values()),
                total_parts=sum(m["parts"] for m in plan["messages"]),
                created_by=getattr(request.user, "tenant_profile", None),
            )
            BulkSMSRecipient.objects.bulk_create([
                BulkSMSRecipient(campaign=campaign, member_id=m["member_id"], name=m["name"][:255],
                                 phone=m["phone"], text=m["text"], parts=m["parts"])
                for m in plan["messages"]
            ], batch_size=1000)

        from notifications.tasks import send_bulk_sms_campaign_task
        schema = connection.schema_name
        transaction.on_commit(lambda: send_bulk_sms_campaign_task.delay(schema, campaign.id))
        return Response(CampaignSerializer(campaign).data, status=status.HTTP_202_ACCEPTED)


class BulkSMSCampaignDetailView(generics.RetrieveAPIView):
    permission_classes = PERMS
    serializer_class = CampaignSerializer
    queryset = BulkSMSCampaign.objects.select_related("created_by")


class BulkSMSRecipientListView(generics.ListAPIView):
    permission_classes = PERMS
    serializer_class = RecipientSerializer

    def get_queryset(self):
        qs = BulkSMSRecipient.objects.filter(campaign_id=self.kwargs["pk"]).order_by("id")
        st = self.request.query_params.get("status")
        if st in BulkSMSRecipient.Status.values:
            qs = qs.filter(status=st)
        search = (self.request.query_params.get("search") or "").strip()
        if search:
            from django.db.models import Q
            qs = qs.filter(Q(name__icontains=search) | Q(phone__icontains=search))
        return qs


class BulkSMSCancelView(APIView):
    permission_classes = PERMS

    def post(self, request, pk):
        campaign = generics.get_object_or_404(BulkSMSCampaign, pk=pk)
        if campaign.status not in (BulkSMSCampaign.Status.QUEUED, BulkSMSCampaign.Status.SENDING):
            return Response({"detail": "This send has already finished."}, status=status.HTTP_400_BAD_REQUEST)
        campaign.status = BulkSMSCampaign.Status.CANCELLED
        campaign.completed_at = timezone.now()
        campaign.save(update_fields=["status", "completed_at"])
        campaign.recipients.filter(status=BulkSMSRecipient.Status.PENDING) \
            .update(status=BulkSMSRecipient.Status.CANCELLED)
        campaign.refresh_counts()
        return Response(CampaignSerializer(campaign).data)


class BulkSMSRetryFailedView(APIView):
    permission_classes = PERMS

    def post(self, request, pk):
        campaign = generics.get_object_or_404(BulkSMSCampaign, pk=pk)
        if campaign.status in (BulkSMSCampaign.Status.QUEUED, BulkSMSCampaign.Status.SENDING):
            return Response({"detail": "Wait for this send to finish first."}, status=status.HTTP_400_BAD_REQUEST)
        n = campaign.recipients.filter(status=BulkSMSRecipient.Status.FAILED) \
            .update(status=BulkSMSRecipient.Status.PENDING, error="")
        if not n:
            return Response({"detail": "Nothing failed in this send."}, status=status.HTTP_400_BAD_REQUEST)
        campaign.status = BulkSMSCampaign.Status.QUEUED
        campaign.completed_at = None
        campaign.save(update_fields=["status", "completed_at"])

        from notifications.tasks import send_bulk_sms_campaign_task
        send_bulk_sms_campaign_task.delay(connection.schema_name, campaign.id)
        return Response({"queued": n}, status=status.HTTP_202_ACCEPTED)


class SMSTemplateListView(generics.ListCreateAPIView):
    permission_classes = PERMS
    serializer_class = TemplateSerializer
    pagination_class = None
    queryset = SMSTemplate.objects.all()

    def perform_create(self, serializer):
        serializer.save(created_by=getattr(self.request.user, "tenant_profile", None))


class SMSTemplateDetailView(generics.RetrieveUpdateDestroyAPIView):
    permission_classes = PERMS
    serializer_class = TemplateSerializer
    queryset = SMSTemplate.objects.all()


class SMSAllowanceView(APIView):
    """GET sms-allowance/ — how much of LendPoint's SMS allowance this organisation has used."""
    permission_classes = [IsAuthenticated, HasTenantProfile]

    def get(self, request):
        return Response(_allowance())
