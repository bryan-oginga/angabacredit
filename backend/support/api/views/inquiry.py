"""
Customer inquiries (the portal's Support page): website contact-form messages,
read and replied to by staff with the `inquiries` permission.

  GET   inquiries/?status=new|open|replied|closed|all&q=   list + counts per status
  GET   inquiries/<id>/                                     one, with replies (marks a new one read)
  PATCH inquiries/<id>/  {"status": "closed"|"open"}        close / reopen
  POST  inquiries/<id>/reply/  {"body": "..."}              email the customer from support@
"""
from django.db.models import Count, Q
from django.utils import timezone
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from support.models import Inquiry, InquiryReply
from support.services import inquiries as svc
from tenant_accounts.permissions.base import can

STATUSES = [s for s, _ in Inquiry.Status.choices]


def _reply(r):
    return {"id": r.id, "body": r.body, "sent_by": r.sent_by_name, "status": r.status,
            "error": r.error, "created_at": r.created_at}


def _inquiry(i, full=False):
    data = {
        "id": i.id, "name": i.name, "email": i.email, "phone": i.phone, "subject": i.subject,
        "preview": i.message[:140], "status": i.status, "source": i.get_source_display(),
        "created_at": i.created_at, "read_at": i.read_at, "last_reply_at": i.last_reply_at,
    }
    if full:
        data["message"] = i.message
        data["replies"] = [_reply(r) for r in i.replies.all()]
    return data


def _log(action, summary, inquiry):
    from tenantaudit.activity import log_event
    log_event("staff", action, summary, object_type="inquiry", object_id=inquiry.id,
              object_label=f"{inquiry.name} <{inquiry.email}>")


class InquiryListView(APIView):
    permission_classes = [IsAuthenticated, can("inquiries", "view")]

    def get(self, request):
        qs = Inquiry.objects.all()
        q = (request.query_params.get("q") or "").strip()
        if q:
            qs = qs.filter(Q(name__icontains=q) | Q(email__icontains=q) | Q(phone__icontains=q)
                           | Q(subject__icontains=q) | Q(message__icontains=q))
        counts = {s: 0 for s in STATUSES}
        counts.update({row["status"]: row["n"] for row in qs.values("status").annotate(n=Count("id"))})
        counts["all"] = sum(counts[s] for s in STATUSES)
        status = request.query_params.get("status") or "all"
        if status in STATUSES:
            qs = qs.filter(status=status)
        return Response({"counts": counts, "results": [_inquiry(i) for i in qs[:200]]})


class InquiryDetailView(APIView):
    permission_classes = [IsAuthenticated, can("inquiries", GET="view", PATCH="reply")]

    def get(self, request, pk):
        inquiry = Inquiry.objects.filter(pk=pk).first()
        if inquiry is None:
            return Response({"detail": "Inquiry not found."}, status=404)
        if inquiry.status == Inquiry.Status.NEW:
            inquiry.status = Inquiry.Status.OPEN
            inquiry.read_at = timezone.now()
            inquiry.read_by = request.user
            inquiry.save(update_fields=["status", "read_at", "read_by", "updated_at"])
        return Response(_inquiry(inquiry, full=True))

    def patch(self, request, pk):
        inquiry = Inquiry.objects.filter(pk=pk).first()
        if inquiry is None:
            return Response({"detail": "Inquiry not found."}, status=404)
        new = request.data.get("status")
        if new == "closed":
            inquiry.status = Inquiry.Status.CLOSED
        elif new == "open":
            inquiry.status = Inquiry.Status.REPLIED if inquiry.last_reply_at else Inquiry.Status.OPEN
        else:
            return Response({"detail": "Status must be 'closed' or 'open'."}, status=400)
        inquiry.save(update_fields=["status", "updated_at"])
        _log("update", f"{'Closed' if new == 'closed' else 'Reopened'} inquiry from {inquiry.name}", inquiry)
        return Response(_inquiry(inquiry, full=True))


class InquiryReplyView(APIView):
    permission_classes = [IsAuthenticated, can("inquiries", "reply")]

    def post(self, request, pk):
        inquiry = Inquiry.objects.filter(pk=pk).first()
        if inquiry is None:
            return Response({"detail": "Inquiry not found."}, status=404)
        body = str(request.data.get("body") or "").strip()
        if not body:
            return Response({"detail": "Write a reply first."}, status=400)
        staff = getattr(request, "tenant_user", None)
        name = getattr(staff, "full_name", "") or request.user.get_full_name() or ""
        reply = svc.send_reply(inquiry, body, user=request.user, staff_name=name)
        if reply.status == InquiryReply.Status.FAILED:
            return Response({"detail": f"The email could not be sent: {reply.error}",
                             "inquiry": _inquiry(inquiry, full=True)}, status=502)
        _log("update", f"Replied to inquiry from {inquiry.name}", inquiry)
        return Response(_inquiry(inquiry, full=True))
