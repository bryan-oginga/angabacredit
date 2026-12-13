import { Route } from 'react-router-dom';
import MemberDashboardLayout from '@/layouts/MemberDashboardLayout';
import MemberDashboardPage from '@/pages/member/MemberDashboardPage';
import MemberLoansPage from '@/pages/member/MemberLoansPage';
import MemberProfilePage from '@/pages/member/MemberProfilePage';
import MemberStatementPage from '@/pages/member/MemberStatementPage';
import MemberSupport from '@/pages/member/MemberSupport';
import MemberLoanDetailPage from '@/pages/member/MemberLoanDetailPage';
import MemberLoanApplyPage from '@/pages/member/MemberLoanApplyPage';
import MemberCommissionsPage from '@/pages/member/MemberCommissionsPage';

export const memberRoutes = (
  <Route element={<MemberDashboardLayout />}>
    <Route path="/member/dashboard" element={<MemberDashboardPage />} />
    <Route path="/member/loans" element={<MemberLoansPage />} />
    <Route path="/member/apply" element={<MemberLoanApplyPage />} />
    <Route path="/member/loans/:loan_id/detail" element={<MemberLoanDetailPage />} />
    <Route path="/member/profile" element={<MemberProfilePage />} />
    <Route path="/member/statement" element={<MemberStatementPage />} />
    <Route path="/member/support" element={<MemberSupport />} />
    <Route path="/member/commissions" element={<MemberCommissionsPage />} />
  </Route>
);