import { Navigate, Route } from 'react-router-dom';
import TenantAuthLayout from '@/layouts/TenantAuthLayout';
import LoginPage from '@/pages/auth/LoginPage';
import PasswordReset from '@/pages/auth/PasswordResetPage';

export const authRoutes = (
  <Route element={<TenantAuthLayout />}>
    <Route path="/" element={<Navigate to="/login" replace />} />
    <Route path="/login" element={<LoginPage />} />
    <Route path="/reset-password" element={<PasswordReset />} />
  </Route>
);