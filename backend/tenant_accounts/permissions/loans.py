from tenant_accounts.permissions.base import TenantPolicyPermission


class LoanPermission(TenantPolicyPermission):
    """ViewSet-based permission — maps ViewSet actions to policy actions."""

    permission_map = {
        "list": "view",
        "retrieve": "view",
        "create": "add",
        "update": "change",
        "partial_update": "change",
        "destroy": "delete",
        "approve": "approve",
        "reject": "reject",
        "disburse": "disburse",
    }

    required_app = "loans"

    def has_permission(self, request, view):
        self.required_action = self.permission_map.get(getattr(view, "action", None))
        return super().has_permission(request, view)


class LoanChangePermission(TenantPolicyPermission):
    required_app = "loans"
    required_action = "change"


class LoanDeletePermission(TenantPolicyPermission):
    required_app = "loans"
    required_action = "delete"


class LoanApprovePermission(TenantPolicyPermission):
    required_app = "loans"
    required_action = "approve"


class LoanDisbursePermission(TenantPolicyPermission):
    required_app = "loans"
    required_action = "disburse"


class LoanRejectPermission(TenantPolicyPermission):
    required_app = "loans"
    required_action = "reject"


class LoanViewPermission(TenantPolicyPermission):
    required_app = "loans"
    required_action = "view"