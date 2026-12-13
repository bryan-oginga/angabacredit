import logging

from django.db import connection, transaction
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from lendpoint.common.permissions.base import HasTenantProfile, IsAuthenticated
from members.models.member import Member
from tenant_accounts.permissions.members import CanActivateMember

logger = logging.getLogger("members.activation")


class ResendMemberCredentialsView(APIView):
    """
    POST /api/v1/members/<member_id>/resend-credentials/

    Staff action: give an already-active client a NEW password and send it
    by SMS/email — for clients onboarded before the app (who lost the
    original message) or whose activation SMS never arrived. Same
    permission as activating a client.
    """
    permission_classes = [IsAuthenticated, HasTenantProfile, CanActivateMember]

    def post(self, request, member_id):
        from lendpoint.common.scoping import scope_to_branch
        from members.services.member_activation_service import MemberActivationService
        from members.tasks.activation_notification import send_activation_notifications

        qs = scope_to_branch(Member.objects.select_related("tenant_user"), request.tenant_user,
                             "tenant_user__branch", None)
        member = qs.filter(pk=member_id).first()
        if member is None:
            return Response({"success": False, "error": "Client not found."}, status=status.HTTP_404_NOT_FOUND)

        try:
            with transaction.atomic():
                result = MemberActivationService.resend_credentials(member)
                schema = connection.schema_name
                temp_password = result["temp_password"]
                transaction.on_commit(lambda: send_activation_notifications.apply_async(
                    args=[member.id, schema],
                    kwargs={"temp_password": temp_password, "event": "member_credentials_resent"},
                    countdown=2,
                ))
        except ValueError as exc:
            return Response({"success": False, "error": str(exc)}, status=status.HTTP_400_BAD_REQUEST)

        try:
            from tenantaudit.utils import log_member_action
            log_member_action(user=request.user, action="update", member=member, request=request,
                              metadata={"member_id": member.id, "action_detail": "resend_credentials"})
        except Exception as exc:
            logger.warning("Audit log failed for resend credentials %s: %s", member.id, exc)

        sent_to = member.tenant_user.phone_number or member.tenant_user.email
        return Response({"success": True, "message": f"A new password has been sent to {sent_to}."})
