import { Navigate } from 'react-router-dom';
import { useAuth } from '@/hooks/auth/useAuth';
import { usePermissions } from '@/hooks/permissions/usePermissions';

export function RoleGuard({ 
  children, 
  allowedRoles = [], 
  requiredRole = null,
  fallbackPath = '/unauthorized' 
}) {
  const { user, loading } = useAuth();
  const { hasRole, hasAnyRole } = usePermissions();

  if (loading) {
    return (
      <div className="flex items-center justify-center min-h-screen">
        <div className="animate-spin rounded-full h-12 w-12 border-b-2 border-blue-600"></div>
      </div>
    );
  }

  // Check required single role
  if (requiredRole && !hasRole(requiredRole)) {
    return <Navigate to={fallbackPath} replace />;
  }

  // Check allowed multiple roles
  if (allowedRoles.length > 0 && !hasAnyRole(allowedRoles)) {
    return <Navigate to={fallbackPath} replace />;
  }

  return children;
}