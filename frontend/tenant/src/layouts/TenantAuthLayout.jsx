
import { Outlet, Navigate } from 'react-router-dom';
import { useAuth } from '@/hooks/auth/useAuth';
import { homePath } from '@/config/roles';

export default function TenantAuthLayout() {
  const { isAuthenticated, isMember, isStaff, isShareholder, user } = useAuth();

  // Redirect to dashboard if already authenticated
  if (isAuthenticated && (isMember || isStaff || isShareholder)) {
    return <Navigate to={homePath(user?.role)} replace />;
  }

  return (
    <div className="min-h-screen bg-gray-50">
      <Outlet />
    </div>
  );
}