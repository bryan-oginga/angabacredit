"""
POST /api/v1/members/<member_id>/account-manager/   {"account_manager": <staff id> | null, "include_loans": true}

Sets the staff member who looks after a client. With the organisation's
"Loan officers see only their own clients" on, that loan officer then sees
and manages this client (lendpoint.common.scoping.scope_members).

include_loans (default true): the client's open loans move to the same officer, so
their collection sheet, overdue and follow-up lists follow the client.
"""
from django.shortcuts import get_object_or_404
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from lendpoint.common.permissions.base import HasTenantProfile, IsAuthenticated
from lendpoint.common.scoping import BranchScopedQuerysetMixin
from members.models import Member
from tenant_accounts.models import TenantUser
from tenant_accounts.permissions.base import can


class MemberAccountManagerView(BranchScopedQuerysetMixin, APIView):
    permission_classes = [IsAuthenticated, HasTenantProfile, can("members", "change")]
    branch_lookup = "tenant_user__branch"
    officer_lookup = None
    agent_lookup = "registered_by"
    members_scoped = True

    def post(self, request, member_id):
        member = get_object_or_404(self.scope_to_branch(Member.objects.all()), pk=member_id)
        value = request.data.get("account_manager")
        manager = None
        if value not in (None, "", "none"):
            manager = TenantUser.objects.exclude(role="member").filter(pk=value, is_active=True).first() \
                if str(value).isdigit() else None
            if manager is None:
                return Response({"detail": "Choose an active staff member."}, status=status.HTTP_400_BAD_REQUEST)
        member.account_manager = manager
        member.save(update_fields=["account_manager"])
        moved = 0
        if manager is not None and str(request.data.get("include_loans", True)).lower() not in ("false", "0", "no"):
            from loans.models.loan_application import LoanApplication
            open_ = [*LoanApplication.ACTIVE_STATUSES, LoanApplication.LoanStatus.WRITTEN_OFF]   # recoveries too
            moved = (LoanApplication.objects.filter(applicant=member, loan_status__in=open_)
                     .exclude(assigned_officer=manager).update(assigned_officer=manager))
        try:
            from tenantaudit.activity import log_event
            log_event("member", "update", f"Account manager for {member.full_name} set to "
                                          f"{manager.full_name if manager else 'nobody'}")
        except Exception:
            pass
        return Response({"account_manager": {"id": manager.id, "full_name": manager.full_name} if manager else None,
                         "loans_moved": moved})
