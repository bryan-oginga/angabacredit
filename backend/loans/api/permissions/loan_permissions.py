from rest_framework.permissions import BasePermission

from settings.models.tenant_features import TenantFeatures


class CanApproveLoan(BasePermission):

    def has_permission(self, request, view):
        tenant_user = request.user.tenant_profile
        return request.user.has_perm("loans.approve_loanapplication")


class CanDisburseLoan(BasePermission):

    def has_permission(self, request, view):
        tenant_user = request.user.tenant_profile
        return tenant_user.role == "business_admin"


def _in_branch(loan_branch_id, staff_branch_id):
    """Same rule as lendpoint.common.scoping.branch_q: a loan with no branch belongs to Main."""
    if loan_branch_id == staff_branch_id:
        return True
    if loan_branch_id is None and staff_branch_id:
        from branch.models import Branch
        from branch.utils import MAIN_BRANCH_CODE
        return Branch.objects.filter(pk=staff_branch_id, code=MAIN_BRANCH_CODE).exists()
    return False


class CanViewLoan(BasePermission):

    def has_object_permission(self, request, view, loan):
        tenant_user = request.user.tenant_profile

        if tenant_user.role in ("business_admin", "credit_admin"):
            return True

        tf = TenantFeatures.for_tenant()
        multi_branch_on = tf.is_enabled("multi_branch")
        officer_assignment_on = tf.is_enabled("officer_assignment")

        if tenant_user.role == "branch_manager":
            if not multi_branch_on:
                return True  # no branches on this plan — nothing to scope by
            return _in_branch(loan.branch_id, tenant_user.branch_id)

        if tenant_user.role == "loan_officer":
            if multi_branch_on and not _in_branch(loan.branch_id, tenant_user.branch_id):
                return False
            if officer_assignment_on and loan.assigned_officer_id != tenant_user.id:
                from lendpoint.common.scoping import officers_see_branch_loans
                # Same rule as scoping.officer_q: an unassigned loan of a client they manage.
                manages = (loan.assigned_officer_id is None
                           and loan.applicant.account_manager_id == tenant_user.id)
                if not manages and not officers_see_branch_loans():
                    return False
            return True

        # member/auditor/investor — only their own loan.
        return loan.applicant.tenant_user_id == tenant_user.id