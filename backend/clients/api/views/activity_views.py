import logging

from django_tenants.utils import schema_context
from rest_framework.permissions import IsAdminUser
from rest_framework.response import Response
from rest_framework.views import APIView

from clients.models.client import Client

logger = logging.getLogger("clients")

# Statuses whose schema is guaranteed to exist and be migrated. Querying
# TenantAuditLog before the schema is provisioned would raise ProgrammingError.
_SCHEMA_READY_STATUSES = {Client.Status.ACTIVE, Client.Status.SUSPENDED, Client.Status.ARCHIVED}


class ClientActivityView(APIView):
    """
    GET /api/v1/clients/<id>/activity/?page=1&page_size=20

    Reads TenantAuditLog from inside the tenant's own schema — logins, loan
    actions, member/staff changes, etc. — for the per-tenant "Activity" tab
    on the platform admin's tenant detail page.
    """
    # Platform admins only, like every other clients/ view. Was
    # IsAuthenticated, which let any tenant user read any tenant's audit log.
    permission_classes = [IsAdminUser]

    def get(self, request, id):
        try:
            client = Client.objects.get(pk=id)
        except Client.DoesNotExist:
            return Response({"success": False, "message": "Client not found."}, status=404)

        if client.status not in _SCHEMA_READY_STATUSES or not client.schema_name:
            return Response({"success": True, "count": 0, "page": 1, "page_size": 20, "data": []})

        try:
            page = max(int(request.query_params.get("page", 1)), 1)
            page_size = min(max(int(request.query_params.get("page_size", 20)), 1), 100)
        except ValueError:
            page, page_size = 1, 20

        try:
            with schema_context(client.schema_name):
                from tenantaudit.models import TenantAuditLog

                qs = TenantAuditLog.objects.select_related("user").order_by("-created_at")
                total = qs.count()
                start = (page - 1) * page_size
                rows = qs[start:start + page_size]

                data = [
                    {
                        "id": str(log.id),
                        "category": log.category,
                        "action": log.action,
                        "user_email": getattr(log.user, "email", None),
                        "ip_address": log.ip_address,
                        "metadata": log.metadata,
                        "created_at": log.created_at.isoformat(),
                    }
                    for log in rows
                ]
        except Exception:
            logger.exception("[Activity] Failed to load tenant activity for client %s", id)
            return Response(
                {"success": False, "message": "Could not load activity for this workspace."},
                status=502,
            )

        return Response({
            "success": True,
            "count": total,
            "page": page,
            "page_size": page_size,
            "data": data,
        })
