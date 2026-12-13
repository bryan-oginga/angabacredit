"""
GET /api/v1/audits/activity/           the Activity Log (business admins, auditors)
      ?area= &actor=<id|system> &q= &date_from= &date_to= &page=
      &export=csv                      download what's filtered
GET /api/v1/audits/activity/?member=<id> | ?loan=<id>
                                       one record's history — any staff member
GET /api/v1/audits/activity/actors/    people who appear in the log (for the filter)
"""
import csv
import io

from django.db.models import Q
from django.http import HttpResponse
from django.utils.dateparse import parse_date
from rest_framework.pagination import PageNumberPagination
from rest_framework.permissions import BasePermission
from rest_framework.response import Response
from rest_framework.views import APIView

from lendpoint.common.permissions.base import HasTenantProfile, IsAuthenticated
from tenantaudit.activity import log_event
from tenantaudit.models.activity_log import ActivityLog

STAFF_ROLES = ("business_admin", "credit_admin", "branch_manager", "loan_officer", "auditor")


class CanReadActivity(BasePermission):
    def has_permission(self, request, view):
        tu = getattr(request.user, "tenant_profile", None)
        if tu is None:
            return False
        scoped = request.query_params.get("member") or request.query_params.get("loan")
        if scoped:
            return tu.role in STAFF_ROLES
        return tu.has_module_perm("tenantaudit", "view")


class _Pages(PageNumberPagination):
    page_size = 50
    max_page_size = 200
    page_size_query_param = "page_size"


def _row(a):
    return {
        "id": a.pk, "at": a.created_at, "actor_id": a.actor_id, "actor": a.actor_name, "role": a.actor_role,
        "ip": a.ip_address, "area": a.area, "area_label": a.get_area_display(), "action": a.action,
        "summary": a.summary, "changes": a.changes, "object_label": a.object_label,
        "member_id": a.member_id, "loan_id": a.loan_id,
    }


def _filtered(params):
    qs = ActivityLog.objects.all()
    if params.get("member"):
        qs = qs.filter(member_id=params["member"])
    if params.get("loan"):
        qs = qs.filter(loan_id=params["loan"])
    if params.get("area"):
        qs = qs.filter(area=params["area"])
    actor = params.get("actor")
    if actor == "system":
        qs = qs.filter(actor_id__isnull=True)
    elif actor and actor.isdigit():
        qs = qs.filter(actor_id=int(actor))
    q = (params.get("q") or "").strip()
    if q:
        qs = qs.filter(Q(summary__icontains=q) | Q(object_label__icontains=q) | Q(actor_name__icontains=q))
    start, end = parse_date(params.get("date_from") or ""), parse_date(params.get("date_to") or "")
    if start:
        qs = qs.filter(created_at__date__gte=start)
    if end:
        qs = qs.filter(created_at__date__lte=end)
    return qs.order_by("-created_at", "-id")


class ActivityLogView(APIView):
    permission_classes = [IsAuthenticated, HasTenantProfile, CanReadActivity]

    def get(self, request):
        qs = _filtered(request.query_params)
        if request.query_params.get("export") == "csv":
            return self._csv(request, qs)
        pager = _Pages()
        page = pager.paginate_queryset(qs, request, view=self)
        return pager.get_paginated_response([_row(a) for a in page])

    def _csv(self, request, qs):
        if not request.user.tenant_profile.has_module_perm("tenantaudit", "view"):
            return Response({"detail": "Not allowed."}, status=403)
        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow(["Date & time", "Person", "Role", "IP address", "Area", "What happened", "Changes"])
        for a in qs[:20000]:
            changes = "; ".join(f"{c.get('label')}: {c.get('old')} → {c.get('new')}" for c in (a.changes or []))
            writer.writerow([a.created_at.isoformat(timespec="seconds"), a.actor_name, a.actor_role,
                             a.ip_address or "", a.get_area_display(), a.summary, changes])
        log_event("export", "export", "Exported the activity log (CSV)", object_type="report", object_label="Activity log")
        response = HttpResponse(buf.getvalue(), content_type="text/csv")
        response["Content-Disposition"] = 'attachment; filename="activity_log.csv"'
        return response


class ActivityActorsView(APIView):
    permission_classes = [IsAuthenticated, HasTenantProfile, CanReadActivity]

    def get(self, request):
        people = (ActivityLog.objects.filter(actor_id__isnull=False)
                  .values("actor_id", "actor_name").order_by("actor_name").distinct())
        seen, out = set(), []
        for p in people:
            if p["actor_id"] not in seen:
                seen.add(p["actor_id"])
                out.append({"id": p["actor_id"], "name": p["actor_name"]})
        return Response({"results": out, "areas": [{"value": v, "label": l} for v, l in ActivityLog.Area.choices]})
