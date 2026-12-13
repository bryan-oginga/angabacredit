"""
Admin-portal email conversations with leads/clients — see
communications/services/conversation_service.py.

  GET  /api/v1/communications/conversation/?lead=<id>|client=<id>   thread (marks replies read)
  POST /api/v1/communications/conversation/send/                     send an email
  GET  /api/v1/communications/conversation/templates/?lead=|client=  quick follow-ups, filled in
  GET  /api/v1/communications/inbox/                                 latest thread per contact + unread

Webhooks (public, secret in the URL — BREVO_WEBHOOK_SECRET):
  POST /integrations/brevo/events/<secret>/    delivered / opened / clicked / bounced
  POST /integrations/brevo/inbound/<secret>/   replies (Brevo Inbound Parsing)
"""
import json
import logging
import os

from django.http import HttpResponse, HttpResponseNotFound
from django.utils import timezone
from django.utils.crypto import constant_time_compare
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST
from rest_framework.permissions import IsAdminUser
from rest_framework.response import Response
from rest_framework.views import APIView

from communications.models import EmailMessage
from communications.services import conversation_service as conv

logger = logging.getLogger("communications")


def _party(params):
    from clients.models import Client
    from leads.models import Lead
    lead = client = None
    if params.get("lead"):
        lead = Lead.objects.filter(pk=params.get("lead")).first()
    if params.get("client"):
        client = Client.objects.filter(pk=params.get("client")).first()
    return conv.resolve_party(lead, client)


def _user_label(user):
    name = " ".join(p for p in (getattr(user, "first_name", ""), getattr(user, "last_name", "")) if p).strip()
    return name or getattr(user, "email", "") or ""


def _serialize(m: EmailMessage):
    return {
        "id": m.id,
        "direction": m.direction,
        "status": m.status,
        "status_display": m.get_status_display(),
        "from_email": m.from_email,
        "from_name": m.from_name,
        "to_email": m.to_email,
        "subject": m.subject,
        "body": m.body_text,
        "error": m.error,
        "created_at": m.created_at,
        "delivered_at": m.delivered_at,
        "opened_at": m.opened_at,
        "last_opened_at": m.last_opened_at,
        "open_count": m.open_count,
        "clicked_at": m.clicked_at,
        "bounced_at": m.bounced_at,
        "read_at": m.read_at,
        "attachment_count": m.attachment_count,
        "sent_by": _user_label(m.sent_by) if m.sent_by_id else "",
        "lead_id": m.lead_id,
        "client_id": m.client_id,
    }


def _thread_qs(lead, client):
    qs = EmailMessage.objects.select_related("sent_by")
    if lead is not None:
        return qs.filter(lead=lead)
    return qs.filter(client=client)


class ConversationView(APIView):
    permission_classes = [IsAdminUser]

    def get(self, request):
        lead, client = _party(request.query_params)
        if lead is None and client is None:
            return Response({"success": False, "message": "Pass lead or client."}, status=400)
        qs = _thread_qs(lead, client)
        qs.filter(direction=EmailMessage.Direction.IN, read_at__isnull=True).update(read_at=timezone.now())
        name_first, org, _url = conv.party_names(lead, client)
        return Response({
            "success": True,
            "data": {
                "to_email": conv.party_email(lead, client),
                "organization": org,
                "lead_id": lead.id if lead else None,
                "client_id": client.id if client else None,
                "messages": [_serialize(m) for m in qs.order_by("created_at")],
            },
        })


class ConversationSendView(APIView):
    permission_classes = [IsAdminUser]

    def post(self, request):
        lead, client = _party(request.data)
        if lead is None and client is None:
            return Response({"success": False, "message": "Pass lead or client."}, status=400)
        parent = None
        if request.data.get("in_reply_to"):
            parent = EmailMessage.objects.filter(pk=request.data["in_reply_to"]).first()
        try:
            msg = conv.send_email(
                lead=lead, client=client, to_email=request.data.get("to_email") or "",
                subject=request.data.get("subject") or "", body=request.data.get("body") or "",
                sent_by=request.user, template_key=request.data.get("template_key") or "",
                in_reply_to=parent,
            )
        except ValueError as exc:
            return Response({"success": False, "message": str(exc)}, status=400)
        ok = msg.status != EmailMessage.Status.FAILED
        return Response(
            {"success": ok, "message": "Sent." if ok else f"Could not send: {msg.error}", "data": _serialize(msg)},
            status=201 if ok else 502,
        )


class ConversationTemplatesView(APIView):
    permission_classes = [IsAdminUser]

    def get(self, request):
        lead, client = _party(request.query_params)
        return Response({"success": True, "data": conv.render_quick_templates(lead, client)})


class InboxView(APIView):
    """Latest message per conversation, newest first, with unread replies counted."""
    permission_classes = [IsAdminUser]

    def get(self, request):
        recent = EmailMessage.objects.select_related("lead", "client").order_by("-created_at")[:500]
        threads, order = {}, []
        for m in recent:
            key = f"lead:{m.lead_id}" if m.lead_id else (f"client:{m.client_id}" if m.client_id else
                                                       f"email:{m.from_email or m.to_email}")
            if key not in threads:
                party = m.client or m.lead
                threads[key] = {
                    "key": key, "lead_id": m.lead_id, "client_id": m.client_id,
                    "organization": getattr(party, "organization_name", "") or "",
                    "contact": (m.from_name or m.from_email) if m.direction == "in" else m.to_email,
                    "last": _serialize(m), "unread": 0, "messages": 0,
                }
                order.append(key)
            t = threads[key]
            t["messages"] += 1
            if m.direction == "in" and m.read_at is None:
                t["unread"] += 1
        data = [threads[k] for k in order]
        return Response({
            "success": True,
            "data": {"threads": data, "unread": sum(t["unread"] for t in data)},
        })


# ── Brevo webhooks ────────────────────────────────────────────────────────────

def _secret_ok(secret):
    expected = (os.getenv("BREVO_WEBHOOK_SECRET") or "").strip()
    return bool(expected) and constant_time_compare(secret, expected)


@csrf_exempt
@require_POST
def brevo_events_webhook(request, secret):
    if not _secret_ok(secret):
        return HttpResponseNotFound()
    try:
        payload = json.loads(request.body or b"{}")
    except ValueError:
        return HttpResponse(status=400)
    for event in payload if isinstance(payload, list) else [payload]:
        try:
            conv.apply_brevo_event(event)
        except Exception:
            logger.exception("[Conversation] Bad Brevo event: %s", str(event)[:300])
    return HttpResponse("ok")


@csrf_exempt
@require_POST
def brevo_inbound_webhook(request, secret):
    if not _secret_ok(secret):
        return HttpResponseNotFound()
    try:
        payload = json.loads(request.body or b"{}")
    except ValueError:
        return HttpResponse(status=400)
    try:
        conv.handle_inbound(payload)
    except Exception:
        logger.exception("[Conversation] Inbound reply failed")
        return HttpResponse(status=500)  # Brevo retries
    return HttpResponse("ok")
