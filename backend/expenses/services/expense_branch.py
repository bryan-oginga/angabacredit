"""
Which branch an expense belongs to. Every expense has one: there is no
"no branch" expense.

  1. Plans without multi_branch: the Main Branch, always.
  2. Branch-scoped staff (branch manager, loan officer, agent) with a branch:
     their own branch, whatever they picked.
  3. The branch picked on the form (an active branch).
  4. The recorder's own branch.
  5. The branch being viewed in the navbar switcher.
  6. The Main Branch.
"""
from branch.models import Branch
from branch.utils import get_or_create_main_branch
from lendpoint.common.scoping import BRANCH_SCOPED_ROLES, active_branch_id
from settings.models.tenant_features import TenantFeatures


def branch_locked(tenant_user) -> bool:
    """True when the recorder can't choose: single-branch plan, or staff tied to their own branch."""
    if not TenantFeatures.for_tenant().is_enabled("multi_branch"):
        return True
    return bool(tenant_user and tenant_user.role in BRANCH_SCOPED_ROLES and tenant_user.branch_id)


def resolve_expense_branch(request, picked=None) -> Branch:
    if not TenantFeatures.for_tenant().is_enabled("multi_branch"):
        return get_or_create_main_branch()
    tenant_user = getattr(request.user, "tenant_profile", None)
    if tenant_user is not None and tenant_user.role in BRANCH_SCOPED_ROLES and tenant_user.branch_id:
        return tenant_user.branch
    if picked is not None and picked.is_active:
        return picked
    if tenant_user is not None and tenant_user.branch_id:
        return tenant_user.branch
    viewing = active_branch_id(request)
    if viewing:
        branch = Branch.objects.filter(pk=viewing, is_active=True).first()
        if branch:
            return branch
    return get_or_create_main_branch()
