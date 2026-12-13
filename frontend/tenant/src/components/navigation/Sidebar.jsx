import { useEffect, useState } from 'react';
import { Link, useLocation } from 'react-router-dom';
import { ChevronDown, ChevronRight, ExternalLink, LogOut, User, Settings, Building2 } from 'lucide-react';
import { useAuth } from '@/hooks/auth/useAuth';
import { usePermissions } from '@/hooks/permissions/usePermissions';
import { useFeatures } from '@/contexts/features/FeaturesContext';
import { useTheme } from '@/contexts/theme/ThemeContext';
import { getNavigationForRole } from '@/config/navigation';
import { ROLE_LABELS, isMemberRole, isStaffRole } from '@/config/roles';
import { cn } from '@/lib/utils';
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";

export default function Sidebar() {
  const { user, logout } = useAuth();
  const location = useLocation();
  const { hasRole, hasPermission } = usePermissions();
  const { isFeatureEnabled, label } = useFeatures();
  const { brand } = useTheme();

  const allItems = getNavigationForRole(user?.role);
  // Hide items whose feature is explicitly disabled. null = always show (no gate).
  // Children may carry their own feature_key too (e.g. Pro-only reports).
  // hide_if_feature hides an item once a feature is ON — e.g. the summary
  // Profit & Loss, replaced by the books' one when double-entry is on.
  // perm / adminOnly / roles follow the viewer's own staff permissions.
  const visible = (item) =>
    (item.feature_key == null || isFeatureEnabled(item.feature_key)) &&
    !(item.hide_if_feature && isFeatureEnabled(item.hide_if_feature)) &&
    (!item.perm || hasPermission(item.perm)) &&
    (!item.adminOnly || hasRole('business_admin')) &&
    (!item.roles || item.roles.includes(user?.role));
  const navigationItems = allItems
    .filter(visible)
    .map((item) => (item.children ? { ...item, children: item.children.filter(visible) } : item))
    .filter((item) => !item.children || item.children.length > 0);
  // Accordion: one open group at a time. undefined = not chosen yet, so the
  // current page's group is open; null = the user closed them all. Clicking an
  // open group closes it — including the one holding the current page.
  const [openGroup, setOpenGroup] = useState(undefined);
  useEffect(() => { setOpenGroup(undefined); }, [location.pathname]);

  const toggleExpand = (itemLabel, isExpanded) => {
    setOpenGroup(isExpanded ? null : itemLabel);
  };

  const isParentActive = (item) => {
    if (item.type === 'single') {
      return (
        location.pathname === item.path ||
        location.pathname.startsWith(item.path + '/')
      );
    }
    if (item.type === 'parent' && item.children) {
      return item.children.some(
        (child) =>
          location.pathname === child.path ||
          location.pathname.startsWith(child.path + '/')
      );
    }
    return false;
  };

  const matches = (path) =>
    location.pathname === path || location.pathname.startsWith(path + '/');

  // Only the most specific matching link in a group is active: on
  // /reports/arrears that's "Loan Arrears", not also "Portfolio Overview"
  // (/reports), which every report path starts with.
  const isChildActive = (childPath, siblings = []) =>
    matches(childPath) &&
    !siblings.some((s) => s.path !== childPath && s.path.length > childPath.length && matches(s.path));


  const roleLabel = ROLE_LABELS[user?.role] || user?.role || '';

  // ── Dropdown profile links vary by role ───────────────────────────────────
  // Account-level pages (Billing, Organization settings) live
  // here rather than in the main nav — the main nav is for day-to-day
  // operational pages only.
  const renderProfileMenuItems = () => {
    if (isMemberRole(user?.role)) {
      return (
        <DropdownMenuItem asChild>
          <Link to="/member/profile" className="cursor-pointer">
            <User className="mr-2 h-4 w-4" />
            <span>My Profile</span>
          </Link>
        </DropdownMenuItem>
      );
    }

    if (isStaffRole(user?.role)) {
      // Profile lives in the Navbar's top-right dropdown now, not here.
      // Billing/Organization — business_admin only; other staff
      // roles get nothing extra in this menu (just Logout, below).
      if (!hasRole('business_admin')) return null;

      return (
        <>
          <DropdownMenuItem asChild>
            <Link to="/settings" className="cursor-pointer">
              <Settings className="mr-2 h-4 w-4" />
              <span>Organization</span>
            </Link>
          </DropdownMenuItem>
        </>
      );
    }

    // Investor or unknown role — just profile link, no sensitive pages
    return (
      <DropdownMenuItem asChild>
        <Link to="/profile" className="cursor-pointer">
          <User className="mr-2 h-4 w-4" />
          <span>Profile</span>
        </Link>
      </DropdownMenuItem>
    );
  };

  return (
    // h-dvh, not h-screen: on phones 100vh runs under the browser's toolbar,
    // which hid the account menu at the bottom (Billing, Organization).
    <div className="flex h-dvh w-64 max-w-[85vw] flex-col z-10 bg-sidebar text-sidebar-foreground border-r border-sidebar-border">
      {/* ── Header ──────────────────────────────────────────────────────────── */}
      <div className="border-b border-sidebar-border p-5">
        <div className="flex items-center gap-2.5">
          {brand.logoUrl ? (
            <img
              src={brand.logoUrl}
              alt={user?.organization_name || "Organization logo"}
              className="h-8 w-8 shrink-0 rounded-md object-contain bg-white border border-sidebar-border"
            />
          ) : null}
          <div className="min-w-0">
            <span className="block text-lg font-bold truncate text-sidebar-foreground">
              {brand.logoUrl ? (user?.organization_name || 'Organization') : (user?.organization_name || (isMemberRole(user?.role) ? 'Client Portal' : 'Admin Portal'))}
            </span>
            {brand.logoUrl && user?.organization_name && (
              <span className="block text-[11px] truncate text-sidebar-foreground/60">
                {isMemberRole(user?.role) ? 'Client Portal' : 'Admin Portal'}
              </span>
            )}
          </div>
        </div>
      </div>

      {/* ── Navigation ──────────────────────────────────────────────────────── */}
      <nav className="flex-1 overflow-y-auto p-3 space-y-1">
        {navigationItems.length === 0 && (
          <p className="px-3 py-2 text-sm text-sidebar-foreground/50">
            No navigation available.
          </p>
        )}

        {navigationItems.map((item) => {
          const Icon = item.icon;
          const itemLabel = label(item.labelKey, item.label);
          const isActive = isParentActive(item);
          const isExpanded = openGroup === undefined ? isActive : openGroup === itemLabel;

          if (item.type === 'single') {
            return (
              <Link
                key={item.path}
                to={item.path}
                className={cn(
                  "flex items-center gap-3 px-3 py-2.5 text-sm font-medium transition-colors rounded-md",
                  isActive
                    ? "bg-[var(--brand-primary)] text-white border-l-4 border-[var(--brand-accent)]"
                    : "text-sidebar-foreground hover:bg-sidebar-accent hover:text-sidebar-accent-foreground"
                )}
              >
                <Icon className="h-4 w-4 shrink-0" />
                <span>{itemLabel}</span>
              </Link>
            );
          }

          if (item.type === 'external') {
            return (
              <a
                key={item.path}
                href={item.href}
                target="_blank"
                rel="noopener noreferrer"
                className="flex items-center gap-3 px-3 py-2.5 text-sm font-medium transition-colors rounded-md text-sidebar-foreground hover:bg-sidebar-accent hover:text-sidebar-accent-foreground"
              >
                <Icon className="h-4 w-4 shrink-0" />
                <span className="flex-1">{itemLabel}</span>
                <ExternalLink className="h-3.5 w-3.5 shrink-0 text-sidebar-foreground/50" />
              </a>
            );
          }

          if (item.type === 'parent') {
            return (
              <div key={item.path} className="space-y-1">
                <button
                  onClick={() => toggleExpand(itemLabel, isExpanded)}
                  className={cn(
                    "flex w-full items-center justify-between gap-3 px-3 py-2.5 text-sm font-medium transition-colors rounded-md",
                    isActive
                      ? "bg-sidebar-accent text-sidebar-accent-foreground"
                      : "text-sidebar-foreground hover:bg-sidebar-accent hover:text-sidebar-accent-foreground"
                  )}
                >
                  <div className="flex items-center gap-3">
                    <Icon className="h-4 w-4 shrink-0" />
                    <span>{itemLabel}</span>
                  </div>
                  {isExpanded
                    ? <ChevronDown className="h-4 w-4 shrink-0" />
                    : <ChevronRight className="h-4 w-4 shrink-0" />
                  }
                </button>

                {isExpanded && (
                  <div className="ml-4 space-y-1 border-l-2 border-sidebar-border pl-4">
                    {item.children.map((child) => (
                      <Link
                        key={child.path}
                        to={child.path}
                        className={cn(
                          "block px-3 py-2 text-sm font-medium transition-colors rounded-md",
                          isChildActive(child.path, item.children)
                            ? "bg-[var(--brand-primary)] text-white border-l-4 border-[var(--brand-accent)]"
                            : "text-sidebar-foreground/70 hover:bg-sidebar-accent hover:text-sidebar-accent-foreground"
                        )}
                      >
                        {child.labelPrefix
                          ? `${child.labelPrefix}${label(child.labelKey, child.label.replace(child.labelPrefix, ''))}`
                          : label(child.labelKey, child.label)}
                      </Link>
                    ))}
                  </div>
                )}
              </div>
            );
          }

          return null;
        })}
      </nav>

      {/* ── Profile / User Menu ─────────────────────────────────────────────── */}
      <div className="shrink-0 border-t border-sidebar-border p-3 pb-[max(0.75rem,env(safe-area-inset-bottom))]">
        <DropdownMenu>
          <DropdownMenuTrigger asChild>
            <button className="flex w-full items-center gap-3 rounded-lg px-3 py-2.5 text-left transition-colors hover:bg-sidebar-accent">
              {/* Organization logo + name here; the person's own name is in the menu. */}
              {brand.logoUrl ? (
                <img
                  src={brand.logoUrl}
                  alt=""
                  className="h-8 w-8 shrink-0 rounded-md object-contain bg-white border border-sidebar-border"
                />
              ) : (
                <Building2 className="h-5 w-5 shrink-0 text-brand-primary dark:text-brand-secondary" />
              )}
              <div className="flex-1 min-w-0">
                <p className="truncate text-sm font-medium text-sidebar-foreground" title={user?.organization_name}>
                  {user?.organization_name || `${user?.first_name ?? ""} ${user?.last_name ?? ""}`.trim()}
                </p>
                <p className="truncate text-xs text-sidebar-foreground/60">
                  {roleLabel}
                </p>
              </div>
              <ChevronDown className="h-4 w-4 shrink-0 text-sidebar-foreground/60" />
            </button>
          </DropdownMenuTrigger>

          <DropdownMenuContent align="end" className="w-56" side="top">
            <DropdownMenuLabel className="font-normal">
              <p className="truncate text-sm font-medium">{user?.first_name} {user?.last_name}</p>            </DropdownMenuLabel>
            <DropdownMenuSeparator />

            {renderProfileMenuItems()}

            <DropdownMenuSeparator />

            <DropdownMenuItem
              onClick={logout}
              className="cursor-pointer text-destructive focus:text-destructive"
            >
              <LogOut className="mr-2 h-4 w-4" />
              <span>Logout</span>
            </DropdownMenuItem>
          </DropdownMenuContent>
        </DropdownMenu>
      </div>
    </div>
  );
}
