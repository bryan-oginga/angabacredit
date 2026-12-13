import { useAuth } from '@/hooks/auth/useAuth';
import { 
  hasPermission, 
  hasRole, 
  hasAnyRole, 
  hasMinimumRole,
  canAccessRoute,
  isStaff,
  isMember
} from '@/utils/permissions';

export function usePermissions() {
  const { user } = useAuth();

  return {
    // Core permission checks
    hasPermission: (permission) => hasPermission(user, permission),
    hasRole: (role) => hasRole(user, role),
    hasAnyRole: (roles) => hasAnyRole(user, roles),
    hasMinimumRole: (minimumRole) => hasMinimumRole(user, minimumRole),
    canAccessRoute: (route) => canAccessRoute(user, route),
    
    // Member-specific permissions
    canViewMembers: () => hasPermission(user, 'members.view'),
    canAddMember: () => hasPermission(user, 'members.add'),
    canEditMember: () => hasPermission(user, 'members.change'),
    canDeleteMember: () => hasPermission(user, 'members.delete'),
    
    // Loan-specific permissions
    canViewLoans: () => hasPermission(user, 'loans.view'),
    canAddLoan: () => hasPermission(user, 'loans.add'),
    canApproveLoan: () => hasPermission(user, 'loans.approve'),
    canDisburseLoan: () => hasPermission(user, 'loans.disburse'),
    
    // Finance permissions
    canViewFinance: () => hasPermission(user, 'finance.view_repayments'),
    canExportReports: () => hasPermission(user, 'reports.export'),
    
    // Staff management
    canManageStaff: () => hasRole(user, 'business_admin'),
    canManageAdmins: () => hasRole(user, 'business_admin') && hasPermission(user, 'admins.manage'),
    
    // Role checks
    isStaff: () => isStaff(user),
    isMember: () => isMember(user),
    isBusinessAdmin: () => hasRole(user, 'business_admin')
  };
}