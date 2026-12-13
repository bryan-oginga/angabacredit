import logging

from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status
from django.shortcuts import get_object_or_404

from staff.models.staff import Staff
from staff.services.credentials import send_new_credentials
from lendpoint.common.permissions.base import IsAuthenticated, HasTenantProfile
from tenant_accounts.permissions.staff import IsBusinessAdmin

logger = logging.getLogger(__name__)


class ResendCredentialsView(APIView):
    """
    POST /api/v1/staff/<id>/resend-credentials/

    Generates a new temporary password, saves it on the GlobalUser,
    then sends the login URL, email, and password via email + SMS.
    Only business_admin can call this.
    """
    permission_classes = [IsAuthenticated, HasTenantProfile, IsBusinessAdmin]

    def post(self, request, id):
        staff = get_object_or_404(Staff, id=id)
        tenant_user = staff.tenant_user
        # A new password sent to another admin's phone/email: same right as editing them.
        from staff.utils.access import admin_manage_guard
        error = admin_manage_guard(request.tenant_user, tenant_user)
        if error:
            return Response({"detail": error}, status=status.HTTP_403_FORBIDDEN)
        first_name = tenant_user.first_name
        email = tenant_user.email

        sent = send_new_credentials(tenant_user)
        email_sent, sms_sent = sent["email_sent"], sent["sms_sent"]

        # Audit
        try:
            from tenantaudit.utils import log_audit
            log_audit(
                category="staff",
                action="password_reset",
                user=request.user,
                request=request,
                content_object=staff,
                metadata={
                    "target_staff_id": staff.employee_id,
                    "target_email": email,
                    "email_sent": email_sent,
                    "sms_sent": sms_sent,
                    "performed_by": getattr(request.user, "email", "?"),
                },
            )
        except Exception as exc:
            logger.warning("[ResendCredentials] Audit log failed: %s", exc)

        return Response({
            "success": True,
            "message": f"New credentials sent to {first_name}.",
            "email_sent": email_sent,
            "sms_sent": sms_sent,
        }, status=status.HTTP_200_OK)
