from tenant_accounts.permissions.base import TenantPolicyPermission


class ExpensePermission(TenantPolicyPermission):
    """Method-based policy gate for a single expense (retrieve/update/delete)."""

    required_app = "expenses"

    permission_map = {
        "GET": "view",
        "PATCH": "change",
        "PUT": "change",
        "DELETE": "delete",
    }

    def has_permission(self, request, view):
        self.required_action = self.permission_map.get(request.method, "view")
        return super().has_permission(request, view)
