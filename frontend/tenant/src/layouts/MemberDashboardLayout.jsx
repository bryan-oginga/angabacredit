// The client portal's logged-in screens: sidebar and top bar, as in the
// Coffers Credit portal (src/portal/).
import { useCallback, useEffect, useState } from 'react';
import { Link, NavLink, Outlet, useLocation } from 'react-router-dom';
import { Dialog, DialogBackdrop, DialogPanel, Menu as Dropdown, MenuButton, MenuItem, MenuItems } from '@headlessui/react';
import {
  CaretDownIcon, CardholderIcon, CoinsIcon, HandshakeIcon, HeadsetIcon, ListIcon, ScrollIcon,
  SignOutIcon, SquaresFourIcon, UserCircleIcon, UserIcon,
} from '@phosphor-icons/react';
import { AuthGuard } from '@/guards/AuthGuard';
import { RoleGuard } from '@/guards/RoleGuard';
import { useAuth } from '@/hooks/auth/useAuth';
import { useFeatures } from '@/contexts/features/FeaturesContext';
import { useCurrency } from '@/hooks/useCurrency';
import MemberPortalService from '@/services/api/MemberPortalService';
import { Mark, ORG_FALLBACK, useFullSize } from '@/portal/Brand';
import { Circle } from '@/portal/ui';

const PAGES = [
  ['/member/dashboard', 'Dashboard', SquaresFourIcon, null],
  ['/member/loans', 'My loans', CardholderIcon, 'loans'],
  ['/member/apply', 'Apply for a loan', CoinsIcon, 'loans'],
  ['/member/statement', 'Statement', ScrollIcon, null],
  ['/member/commissions', 'Commissions', HandshakeIcon, 'client_commissions'],
  ['/member/support', 'Support', HeadsetIcon, null],
  ['/member/profile', 'My profile', UserCircleIcon, null],
];

function usePages() {
  const { isFeatureEnabled } = useFeatures();
  return PAGES.filter(([, , , feature]) => !feature || isFeatureEnabled(feature));
}

const fullName = (user) => [user?.first_name, user?.last_name].filter(Boolean).join(' ') || 'My account';

function UserMenu() {
  const { user, logout } = useAuth();
  const item = 'flex min-h-11 w-full items-center gap-3 rounded-lg px-3 text-sm font-medium data-[focus]:bg-cp-soft data-[focus]:text-cp';
  return (
    <Dropdown>
      <MenuButton aria-label={`Account menu for ${fullName(user)}`} className="group flex min-h-11 items-center gap-2.5 rounded-full p-0.5 hover:bg-stone-100 focus:outline-none focus-visible:ring-2 focus-visible:ring-cp data-[open]:bg-stone-100 sm:pr-3">
        {user?.profile_picture
          ? <img src={user.profile_picture} alt="" className="h-10 w-10 rounded-full object-cover" />
          : <Circle icon={UserIcon} />}
        <span className="hidden max-w-48 truncate text-sm font-semibold sm:block">{fullName(user)}</span>
        <CaretDownIcon weight="bold" className="hidden h-3.5 w-3.5 text-stone-500 transition group-data-[open]:rotate-180 sm:block" />
      </MenuButton>
      <MenuItems transition modal={false} anchor={{ to: 'bottom end', gap: 8, padding: 12 }} className="client-portal z-50 w-64 rounded-xl border border-stone-200 bg-white p-1.5 shadow-pop outline-none transition duration-150 data-[closed]:opacity-0">
        <div className="mb-1.5 border-b border-stone-200 px-3 pb-3 pt-2"><p className="truncate text-sm font-bold">{fullName(user)}</p><p className="mt-0.5 truncate text-xs text-stone-600">{user?.email}</p></div>
        <MenuItem><Link to="/member/profile" className={item}><UserCircleIcon className="h-5 w-5" /> My profile</Link></MenuItem>
        <MenuItem><button onClick={logout} className={item}><SignOutIcon className="h-5 w-5" /> Log out</button></MenuItem>
      </MenuItems>
    </Dropdown>
  );
}

// The loan limit, top right: what the client can borrow up to.
function Limit() {
  const { fmt } = useCurrency();
  const [limit, setLimit] = useState(0);
  const { pathname } = useLocation();
  const load = useCallback(() => MemberPortalService.getDashboard().then((d) => setLimit(Number(d.loan_limit) || 0)).catch(() => {}), []);
  useEffect(() => { load(); }, [load, pathname]);
  if (!(limit > 0)) return null;
  return (
    <Link to="/member/apply" className="shrink-0 rounded-lg px-2 py-1 leading-tight hover:bg-stone-100 focus:outline-none focus-visible:ring-2 focus-visible:ring-cp">
      <span className="block text-[11px] text-stone-500">Loan limit</span><b className="block whitespace-nowrap text-sm tabular-nums">{fmt(limit, { minimumFractionDigits: 0, maximumFractionDigits: 0 })}</b>
    </Link>
  );
}

function Sidebar() {
  const { user, logout } = useAuth();
  const pages = usePages();
  return (
    <div className="flex h-dvh w-64 max-w-[85vw] flex-col bg-white shadow-soft">
      <Link to="/member/dashboard" className="flex h-[72px] shrink-0 items-center gap-2.5 px-5">
        <Mark className="h-8 w-8" />
        <span className="min-w-0"><span className="block text-base font-bold leading-tight tracking-tight">{user?.organization_name || ORG_FALLBACK}</span><span className="block text-[11px] text-stone-500">Client portal</span></span>
      </Link>
      <nav className="flex-1 space-y-1 overflow-y-auto p-3">
        {pages.map(([to, label, Icon]) => (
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

function Breadcrumbs({ pathname }) {
  const pages = usePages();
  const page = pages.find(([to]) => to !== '/member/dashboard' && pathname.startsWith(to));
  if (!page) return <p className="flex-1 truncate text-sm text-stone-600">Dashboard</p>;
  const inside = pathname.replace(/\/$/, '') !== page[0];
  return (
    <nav aria-label="Breadcrumbs" className="flex min-w-0 flex-1 items-center gap-1.5 text-sm text-stone-600">
      <Link to="/member/dashboard" className="hidden hover:text-cp sm:inline">Home</Link><span className="hidden text-stone-400 sm:inline">/</span>
      {inside
        ? <><Link to={page[0]} className="truncate hover:text-cp">{page[1]}</Link><span className="text-stone-400 max-sm:hidden">/</span><span className="truncate max-sm:hidden">Details</span></>
        : <span className="truncate">{page[1]}</span>}
    </nav>
  );
}

function Portal() {
  useFullSize();
  const { pathname } = useLocation();
  const [open, setOpen] = useState(false);
  useEffect(() => { window.scrollTo(0, 0); }, [pathname]);

  return (
    <div className="client-portal min-h-dvh lg:pl-64 print:!pl-0">
      <aside className="fixed inset-y-0 left-0 z-30 hidden lg:block print:!hidden"><Sidebar /></aside>
      <Dialog open={open} onClose={setOpen} aria-label="Menu" className="client-portal relative z-50 lg:hidden">
        <DialogBackdrop transition className="fixed inset-0 bg-black/50 transition-opacity duration-200 data-[closed]:opacity-0" />
        {/* A tap on any link closes it, even the link to this page. */}
        <DialogPanel transition className="fixed inset-y-0 left-0 transition-transform duration-200 data-[closed]:-translate-x-full"><div onClick={(e) => e.target.closest('a') && setOpen(false)}><Sidebar /></div></DialogPanel>
      </Dialog>

      <header className="sticky top-0 z-20 flex h-[72px] items-center gap-3 bg-white/90 px-4 shadow-[0_1px_12px_rgba(16,24,40,.06)] backdrop-blur print:hidden sm:px-6">
        <button className="-ml-2 flex h-11 w-11 items-center justify-center rounded-lg hover:bg-stone-100 lg:hidden" aria-label="Open menu" onClick={() => setOpen(true)}><ListIcon className="h-5 w-5" /></button>
        <Breadcrumbs pathname={pathname} />
        <div className="flex items-center gap-1 sm:gap-3"><Limit /><UserMenu /></div>
      </header>
      <main className="mx-auto max-w-[1172px] space-y-6 p-4 sm:p-6"><Outlet /></main>
    </div>
  );
}

export default function MemberDashboardLayout() {
  return (
    <AuthGuard>
      <RoleGuard requiredRole="member">
        <Portal />
      </RoleGuard>
    </AuthGuard>
  );
}
