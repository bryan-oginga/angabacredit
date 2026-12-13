import { useState } from 'react';
import { useLocation, Link, useNavigate } from 'react-router-dom';
import { useAuth } from '@/hooks/auth/useAuth';
import { useTheme } from '@/contexts/theme/ThemeContext';
import { useBranchFilter } from '@/contexts/branchFilter/BranchFilterContext';
import { ALL_BRANCHES } from '@/services/storage/branchFilter';
import { useNotifications } from '@/hooks/useNotifications';
import { Bell, Menu, LogOut, Moon, Sun, Building2, ChevronDown, User, Check, X, Settings, User as UserIcon} from 'lucide-react';
import { Button } from '@/components/ui/button';
import { Badge } from '@/components/ui/badge';
import { cn } from '@/lib/utils';
import { Avatar, AvatarFallback, AvatarImage } from "@/components/ui/avatar";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";

// Lets business_admin narrow loan/member/report lists to one branch at a
// time. Purely a view filter — backend already lets admin see everything
// regardless of this; it only adds ?branch_id= to requests.
function BranchSwitcher() {
  const { branches, activeBranchId, setActiveBranchId, canSwitch, loading } = useBranchFilter();

  if (!canSwitch || loading || branches.length === 0) return null;

  return (
    <DropdownMenu>
      <DropdownMenuTrigger asChild>
        <Button
          variant="outline"
          size="sm"
          className="gap-1.5 text-xs font-medium border-border text-foreground"
        >
          <Building2 className="h-3.5 w-3.5" />
          {activeBranchId && activeBranchId !== ALL_BRANCHES
            ? branches.find((b) => String(b.id) === String(activeBranchId))?.name || "Branch"
            : "All Branches"}
        </Button>
      </DropdownMenuTrigger>
      <DropdownMenuContent align="end" className="w-56">
        <DropdownMenuLabel>Viewing branch</DropdownMenuLabel>
        <DropdownMenuSeparator />
        {branches.map((b) => (
          <DropdownMenuItem key={b.id} onClick={() => setActiveBranchId(b.id)} className="cursor-pointer justify-between">
            <span>{b.name}</span>
            {b.is_main && <span className="text-[10px] uppercase tracking-wide text-muted-foreground">Main</span>}
          </DropdownMenuItem>
        ))}
        <DropdownMenuSeparator />
        <DropdownMenuItem onClick={() => setActiveBranchId(ALL_BRANCHES)} className="cursor-pointer">
          All Branches
        </DropdownMenuItem>
      </DropdownMenuContent>
    </DropdownMenu>
  );
}

// Map routes to readable titles
const routeTitles = {
  '/': 'Dashboard',
  '/dashboard': 'Dashboard',
  '/members': 'Clients',
  '/members/add': 'Add Client',
  '/staff': 'Staff Management',
  '/staff/add': 'Add Staff',
  '/loan-products': 'Loan Products',
  '/loan-products/add': 'Add Loan Product',
  '/loan-applications': 'Loan Applications',
  '/loan-applications/add': 'New Loan Application',
  '/loans': 'Active Loans',
  '/repayments': 'Repayments',
  '/accounting': 'Accounting',
  '/accounting/books': 'Books',
  '/accounting/books/accounts': 'Chart of Accounts',
  '/accounting/books/manual-journal': 'New Journal Entry',
  '/accounting/books/income-statement': 'Profit & Loss',
  '/accounting/books/cash-flow': 'Cash Flow Statement',
  '/accounting/books/banking': 'Cash & Bank Accounts',
  '/finance': 'Finance',
  '/finance/all-transactions': 'Money In & Out',
  '/finance/client-ledger': 'Client Ledger',
  '/finance/loan-ledger': 'Loan Ledger',
  '/reports/profit-and-loss': 'Profit & Loss (Summary)',
  '/reports/collections': 'Collections Report',
  '/audit/audit-logs': 'Request Log',
  '/reports': 'Reports',
  '/settings': 'Organization',
  '/profile': 'Profile',
  '/audit-trail': 'Audit Trail',
};

const timeAgo = (isoString) => {
  const diffMs = Date.now() - new Date(isoString).getTime();
  const mins = Math.floor(diffMs / 60000);
  if (mins < 1) return "just now";
  if (mins < 60) return `${mins}m ago`;
  const hours = Math.floor(mins / 60);
  if (hours < 24) return `${hours}h ago`;
  return `${Math.floor(hours / 24)}d ago`;
};

// Integration pages sit under Organization Settings → API Integrations, so
// their trail runs through there instead of the bare /integrations path.
const INTEGRATION_PAGES = {
  'mpesa-config': ['M-Pesa', 'payments'],
  'bank-config': ['Bank', 'payments'],
  kopokopo: ['Kopo Kopo', 'payments'],
  crb: ['Credit bureaus', 'credit'],
  'sms-config': ['SMS gateway', 'channels'],
  'ussd-config': ['USSD', 'channels'],
  api: ['API & Webhooks', 'developers'],
};

const getIntegrationBreadcrumbs = (paths) => {
  const [label, section] = INTEGRATION_PAGES[paths[1]] || [];
  const crumbs = [
    { label: 'Home', path: '/' },
    { label: 'Organization', path: '/settings' },
    { label: 'Integrations', path: `/settings?tab=integrations&section=${section || 'payments'}` },
  ];
  if (label) {
    crumbs.push({ label, path: `/integrations/${paths[1]}`, isLast: paths.length === 2 });
    if (paths.length > 2) crumbs.push({ label: 'Add', path: `/integrations/${paths.slice(1).join('/')}`, isLast: true });
  }
  return crumbs;
};

// Every URL segment becomes a crumb, but not every prefix is a page:
// /members/3898 or /finance alone would 404. Prefixes that have a sensible
// page get pointed there; the rest render as plain text, not links.
const ID = '([^/]+)';
const CRUMB_LINKS = [
  [new RegExp(`^/members/${ID}$`), (m) => `/members/${m[1]}/detail`],
  [new RegExp(`^/members/${ID}/loans/${ID}$`), (m) => `/loan-applications/${m[2]}`],
  [new RegExp(`^/staff/${ID}$`), (m) => `/staff/${m[1]}/detail`],
  [/^\/loans$/, () => '/loan-applications'],
  [/^\/payroll\/runs$/, () => '/payroll'],
  [/^\/reports\/pack$/, () => '/reports'],
  [/^\/billing\/invoices$/, () => '/billing'],
  [/^\/accounting\/books\/ledger$/, () => '/accounting/books/accounts'],
];
const NOT_A_PAGE = [
  /^\/(finance|accounting|accounting\/books|audit|insights|receipts)$/,
  /^\/members\/[^/]+\/loans$/,
  /^\/loan-products\/[^/]+$/,
];
const crumbLink = (path) => {
  for (const [re, to] of CRUMB_LINKS) {
    const m = path.match(re);
    if (m) return to(m);
  }
  return NOT_A_PAGE.some((re) => re.test(path)) ? null : path;
};

// Generate breadcrumbs from pathname
const getBreadcrumbs = (pathname, isMember) => {
  const paths = pathname.split('/').filter(Boolean);
  if (!isMember && paths[0] === 'integrations') return getIntegrationBreadcrumbs(paths);
  // Client portal pages all sit under /member, which isn't a page itself —
  // Home is their dashboard and "member" gets no crumb of its own.
  const breadcrumbs = [{ label: 'Home', path: isMember ? '/member/dashboard' : '/' }];

  let currentPath = '';
  paths.forEach((segment, index) => {
    currentPath += `/${segment}`;
    if (isMember && currentPath === '/member') return;
    const title = routeTitles[currentPath] || segment.replace(/-/g, ' ');
    breadcrumbs.push({
      label: title.charAt(0).toUpperCase() + title.slice(1),
      path: currentPath,
      to: isMember ? currentPath : crumbLink(currentPath),
      isLast: index === paths.length - 1,
    });
  });

  return breadcrumbs;
};

export default function DashboardNavbar({ onMenuClick }) {
  const { user, logout, isMember } = useAuth();
  const { isDarkMode, toggleDarkMode } = useTheme();
  const location = useLocation();
  const navigate = useNavigate();
  const breadcrumbs = getBreadcrumbs(location.pathname, isMember);

  const { unreadCount, notifications, fetchList, markRead, markAllRead, dismissAll } = useNotifications();
  const [notifOpen, setNotifOpen] = useState(false);

  const handleNotifOpenChange = (open) => {
    setNotifOpen(open);
    if (open) fetchList();
  };

  const handleNotificationClick = (n) => {
    if (!n.is_read) markRead(n.id);
    setNotifOpen(false);
    if (n.data?.url) navigate(n.data.url);
  };

  return (
    <header className="sticky top-0 z-40 flex h-16 items-center gap-2 sm:gap-4 px-3 sm:px-6 transition-colors bg-card border-b border-border shadow-brand">
      {/* Mobile Menu Button */}
      <Button
        variant="ghost"
        size="icon"
        className="md:hidden shrink-0 text-foreground hover:bg-accent"
        onClick={onMenuClick}
        aria-label="Open menu"
      >
        <Menu className="h-5 w-5" />
      </Button>

      {/* Breadcrumbs & Title */}
      <div className="flex-1 min-w-0">
        <nav className="flex items-center gap-1.5 text-sm min-w-0">
          {breadcrumbs.map((crumb) => (
            <div key={crumb.path} className={cn("items-center gap-1.5 min-w-0", crumb.isLast ? "flex" : "hidden sm:flex")}>
              {crumb.isLast ? (
                <span className="truncate text-muted-foreground">{crumb.label}</span>
              ) : (
                <>
                  {crumb.to === null ? (
                    <span className="text-muted-foreground">{crumb.label}</span>
                  ) : (
                    <Link
                      to={crumb.to ?? crumb.path}
                      className="transition-colors text-muted-foreground hover:text-[var(--brand-primary)]"
                    >
                      {crumb.label}
                    </Link>
                  )}
                  <span className="text-muted-foreground/60">/</span>
                </>
              )}
            </div>
          ))}
        </nav>
      </div>

      {/* Right Side Actions */}
      <div className="flex shrink-0 items-center gap-1 sm:gap-3">
        {/* Branch Switcher — business_admin only, on multi_branch plans */}
        <BranchSwitcher />

        {/* Dark Mode Toggle */}
        <Button
          variant="ghost"
          size="icon"
          onClick={toggleDarkMode}
          className="hidden sm:inline-flex transition-colors text-foreground hover:bg-accent"
          title={isDarkMode ? "Switch to Light Mode" : "Switch to Dark Mode"}
        >
          {isDarkMode ? <Sun className="h-5 w-5" /> : <Moon className="h-5 w-5" />}
        </Button>

        {/* Notifications */}
        <DropdownMenu open={notifOpen} onOpenChange={handleNotifOpenChange}>
          <DropdownMenuTrigger asChild>
            <Button
              variant="ghost"
              size="icon"
              className="relative transition-colors text-foreground hover:bg-accent"
            >
              <Bell className="h-5 w-5" />
              {unreadCount > 0 && (
                <Badge className="absolute -right-1 -top-1 h-5 w-5 rounded-full p-0 flex items-center justify-center bg-[var(--brand-primary)] text-white text-xs">
                  {unreadCount > 9 ? "9+" : unreadCount}
                </Badge>
              )}
            </Button>
          </DropdownMenuTrigger>
          <DropdownMenuContent align="end" className="w-80">
            <div className="flex items-center justify-between px-2 py-1.5">
              <DropdownMenuLabel className="p-0">Notifications</DropdownMenuLabel>
              {notifications.length > 0 && (
                <div className="flex items-center gap-1">
                  <button
                    onClick={(e) => { e.stopPropagation(); markAllRead(); }}
                    className="flex items-center gap-1 text-[11px] text-muted-foreground hover:text-foreground"
                    title="Mark all as read"
                  >
                    <Check className="h-3 w-3" /> Read all
                  </button>
                  <span className="text-muted-foreground/40">·</span>
                  <button
                    onClick={(e) => { e.stopPropagation(); dismissAll(); }}
                    className="flex items-center gap-1 text-[11px] text-muted-foreground hover:text-foreground"
                    title="Clear all"
                  >
                    <X className="h-3 w-3" /> Clear
                  </button>
                </div>
              )}
            </div>
            <DropdownMenuSeparator />

            <div className="max-h-80 overflow-y-auto">
              {notifications.length === 0 ? (
                <div className="py-6 text-center text-sm text-muted-foreground">
                  No new notifications
                </div>
              ) : (
                notifications.slice(0, 8).map((n) => (
                  <button
                    key={n.id}
                    onClick={() => handleNotificationClick(n)}
                    className={`w-full text-left px-3 py-2.5 border-b border-border/40 last:border-0 hover:bg-accent transition-colors ${!n.is_read ? "bg-[var(--brand-primary)]/5" : ""}`}
                  >
                    <div className="flex items-start gap-2">
                      {!n.is_read && (
                        <span className="mt-1.5 h-1.5 w-1.5 rounded-full bg-[var(--brand-primary)] shrink-0" />
                      )}
                      <div className={`flex-1 min-w-0 ${n.is_read ? "pl-3.5" : ""}`}>
                        <p className="text-xs font-semibold text-foreground truncate">{n.title}</p>
                        <p className="text-xs text-muted-foreground line-clamp-2 mt-0.5">{n.message}</p>
                        <p className="text-[10px] text-muted-foreground/70 mt-1">{timeAgo(n.created_at)}</p>
                      </div>
                    </div>
                  </button>
                ))
              )}
            </div>
          </DropdownMenuContent>
        </DropdownMenu>

        {/* User Menu */}
        <DropdownMenu>
          <DropdownMenuTrigger asChild>
            <button className="flex items-center gap-2 rounded-lg px-1.5 sm:px-2 py-1.5 transition-colors hover:bg-accent" aria-label="Account menu">
              <Avatar className="h-7 w-7">
                <AvatarImage src={user?.profile_picture} />
                <AvatarFallback className="bg-[var(--brand-primary)] text-white text-xs font-semibold">
                  <UserIcon className="h-4 w-4" />
                </AvatarFallback>
              </Avatar>
              <div className="hidden lg:block text-left">
                <p className="text-xs font-medium text-foreground">
                  {user?.first_name} {user?.last_name}
                </p>
                <p className="text-[10px] capitalize text-muted-foreground">
                  {user?.role?.replace('_', ' ')}
                </p>
              </div>
              <ChevronDown className="hidden lg:block h-4 w-4 text-muted-foreground" />
            </button>
          </DropdownMenuTrigger>
          <DropdownMenuContent align="end" className="w-56">
            <DropdownMenuLabel className="font-normal">
              <p className="truncate text-sm font-medium">{user?.first_name} {user?.last_name}</p>
              <p className="truncate text-xs capitalize text-muted-foreground">{user?.role?.replace('_', ' ')}</p>
            </DropdownMenuLabel>
            <DropdownMenuSeparator />
            <DropdownMenuItem asChild>
              <Link to={isMember ? "/member/profile" : "/profile"} className="cursor-pointer">
                <User className="mr-2 h-4 w-4" />
                <span>Profile</span>
              </Link>
            </DropdownMenuItem>
            {/* Account pages are also in the sidebar's bottom menu; here too so
                they're one tap away on a phone. */}
            {user?.role === 'business_admin' && (<>
              <DropdownMenuItem asChild>
                <Link to="/settings" className="cursor-pointer">
                  <Settings className="mr-2 h-4 w-4" />
                  <span>Organization</span>
                </Link>
              </DropdownMenuItem>
              {/* No Billing link: Angaba is on a contract, not in-app LendPoint billing. */}
            </>)}
            <DropdownMenuItem onClick={toggleDarkMode} className="cursor-pointer sm:hidden">
              {isDarkMode ? <Sun className="mr-2 h-4 w-4" /> : <Moon className="mr-2 h-4 w-4" />}
              <span>{isDarkMode ? 'Light mode' : 'Dark mode'}</span>
            </DropdownMenuItem>
            <DropdownMenuSeparator />
            <DropdownMenuItem onClick={logout} className="cursor-pointer text-destructive focus:text-destructive">
              <LogOut className="mr-2 h-4 w-4" />
              <span>Logout</span>
            </DropdownMenuItem>
          </DropdownMenuContent>
        </DropdownMenu>

        {/* Logout Button */}
        <Button
          variant="ghost"
          size="icon"
          onClick={logout}
          className="hidden sm:inline-flex transition-colors text-foreground hover:text-destructive hover:bg-accent"
          title="Logout"
        >
          <LogOut className="h-5 w-5" />
        </Button>
      </div>
    </header>
  );
}
