// The shareholders' portal (shareholders.<domain>): an owner's own shares,
// dividends and payments. Same look as the client portal (src/portal/).
import { useEffect, useState } from 'react';
import { Link, NavLink, Outlet, useLocation } from 'react-router-dom';
import { Dialog, DialogBackdrop, DialogPanel } from '@headlessui/react';
import { ChartPieSliceIcon, CoinsIcon, KeyIcon, ListIcon, SignOutIcon } from '@phosphor-icons/react';
import { AuthGuard } from '@/guards/AuthGuard';
import { RoleGuard } from '@/guards/RoleGuard';
import { useAuth } from '@/hooks/auth/useAuth';
import { Mark, ORG_FALLBACK, useFullSize } from '@/portal/Brand';

const PAGES = [
  ['/shareholder/dashboard', 'My shares', ChartPieSliceIcon],
  ['/shareholder/dividends', 'Dividends & payments', CoinsIcon],
  ['/shareholder/account', 'Password', KeyIcon],
];

function Sidebar() {
  const { user, logout } = useAuth();
  return (
    <div className="flex h-dvh w-64 max-w-[85vw] flex-col bg-white shadow-soft">
      <Link to="/shareholder/dashboard" className="flex h-[72px] shrink-0 items-center gap-2.5 px-5">
        <Mark className="h-8 w-8" />
        <span className="min-w-0"><span className="block text-base font-bold leading-tight tracking-tight">{user?.organization_name || ORG_FALLBACK}</span><span className="block text-[11px] text-stone-500">Shareholder portal</span></span>
      </Link>
      <nav className="flex-1 space-y-1 overflow-y-auto p-3">
        {PAGES.map(([to, label, Icon]) => (
          <NavLink key={to} to={to} className={({ isActive }) => `flex min-h-11 items-center gap-3 rounded-lg px-3 text-sm font-medium transition ${isActive ? 'bg-cp text-white' : 'text-stone-700 hover:bg-cp-soft hover:text-cp'}`}>
            <Icon className="h-5 w-5 shrink-0" /> <span className="flex-1">{label}</span>
          </NavLink>
        ))}
      </nav>
      <div className="p-3 pb-[max(0.75rem,env(safe-area-inset-bottom))]">
        <button onClick={logout} className="flex min-h-11 w-full items-center gap-3 rounded-lg px-3 text-sm font-medium text-stone-700 transition hover:bg-cp-soft hover:text-cp"><SignOutIcon className="h-5 w-5" /> Log out</button>
      </div>
    </div>
  );
}

function Portal() {
  useFullSize();
  const { user } = useAuth();
  const { pathname } = useLocation();
  const [open, setOpen] = useState(false);
  useEffect(() => { window.scrollTo(0, 0); }, [pathname]);
  const page = PAGES.find(([to]) => pathname.startsWith(to));

  return (
    <div className="client-portal min-h-dvh lg:pl-64 print:!pl-0">
      <aside className="fixed inset-y-0 left-0 z-30 hidden lg:block print:!hidden"><Sidebar /></aside>
      <Dialog open={open} onClose={setOpen} aria-label="Menu" className="client-portal relative z-50 lg:hidden">
        <DialogBackdrop transition className="fixed inset-0 bg-black/50 transition-opacity duration-200 data-[closed]:opacity-0" />
        <DialogPanel transition className="fixed inset-y-0 left-0 transition-transform duration-200 data-[closed]:-translate-x-full"><div onClick={(e) => e.target.closest('a') && setOpen(false)}><Sidebar /></div></DialogPanel>
      </Dialog>
      <header className="sticky top-0 z-20 flex h-[72px] items-center gap-3 bg-white/90 px-4 shadow-[0_1px_12px_rgba(16,24,40,.06)] backdrop-blur print:hidden sm:px-6">
        <button className="-ml-2 flex h-11 w-11 items-center justify-center rounded-lg hover:bg-stone-100 lg:hidden" aria-label="Open menu" onClick={() => setOpen(true)}><ListIcon className="h-5 w-5" /></button>
        <p className="flex-1 truncate text-sm text-stone-600">{page ? page[1] : 'My shares'}</p>
        <span className="hidden max-w-56 truncate text-sm font-semibold sm:block">{[user?.first_name, user?.last_name].filter(Boolean).join(' ')}</span>
      </header>
      <main className="mx-auto max-w-[1172px] space-y-6 p-4 sm:p-6"><Outlet /></main>
    </div>
  );
}

export default function ShareholderLayout() {
  return (
    <AuthGuard>
      <RoleGuard requiredRole="investor">
        <Portal />
      </RoleGuard>
    </AuthGuard>
  );
}
