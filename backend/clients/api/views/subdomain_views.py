import logging

from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.permissions import IsAdminUser

from clients.models.client import Client
from clients.services.tenant_subdomain_service import TenantSubdomainService
from publicaudit.utils import log_admin_action

logger = logging.getLogger("clients")


def _get_client_or_404(id):
    try:
        return Client.objects.get(pk=id)
    except Client.DoesNotExist:
        return None


class ClientSubdomainView(APIView):
    """
    PATCH /api/v1/clients/<id>/subdomain/

    Moves a tenant to a new subdomain — the admin-panel equivalent of
    `manage.py rename_tenant_subdomain --force`. Both call the same
    TenantSubdomainService, so this is exactly as safe as the CLI version:
    the Postgres schema itself is renamed, plus every GlobalUser/
    PublicMemberIndex row and the Domain record, all in one transaction.

    Body: { "subdomain": "newname" }

    Every currently logged-in user of this tenant is signed out as a side
    effect (their JWT's embedded schema claim stops matching) — this is
    unavoidable, not a bug, and the response says so explicitly.
    """
    permission_classes = [IsAdminUser]

    def patch(self, request, id):
        if not request.user.is_superuser:
            return Response({"success": False, "message": "Superuser access required."}, status=403)

        client = _get_client_or_404(id)
        if client is None:
            return Response({"success": False, "message": "Client not found."}, status=404)

        new_subdomain = str(request.data.get("subdomain", "")).strip().lower()
        if not new_subdomain:
            return Response({"success": False, "message": "subdomain is required."}, status=400)

        old_subdomain = client.subdomain
        try:
            plan = TenantSubdomainService.rename(
                client, new_subdomain, performed_by=request.user.email,
            )
        except ValueError as exc:
            return Response({"success": False, "message": str(exc)}, status=400)
        except Exception:
            logger.exception("[Subdomain] Unexpected error renaming client %s", id)
            return Response(
                {"success": False, "message": "Could not change the subdomain. Please try again."},
                status=500,
            )

        log_admin_action(
            user=request.user, action="update", request=request,
            content_object=client,
            metadata={
                "organization_name": client.organization_name,
                "field": "subdomain",
                "old_subdomain": old_subdomain,
                "new_subdomain": plan["new_subdomain"],
                "old_schema": plan["old_schema"],
                "new_schema": plan["new_schema"],
            },
        )

        return Response({
            "success": True,
            "message": (
                f"{client.organization_name} is now served at https://{plan['new_domain']}. "
                "Anyone currently logged in to this tenant has been signed out and must log in again."
            ),
            "data": {
                "subdomain": plan["new_subdomain"],
                "schema_name": plan["new_schema"],
                "domain": plan["new_domain"],
            },
        })
