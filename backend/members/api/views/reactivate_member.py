import logging
from rest_framework.generics import UpdateAPIView
from rest_framework.response import Response
from rest_framework import status
from members.models.member import Member
from members.api.serializers.reactivate_member_serializer import ReactivateMemberSerializer
from lendpoint.common.permissions.base import IsAuthenticated, HasTenantProfile
from tenant_accounts.permissions.members import CanActivateMember

logger = logging.getLogger("members.activation")


class ReactivateMemberView(UpdateAPIView):
    """
    PATCH endpoint to reactivate a previously deactivated member.
    Re-enables login with a fresh temporary password and re-sends the
    welcome credentials via email + SMS, same as first-time activation.
    """

    queryset = Member.objects.filter(is_activated=False, deactivated_at__isnull=False)
    serializer_class = ReactivateMemberSerializer
    permission_classes = [IsAuthenticated, HasTenantProfile, CanActivateMember]
    http_method_names = ["patch"]
    lookup_field = "id"
    lookup_url_kwarg = "member_id"

    def get_queryset(self):
        # Only clients this staffer can see (branch, field-agent recruits, account manager).
        from lendpoint.common.scoping import scoped_members
        return scoped_members(Member.objects.filter(is_activated=False, deactivated_at__isnull=False), getattr(self.request, "tenant_user", None)
                              or getattr(self.request.user, "tenant_profile", None))

    def update(self, request, *args, **kwargs):
        instance = self.get_object()
        serializer = self.get_serializer(instance, data={}, partial=True)

        try:
            serializer.is_valid(raise_exception=True)
            self.perform_update(serializer)

            logger.info(f"Member reactivated: id={instance.id} | email={instance.tenant_user.email}")

            try:
                from tenantaudit.utils import log_member_action
                log_member_action(
                    user=request.user, action="reactivate", member=instance, request=request,
                    metadata={
                        "member_id": instance.id,
                        "member_email": instance.tenant_user.email,
                        "performed_by_role": getattr(request.tenant_user, "role", "unknown"),
                    },
                )
            except Exception as audit_exc:
                logger.warning("Audit log failed for member reactivation %s: %s", instance.id, audit_exc)

            return Response({
                "success": True,
                "message": f"Client reactivated. Fresh login credentials sent to {instance.tenant_user.email}",
                "data": serializer.data,
            }, status=status.HTTP_200_OK)

        except Exception as e:
            logger.exception(f"Failed to reactivate member id={instance.id}: {str(e)}")
            return Response({"success": False, "error": str(e)}, status=status.HTTP_400_BAD_REQUEST)
