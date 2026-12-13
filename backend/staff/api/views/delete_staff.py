import logging

from django.db import transaction
from django.db.models import ProtectedError
from rest_framework import generics, status
from rest_framework.response import Response

from staff.models.staff import Staff
from staff.utils.access import admin_manage_guard, last_active_admin_guard, last_admin_manager_guard
from lendpoint.common.permissions.base import IsAuthenticated, HasTenantProfile
from tenant_accounts.permissions.staff import IsBusinessAdmin

logger = logging.getLogger(__name__)


class StaffDeleteView(generics.DestroyAPIView):
    """
    Deleting a staff member removes their LOGIN, not just the Staff profile
    row — previously only Staff was deleted, so the TenantUser + auth user
    (and their permissions) survived and the "deleted" person could still
    sign in. TenantUser.delete() cascades Staff and cleans up the auth user
    and public index. If other records protect the TenantUser from deletion
    (e.g. loans they were assigned or created), the account is deactivated
    instead so access is still revoked.
    """
    queryset = Staff.objects.select_related("tenant_user__user")
    permission_classes = [IsAuthenticated, HasTenantProfile, IsBusinessAdmin]
    lookup_field = "id"

    def destroy(self, request, *args, **kwargs):
        staff = self.get_object()
        tenant_user = staff.tenant_user

        if tenant_user.pk == request.tenant_user.pk:
            return Response({"detail": "You can't delete your own account."}, status=status.HTTP_400_BAD_REQUEST)
        error = admin_manage_guard(request.tenant_user, tenant_user)
        if error:
            return Response({"detail": error}, status=status.HTTP_403_FORBIDDEN)
        error = last_active_admin_guard(tenant_user) or last_admin_manager_guard(tenant_user, removing=True)
        if error:
            return Response({"detail": error}, status=status.HTTP_400_BAD_REQUEST)

        meta = {"employee_id": staff.employee_id, "email": tenant_user.email, "role": tenant_user.role}
        try:
            with transaction.atomic():
                tenant_user.delete()
            outcome = "deleted"
        except ProtectedError:
            with transaction.atomic():
                tenant_user.is_active = False
                tenant_user.save(update_fields=["is_active"])
                if tenant_user.user_id:
                    tenant_user.user.is_active = False
                    tenant_user.user.save(update_fields=["is_active"])
                staff.is_suspended = True
                staff.save(update_fields=["is_suspended"])
            outcome = "deactivated"
            logger.info("[StaffDelete] %s kept (linked records) and deactivated", meta["employee_id"])

        try:
            from tenantaudit.utils import log_audit
            log_audit(category="staff", action="delete", user=request.user, request=request,
                      content_object=None, metadata={**meta, "outcome": outcome,
                                                     "performed_by": getattr(request.user, "email", "?")})
        except Exception as exc:
            logger.warning("[StaffDelete] audit failed: %s", exc)

        if outcome == "deactivated":
            return Response(
                {"detail": "This staff member has linked records, so their account was deactivated instead of deleted."},
                status=status.HTTP_200_OK,
            )
        return Response(status=status.HTTP_204_NO_CONTENT)
