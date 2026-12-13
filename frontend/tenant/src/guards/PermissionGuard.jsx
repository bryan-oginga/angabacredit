import { Navigate } from 'react-router-dom';
import { usePermissions } from '@/hooks/permissions/usePermissions';
import { useAuth } from '@/hooks/auth/useAuth';

export function PermissionGuard({ 
  children, 
  permission,
  fallbackPath = '/unauthorized' 
}) {
  const { loading } = useAuth();
  const { hasPermission } = usePermissions();

  if (loading) {
    return (
      <div className="flex items-center justify-center min-h-screen">
        <div className="animate-spin rounded-full h-12 w-12 border-b-2 border-blue-600"></div>
      </div>
    );
  }

  if (!hasPermission(permission)) {
    return <Navigate to={fallbackPath} replace />;
  }

  return children;
}