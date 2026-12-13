import { Route } from 'react-router-dom';
import UnauthorizedPage from '@/pages/common/UnauthorizedPage';
import NotFoundPage from '@/pages/common/NotFoundPage';
import SubscriptionLockedPage from '@/pages/common/SubscriptionLockedPage';
import MemberRegistrationPage from '@/pages/auth/MemberRegistrationPage';

export const commonRoutes = (
  <>
    {/* Public — outside TenantAuthLayout so a logged-in admin can open the
        link they share without being bounced to their dashboard. */}
    <Route path="/register" element={<MemberRegistrationPage />} />
    <Route path="/unauthorized" element={<UnauthorizedPage />} />
    <Route path="/subscription-locked" element={<SubscriptionLockedPage />} />
    <Route path="/404" element={<NotFoundPage />} />
    <Route path="*" element={<NotFoundPage />} />
  </>
);