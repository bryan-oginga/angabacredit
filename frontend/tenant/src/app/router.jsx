import { Routes } from 'react-router-dom';
import { authRoutes } from '@/routes/auth.routes';
import { staffRoutes } from '@/routes/staff.routes';
import { memberRoutes } from '@/routes/member.routes';
import { shareholderRoutes } from '@/routes/shareholder.routes';
import { commonRoutes } from '@/routes/common.routes';

export function AppRouter() {
  return (
    <Routes>
      {authRoutes}
      {staffRoutes}
      {memberRoutes}
      {shareholderRoutes}
      {commonRoutes}
    </Routes>
  );
}