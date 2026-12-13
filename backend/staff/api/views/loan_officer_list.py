from rest_framework import generics
from rest_framework.response import Response
from rest_framework.exceptions import PermissionDenied

from tenant_accounts.models.tenant_user import TenantUser
from staff.api.serializers.loan_officer_serializer import LoanOfficerOptionSerializer
from lendpoint.common.permissions.base import IsAuthenticated, HasTenantProfile, requires_feature
from lendpoint.common.scoping import active_branch_id, branch_q, scope_to_branch


class LoanOfficerListView(generics.ListAPIView):
    """
    GET /api/v1/staff/loan-officers/

    Populates the 'assign officer' dropdown — any active staff member (a loan
    can be assigned to anyone on staff). business_admin sees everyone; branch_manager sees only officers in their own branch
    (when 'multi_branch' is enabled — otherwise there's only one implicit
    branch and they see all of them). loan_officer/other roles can't list
    their peers — they're the assignee, not the assigner.

    ?scope=staff lists every active staff member instead (any role but
    member) — for the client's account manager, which can be anyone on staff.
    """
    serializer_class = LoanOfficerOptionSerializer
    permission_classes = [IsAuthenticated, HasTenantProfile, requires_feature("officer_assignment")]

    def get_queryset(self):
        tenant_user = self.request.tenant_user

        if tenant_user.role not in ("business_admin", "credit_admin", "branch_manager"):
            raise PermissionDenied("Only admins, credit admins and branch managers can list loan officers.")

        # Loans can be assigned to any staff member, so both lists are every active staffer.
        qs = (TenantUser.objects.filter(is_active=True).exclude(role="member")
              .select_related("branch").order_by("first_name", "last_name"))
        qs = scope_to_branch(qs, tenant_user, branch_lookup="branch", officer_lookup=None)
        # Admin viewing one branch (navbar switcher): only that branch's officers.
        branch_id = active_branch_id(self.request)
        return qs.filter(branch_q("branch", branch_id)) if branch_id else qs
