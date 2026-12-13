from django.template import Context, Template
from rest_framework.permissions import IsAdminUser
from rest_framework.response import Response
from rest_framework.views import APIView

from clients.models.client import Client
from communications.models import MessageTemplate
from communications.services.context_service import build_client_context
from communications.services.segment_service import SEGMENTS, resolve_segment
from communications.services.send_service import send_to_clients


class SegmentListView(APIView):
    """GET /api/v1/communications/segments/ — named recipient segments for the Send Message picker."""
    permission_classes = [IsAdminUser]

    def get(self, request):
        data = [{"key": key, "label": label} for key, label in SEGMENTS.items()]
        return Response({"success": True, "data": data})


class TemplatePreviewView(APIView):
    """
    POST /api/v1/communications/preview/
    Body: { "event_key": "...", "client_id": 5 (optional), "extra_context": {...} (optional) }
    """
    permission_classes = [IsAdminUser]

    def post(self, request):
        event_key = request.data.get("event_key")
        try:
            template = MessageTemplate.objects.get(event_key=event_key)
        except MessageTemplate.DoesNotExist:
            return Response({"success": False, "message": "Unknown template."}, status=404)

        client = None
        client_id = request.data.get("client_id")
        if client_id:
            client = Client.objects.filter(pk=client_id).first()

        context = build_client_context(client)
        context.update(request.data.get("extra_context") or {})

        email_body = Template(template.email_body).render(Context(context)) if template.email_body else ""
        sms_body = Template(template.sms_body).render(Context(context)) if template.sms_body else ""
        subject = Template(template.default_subject).render(Context(context)) if template.default_subject else ""

        return Response({
            "success": True,
            "data": {"subject": subject, "email_body": email_body, "sms_body": sms_body},
        })


class ManualSendView(APIView):
    """
    POST /api/v1/communications/send/
    Body: {
      "event_key": "...",
      "recipient_type": "segment" | "clients",
      "segment": "dormant",          # when recipient_type == "segment"
      "client_ids": [1, 2, 3],       # when recipient_type == "clients"
      "extra_context": {...}         # optional, e.g. {"maintenance_window": "Sat 2-4am EAT"}
    }
    """
    permission_classes = [IsAdminUser]

    def post(self, request):
        event_key = request.data.get("event_key")
        if not MessageTemplate.objects.filter(event_key=event_key, is_active=True).exists():
            return Response({"success": False, "message": "Unknown or inactive template."}, status=400)

        recipient_type = request.data.get("recipient_type")
        if recipient_type == "segment":
            segment = request.data.get("segment")
            try:
                clients = list(resolve_segment(segment))
            except ValueError:
                return Response({"success": False, "message": "Unknown segment."}, status=400)
        elif recipient_type == "clients":
            client_ids = request.data.get("client_ids") or []
            if not client_ids:
                return Response({"success": False, "message": "client_ids is required."}, status=400)
            clients = list(Client.objects.filter(pk__in=client_ids))
        else:
            return Response(
                {"success": False, "message": "recipient_type must be 'segment' or 'clients'."},
                status=400,
            )

        if not clients:
            return Response({"success": False, "message": "No matching recipients."}, status=400)

        result = send_to_clients(
            event_key=event_key,
            clients=clients,
            sent_by=request.user,
            extra_context=request.data.get("extra_context") or {},
        )

        try:
            from publicaudit.utils import log_admin_action
            log_admin_action(
                user=request.user, action="update", request=request,
                metadata={
                    "field": "manual_communication_sent",
                    "event_key": event_key,
                    "recipient_type": recipient_type,
                    "segment": request.data.get("segment"),
                    "recipient_count": result["total"],
                    "sent": result["sent"],
                    "failed": result["failed"],
                },
            )
        except Exception:
            pass

        return Response({
            "success": True,
            "message": f"Sent to {result['sent']} of {result['total']} recipient(s).",
            "data": result,
        })
