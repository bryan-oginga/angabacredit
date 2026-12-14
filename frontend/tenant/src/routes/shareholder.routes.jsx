import { Navigate, Route } from 'react-router-dom';
import ShareholderLayout from '@/layouts/ShareholderLayout';
import {
  ShareholderAccountPage, ShareholderDashboardPage, ShareholderDividendsPage,
} from '@/pages/shareholder/ShareholderPages';

// shareholders.<domain>: an owner's own shares and dividends (role "investor").
export const shareholderRoutes = (
  <Route element={<ShareholderLayout />}>
    <Route path="/shareholder" element={<Navigate to="/shareholder/dashboard" replace />} />
    <Route path="/shareholder/dashboard" element={<ShareholderDashboardPage />} />
    <Route path="/shareholder/dividends" element={<ShareholderDividendsPage />} />
    <Route path="/shareholder/account" element={<ShareholderAccountPage />} />
  </Route>
);
