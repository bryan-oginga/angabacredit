import { useEffect, useState } from 'react';
import { Outlet, useLocation } from 'react-router-dom';
import { AuthGuard } from '@/guards/AuthGuard';
import { RoleGuard } from '@/guards/RoleGuard';
import Sidebar from '@/components/navigation/Sidebar';
import Navbar from '@/components/navigation/Navbar';
import { RouteErrorBoundary } from '@/components/RouteErrorBoundary';
import PendingApprovalNotice from '@/components/approvals/PendingApprovalNotice';
import { SmsAllowanceBanner } from '@/components/sms/SmsAllowance';
import { useBranchFilter } from '@/contexts/branchFilter/BranchFilterContext';

export default function StaffDashboardLayout() {
  const [isMobileSidebarOpen, setIsMobileSidebarOpen] = useState(false);
  const location = useLocation();
  const { activeBranchId } = useBranchFilter();

  // Close the mobile menu once a link in it is followed.
  useEffect(() => { setIsMobileSidebarOpen(false); }, [location.pathname]);

  const toggleMobileSidebar = () => {
    setIsMobileSidebarOpen(prev => !prev);
  };

  return (
    <AuthGuard>
      <RoleGuard allowedRoles={['business_admin', 'credit_admin', 'branch_manager', 'loan_officer', 'agent', 'auditor']}>
        <div className="flex h-dvh bg-background">
          <PendingApprovalNotice />
          {/* Desktop Sidebar - Always Visible */}
          <div className="hidden md:block">
            <Sidebar />
          </div>

          {/* Mobile Sidebar - Toggle */}
          {isMobileSidebarOpen && (
            <>
              {/* Backdrop */}
              <div
                className="fixed inset-0 z-40 bg-black/50 md:hidden"
                onClick={toggleMobileSidebar}
              />
              {/* Sidebar */}
              <div className="fixed inset-y-0 left-0 z-50 md:hidden">
                <Sidebar />
              </div>
            </>
          )}

          <div className="flex-1 flex flex-col overflow-hidden">
            <Navbar onMenuClick={toggleMobileSidebar} />
            <SmsAllowanceBanner />
            <main className="relative flex-1 overflow-y-auto transition-colors bg-background">
              {/* Keyed on the branch switcher too: pages fetch once on mount,
                  so remounting is what makes a branch switch actually refetch. */}
              <RouteErrorBoundary key={`${location.pathname}|${activeBranchId ?? 'none'}`}>
                <Outlet />
              </RouteErrorBoundary>
            </main>
          </div>
        </div>
      </RoleGuard>
    </AuthGuard>
  );
}
