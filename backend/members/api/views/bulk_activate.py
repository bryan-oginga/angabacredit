"""
POST /api/v1/members/bulk-activate/   {after_id?, verify_kyc?}

Activate the clients brought in from an old system, a batch at a time: call again with the
returned next_after_id until it is null. Sends no messages. Each client must still pass the
organisation's activation rules; the ones that don't come back under "blocked". Clients staff
deactivated on purpose are left alone.
"""
import logging

from rest_framework.response import Response
from rest_framework.views import APIView

from lendpoint.common.permissions.base import HasTenantProfile, IsAuthenticated
from lendpoint.common.scoping import scoped_members
from members.models.member import Member
from members.services.member_activation_service import MemberActivationService, activation_blockers
from tenant_accounts.permissions.members import CanActivateMember

logger = logging.getLogger("members.bulk_activate")
BATCH = 25   # each activation hashes a password, so keep one request short


class BulkActivateMembersView(APIView):
    permission_classes = [IsAuthenticated, HasTenantProfile, CanActivateMember]

    def _waiting(self, request):
        qs = Member.objects.filter(is_activated=False, deactivated_at__isnull=True).exclude(legacy_position="")
        return scoped_members(qs, request.user.tenant_profile)

    def get(self, request):
        return Response({"waiting": self._waiting(request).count()})

    def post(self, request):
        after = str(request.data.get("after_id") or "0")
        batch = list(self._waiting(request).filter(pk__gt=int(after) if after.isdigit() else 0)
                     .select_related("tenant_user__user").order_by("pk")[:BATCH])
        verify = request.data.get("verify_kyc") is True and request.user.tenant_profile.has_module_perm(
            "members", "change")
        activated, blocked = 0, []
        for member in batch:
            try:
                if verify and not member.is_kyc_verified:
                    member.is_kyc_verified = True
                    if not activation_blockers(member):
                        member.save(update_fields=["is_kyc_verified"])
                MemberActivationService.activate(member)
                activated += 1
            except ValueError as exc:
                blocked.append({"id": member.pk, "name": member.full_name, "reason": str(exc)})
            except Exception:
                logger.exception("Bulk activation failed for member %s", member.pk)
                blocked.append({"id": member.pk, "name": member.full_name, "reason": "Couldn't activate this client."})
        if activated:
            try:
                from tenantaudit.activity import log_event
                log_event("member", "activate", f"Activated {activated} clients in bulk")
            except Exception:
                pass
        return Response({"activated": activated, "blocked": blocked,
                         "next_after_id": batch[-1].pk if len(batch) == BATCH else None})
