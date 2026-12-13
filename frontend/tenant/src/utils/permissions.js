import { ROLE_HIERARCHY } from '@/config/roles';
import { ROUTE_CONFIG } from '@/config/routes';

/**
 * Check if user has a specific permission
 * @param {Object} user - User object with permissions ({module: [actions]})
 * @param {String} permission - "module.action" (e.g. "loans.approve",
 *   "finance.view_repayments"); legacy "members.add_member" still works
 * @returns {Boolean}
 */
export const hasPermission = (user, permission) => {
  if (!user || !permission) return false;
  // An array means any one of them is enough (nav items, route guards).
  if (Array.isArray(permission)) return permission.some((p) => hasPermission(user, p));
  // Admins can do everything except the rights taken away from them
  // (admin_restrictions, e.g. "loans.disburse" or "admins.manage").
  if (user.role === 'business_admin') {
    const restricted = user.admin_restrictions || [];
    // "payroll.view" off takes away the whole payroll module (MODULE_WIDE_RESTRICTIONS).
    if (permission.startsWith('payroll.') && restricted.includes('payroll.view')) return false;
    return !restricted.includes(permission);
  }

  const [app, fullAction] = permission.split('.');
  if (!app || !fullAction) return false;
  const actionType = fullAction.split('_')[0]; // "add_member" -> "add"

  // Per-module grants — see PERMISSION_CATALOG in the backend's role_policy.py.
  if (user.permissions) {
    const granted = user.permissions[app] || [];
    return granted.includes(fullAction) || granted.includes(actionType);
  }

  // Session from before per-module permissions existed (no `permissions` in
  // the stored user until the next login) — legacy app × action lists.
  if (!user.allowed_actions || !user.allowed_apps) return false;
  return user.allowed_apps.includes(app) && user.allowed_actions.includes(actionType);
};

/**
 * Check if user has a specific role
 * @param {Object} user - User object with role property
 * @param {String} role - Role to check
 * @returns {Boolean}
 */
export const hasRole = (user, role) => {
  if (!user || !user.role) return false;
  return user.role === role;
};

/**
 * Check if user has any of the specified roles
 * @param {Object} user - User object with role property
 * @param {Array} roles - Array of roles to check
 * @returns {Boolean}
 */
export const hasAnyRole = (user, roles) => {
  if (!user || !user.role || !Array.isArray(roles)) return false;
  return roles.includes(user.role);
};

/**
 * Check if user has at least the minimum role level
 * @param {Object} user - User object with role property
 * @param {String} minimumRole - Minimum required role
 * @returns {Boolean}
 */
export const hasMinimumRole = (user, minimumRole) => {
  if (!user || !user.role) return false;
  const userLevel = ROLE_HIERARCHY[user.role] ?? -1;
  const minLevel = ROLE_HIERARCHY[minimumRole] ?? 0;
  return userLevel >= minLevel;
};

/**
 * Check if user can access a specific route
 * @param {Object} user - User object with role property
 * @param {String} route - Route path to check
 * @returns {Boolean}
 */
export const canAccessRoute = (user, route) => {
  if (!user) return false;
  
  const routeConfig = ROUTE_CONFIG[route];
  
  if (!routeConfig) {
    // Route not configured, allow by default
    return true;
  }
  
  // Check if route requires authentication
  if (routeConfig.requiresAuth && !user) {
    return false;
  }
  
  // Check if route has role restrictions
  if (routeConfig.allowedRoles && Array.isArray(routeConfig.allowedRoles)) {
    return routeConfig.allowedRoles.includes(user.role);
  }
  
  // No restrictions, allow access
  return true;
};

/**
 * Check if user is staff (not member/investor)
 * @param {Object} user - User object with role property
 * @returns {Boolean}
 */
export const isStaff = (user) => {
  if (!user || !user.role) return false;
  return ['business_admin', 'credit_admin', 'branch_manager', 'loan_officer', 'agent', 'auditor'].includes(user.role);
};

/**
 * Check if user is a member
 * @param {Object} user - User object with role property
 * @returns {Boolean}
 */
export const isMember = (user) => {
  if (!user || !user.role) return false;
  return user.role === 'member';
};

/**
 * Check if user is an investor
 * @param {Object} user - User object with role property
 * @returns {Boolean}
 */
export const isInvestor = (user) => {
  if (!user || !user.role) return false;
  return user.role === 'investor';
};

/**
 * Get user's permission level for display
 * @param {Object} user - User object
 * @returns {String}
 */
export const getUserPermissionLevel = (user) => {
  if (!user || !user.role) return 'No Access';
  
  const level = ROLE_HIERARCHY[user.role];
  
  if (level >= 5) return 'Full Access';
  if (level >= 4) return 'Management Access';
  if (level >= 3) return 'Staff Access';
  if (level >= 2) return 'Limited Access';
  return 'Basic Access';
};

/**
 * Check multiple permissions at once
 * @param {Object} user - User object
 * @param {Array} permissions - Array of permission strings
 * @param {Boolean} requireAll - If true, user must have ALL permissions. If false, user needs ANY permission
 * @returns {Boolean}
 */
export const hasPermissions = (user, permissions, requireAll = true) => {
  if (!user || !Array.isArray(permissions)) return false;
  
  if (requireAll) {
    // User must have ALL permissions
    return permissions.every(permission => hasPermission(user, permission));
  } else {
    // User needs at least ONE permission
    return permissions.some(permission => hasPermission(user, permission));
  }
};

/**
 * Check if user can perform an action on a specific resource
 * @param {Object} user - User object
 * @param {String} resource - Resource name (e.g., 'members', 'loans')
 * @param {String} action - Action type (e.g., 'view', 'add', 'change', 'delete')
 * @returns {Boolean}
 */
export const canPerformAction = (user, resource, action) =>
  hasPermission(user, `${resource}.${action}`);