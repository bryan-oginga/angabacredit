
import { Outlet, Navigate } from 'react-router-dom';
import { useAuth } from '@/hooks/auth/useAuth';

export default function TenantAuthLayout() {
  const { isAuthenticated, isMember, isStaff } = useAuth();

  // Redirect to dashboard if already authenticated
  if (isAuthenticated) {
    if (isMember) {
      return <Navigate to="/member/dashboard" replace />;
    }
    if (isStaff) {
      return <Navigate to="/dashboard" replace />;
    }
  }

  return (
    <div className="min-h-screen bg-gray-50">
      <Outlet />
    </div>
  );
}