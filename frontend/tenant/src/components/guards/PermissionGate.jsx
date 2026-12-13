import { usePermissions } from '@/hooks/permissions/usePermissions';

export function PermissionGate({ permission,fallback = null,children }) {
  
  const { hasPermission } = usePermissions();

  if (!hasPermission(permission)) {
    return fallback;
  }

  return children;
}