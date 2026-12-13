from tenant_accounts.permissions.base import TenantPolicyPermission

class CanviewTransactions(TenantPolicyPermission):
    required_action = 'view'
    required_app = 'finance'


class CanDeleteTransactions(TenantPolicyPermission):
    required_action = 'delete'
    required_app = 'finance'