"""
POST /api/v1/members/<member_id>/do-not-lend/   {"on": true, "reason": "..."}  |  {"on": false}

Blacklist: a client marked Do not lend can't be given a new loan from any channel
(staff, website API, client portal, USSD). The record, loans, payments and notes stay.
Turning it on needs a reason; both changes go to the client's activity log.
"""
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from lendpoint.common.permissions.base import HasTenantProfile, IsAuthenticated
from lendpoint.common.scoping import BranchScopedQuerysetMixin
from members.models import Member
from tenant_accounts.permissions.base import can


def do_not_lend_payload(member):
    return {
        "do_not_lend": member.do_not_lend,
        "do_not_lend_reason": member.do_not_lend_reason,
        "do_not_lend_on": member.do_not_lend_on,
        "do_not_lend_by": member.do_not_lend_by,
    }


class MemberDoNotLendView(BranchScopedQuerysetMixin, APIView):
    permission_classes = [IsAuthenticated, HasTenantProfile, can("members", "change")]
    branch_lookup = "tenant_user__branch"
    officer_lookup = None
    agent_lookup = "registered_by"
    members_scoped = True

    def post(self, request, member_id):
        member = get_object_or_404(self.scope_to_branch(Member.objects.all()), pk=member_id)
        on = str(request.data.get("on", "")).lower() in ("1", "true", "yes", "on")
        reason = (request.data.get("reason") or "").strip()[:300]
        tenant_user = getattr(request.user, "tenant_profile", None)
        by = getattr(tenant_user, "full_name", "") or getattr(request.user, "email", "")

        if on:
            if not reason:
                return Response({"detail": "Give a reason. It is shown to staff who try to lend."},
                                status=status.HTTP_400_BAD_REQUEST)
            member.do_not_lend, member.do_not_lend_reason = True, reason
            member.do_not_lend_on, member.do_not_lend_by = timezone.now(), by
        else:
            member.do_not_lend, member.do_not_lend_reason = False, ""
            member.do_not_lend_on, member.do_not_lend_by = None, ""
        member.save(update_fields=["do_not_lend", "do_not_lend_reason", "do_not_lend_on", "do_not_lend_by"])

        try:
            from tenantaudit.activity import log_event
            log_event("member", "update", f"{member.full_name} marked Do not lend: {reason}" if on
                      else f"Do not lend removed for {member.full_name}")
        except Exception:
            pass
        return Response(do_not_lend_payload(member))
