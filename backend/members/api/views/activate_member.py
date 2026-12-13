import logging
from rest_framework.generics import UpdateAPIView
from rest_framework.response import Response
from rest_framework import status
from members.models.member import Member
from members.api.serializers.activate_member_serializer import ActivateMemberSerializer
from lendpoint.common.permissions.base import IsAuthenticated, HasTenantProfile
from tenant_accounts.permissions.members import CanActivateMember

logger = logging.getLogger("members.activate_member_view")


class ActivateMemberView(UpdateAPIView):
    """
    PATCH endpoint to activate a member.
    Activates the member, sets activated_at, and triggers
    email/SMS notifications via Celery task.
    """

    queryset = Member.objects.filter(is_activated=False)
    serializer_class = ActivateMemberSerializer
    permission_classes = [IsAuthenticated, HasTenantProfile, CanActivateMember]
    http_method_names = ["patch"]
    lookup_field = "id"
    lookup_url_kwarg = "member_id"

    def get_queryset(self):
        # Only clients this staffer can see (branch, field-agent recruits, account manager).
        from lendpoint.common.scoping import scoped_members
        return scoped_members(Member.objects.filter(is_activated=False), getattr(self.request, "tenant_user", None)
                              or getattr(self.request.user, "tenant_profile", None))

    def update(self, request, *args, **kwargs):
        # 1️⃣ Get member instance
        instance = self.get_object()

        # 2️⃣ The organisation's activation rules — registration fee (only when switched on in
        # Settings → Financial with an amount above 0), KYC (unless switched off in
        # Settings → Clients) and required client details. Same rules as the partner API.
        from members.services.member_activation_service import activation_blockers
        # {"verify_kyc": true}: mark KYC verified in the same step (the loan form's one-click
        # "Verify KYC and activate"), for staff who may edit client details.
        if str(request.data.get("verify_kyc", "")).lower() in ("1", "true", "yes") and not instance.is_kyc_verified:
            me = getattr(request, "tenant_user", None) or getattr(request.user, "tenant_profile", None)
            if me is None or not me.has_module_perm("members", "change"):
                return Response({"error": "You can't verify KYC.", "readable": "You don't have permission to verify KYC."},
                                status=status.HTTP_403_FORBIDDEN)
            instance.is_kyc_verified = True
            instance.save(update_fields=["is_kyc_verified"])
        blockers = activation_blockers(instance)
        if blockers:
            first = blockers[0]
            return Response(
                {
                    "error": "Activation blocked",
                    "readable": " ".join(str(b) for b in blockers),
                    "code": first.code,
                    "blockers": [b.payload() for b in blockers],
                    **{k: v for b in blockers for k, v in b.extra.items()},
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        # 3️⃣ Use serializer with partial update
        serializer = self.get_serializer(instance, data={}, partial=True)

        try:
            # 4️⃣ Validate and update
            serializer.is_valid(raise_exception=True)
            self.perform_update(serializer)

            # 5️⃣ Log successful activation
            logger.info(f"Member activated: id={instance.id} | email={instance.tenant_user.email} | phone={instance.tenant_user.phone_number}")

            # Unified audit trail
            try:
                from tenantaudit.utils import log_member_action
                log_member_action(
                    user=request.user, action="activate", member=instance, request=request,
                    metadata={
                        "member_id": instance.id,
                        "member_email": instance.tenant_user.email,
                        "performed_by_role": getattr(request.tenant_user, "role", "unknown"),
                    },
                )
            except Exception as audit_exc:
                logger.warning("Audit log failed for member activation %s: %s", instance.id, audit_exc)

            # 6️⃣ Response
            return Response({
                "success": True,
                "message": f"Client activated successfully. Login credentials sent to {instance.tenant_user.email}",
                "data": serializer.data
            }, status=status.HTTP_200_OK)

        except Exception as e:
            # 7️⃣ Log failure
            logger.exception(f"Failed to activate member id={instance.id}: {str(e)}")
            from members.services.member_activation_service import ActivationBlocked
            message = str(e) if isinstance(e, ActivationBlocked) else "Couldn't activate this client. Please try again."
            return Response({
                "success": False,
                "error": message,
                "readable": message,
            }, status=status.HTTP_400_BAD_REQUEST)
