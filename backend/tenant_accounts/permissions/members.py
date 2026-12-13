from tenant_accounts.permissions.base import TenantPolicyPermission


class CanViewMembers(TenantPolicyPermission):
    required_app = "members"
    required_action = "view"


class CanAddMember(TenantPolicyPermission):
    required_app = "members"
    required_action = "add"


class CanEditMember(TenantPolicyPermission):
    required_app = "members"
    required_action = "change"


class CanDeleteMember(TenantPolicyPermission):
    required_app = "members"
    required_action = "delete"


class CanActivateMember(TenantPolicyPermission):
    required_app = "members"
    required_action = "activate"


class CanDeactivateMember(TenantPolicyPermission):
    required_app = "members"
    required_action = "deactivate"


