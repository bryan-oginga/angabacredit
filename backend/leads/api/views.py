from django.db.models import Count, Q
from django.http import HttpResponse
from django.utils import timezone
from rest_framework import filters, status, viewsets
from rest_framework.decorators import action
from rest_framework.pagination import PageNumberPagination
from rest_framework.permissions import BasePermission
from rest_framework.response import Response

from leads.api.serializers import LeadEventSerializer, LeadSerializer
from leads.models import Lead, LeadEvent
from leads.services.export import build_pdf, build_xlsx


class IsSuperAdmin(BasePermission):
    def has_permission(self, request, view):
        return bool(request.user and request.user.is_authenticated and request.user.is_superuser)


class LeadPagination(PageNumberPagination):
    page_size = 25
    page_size_query_param = "page_size"
    max_page_size = 200


class LeadViewSet(viewsets.ModelViewSet):
    """
    /api/v1/leads/                 list (?status=&tenant=live|deleted|none&search=) / create
    /api/v1/leads/{id}/            retrieve / update (status changes are logged) / delete
    /api/v1/leads/{id}/events/     GET timeline, POST {"body": "..."} to add a note
    /api/v1/leads/stats/           counts per status and per tenant state
    /api/v1/leads/export/?type=xlsx|pdf    (same filters as list; not ?format=, which DRF reserves)
    """
    serializer_class = LeadSerializer
    permission_classes = [IsSuperAdmin]
    pagination_class = LeadPagination
    filter_backends = [filters.SearchFilter, filters.OrderingFilter]
    search_fields = ["organization_name", "contact_name", "email", "phone", "subdomain"]
    ordering_fields = ["registered_at", "organization_name", "status", "follow_up_at", "updated_at"]
    ordering = ["-registered_at"]

    def get_queryset(self):
        qs = (
            Lead.objects.select_related("client")
            .annotate(notes_count=Count("events", filter=Q(events__kind=LeadEvent.Kind.NOTE)))
        )
        p = self.request.query_params
        if p.get("status"):
            qs = qs.filter(status=p["status"])
        tenant = p.get("tenant")
        if tenant == "live":
            qs = qs.filter(client__isnull=False)
        elif tenant == "deleted":
            qs = qs.filter(client__isnull=True, tenant_deleted_at__isnull=False)
        elif tenant == "none":
            qs = qs.filter(client__isnull=True, tenant_deleted_at__isnull=True)
        return qs

    def perform_create(self, serializer):
        note = serializer.validated_data.pop("initial_note", "").strip()
        lead = serializer.save(source=Lead.Source.MANUAL)
        LeadEvent.objects.create(lead=lead, kind=LeadEvent.Kind.SYSTEM, body="Lead added manually",
                                 author=self.request.user)
        if note:
            LeadEvent.objects.create(lead=lead, kind=LeadEvent.Kind.NOTE, body=note, author=self.request.user)

    def perform_update(self, serializer):
        serializer.validated_data.pop("initial_note", None)
        old_status = serializer.instance.status
        lead = serializer.save()
        if lead.status != old_status:
            LeadEvent.objects.create(lead=lead, kind=LeadEvent.Kind.STATUS, from_status=old_status,
                                     to_status=lead.status, author=self.request.user)

    @action(detail=True, methods=["get", "post"])
    def events(self, request, pk=None):
        lead = self.get_object()
        if request.method == "POST":
            body = (request.data.get("body") or "").strip()
            if not body:
                return Response({"detail": "Note cannot be empty."}, status=status.HTTP_400_BAD_REQUEST)
            event = LeadEvent.objects.create(lead=lead, kind=LeadEvent.Kind.NOTE, body=body, author=request.user)
            Lead.objects.filter(pk=lead.pk).update(updated_at=timezone.now())
            return Response(LeadEventSerializer(event).data, status=status.HTTP_201_CREATED)
        events = lead.events.select_related("author")
        return Response(LeadEventSerializer(events, many=True).data)

    @action(detail=False, methods=["get"])
    def stats(self, request):
        qs = Lead.objects.all()
        by_status = dict(qs.values("status").annotate(c=Count("id")).values_list("status", "c"))
        now = timezone.now()
        return Response({
            "total": qs.count(),
            "by_status": {s: by_status.get(s, 0) for s, _ in Lead.Status.choices},
            "live": qs.filter(client__isnull=False).count(),
            "deleted": qs.filter(client__isnull=True, tenant_deleted_at__isnull=False).count(),
            "new_this_month": qs.filter(registered_at__year=now.year, registered_at__month=now.month).count(),
            "follow_ups_due": qs.filter(follow_up_at__lte=now).exclude(
                status__in=[Lead.Status.CONVERTED, Lead.Status.LOST]).count(),
            "statuses": [{"value": v, "label": l} for v, l in Lead.Status.choices],
        })

    @action(detail=False, methods=["get"])
    def export(self, request):
        fmt = request.query_params.get("type", "xlsx")
        leads = self.filter_queryset(self.get_queryset()).prefetch_related("events")
        stamp = timezone.localtime().strftime("%Y-%m-%d")
        if fmt == "pdf":
            resp = HttpResponse(build_pdf(leads), content_type="application/pdf")
            resp["Content-Disposition"] = f'attachment; filename="lendpoint-leads-{stamp}.pdf"'
        else:
            resp = HttpResponse(
                build_xlsx(leads),
                content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )
            resp["Content-Disposition"] = f'attachment; filename="lendpoint-leads-{stamp}.xlsx"'
        return resp
