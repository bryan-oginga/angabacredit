import { useState } from 'react';
import { Outlet } from 'react-router-dom';
import { AuthGuard } from '@/guards/AuthGuard';
import { RoleGuard } from '@/guards/RoleGuard';
import Sidebar from '@/components/navigation/Sidebar';
import Navbar from '@/components/navigation/Navbar';

export default function MemberDashboardLayout() {
  const [isMobileSidebarOpen, setIsMobileSidebarOpen] = useState(false);

  const toggleMobileSidebar = () => {
    setIsMobileSidebarOpen(prev => !prev);
  };

  return (
    <AuthGuard>
      <RoleGuard requiredRole="member">
        <div className="flex h-screen bg-background">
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
            <main className="relative flex-1 overflow-y-auto transition-colors bg-background">
              <Outlet />
            </main>
          </div>
        </div>
      </RoleGuard>
    </AuthGuard>
  );
}
