import { usePermissions } from '@/hooks/permissions/usePermissions';

export function RoleGate({  role,  anyRole,   minRole,  fallback = null,   children }) {
  
  const { hasRole, hasAnyRole, hasMinimumRole } = usePermissions();

  // Check single role
  if (role && !hasRole(role)) {
    return fallback;
  }

  // Check multiple roles (OR condition)
  if (anyRole && !hasAnyRole(anyRole)) {
    return fallback;
  }

  // Check minimum role level
  if (minRole && !hasMinimumRole(minRole)) {
    return fallback;
  }

  return children;
}