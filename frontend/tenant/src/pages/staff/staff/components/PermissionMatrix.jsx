import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { Switch } from "@/components/ui/switch";
import { cn } from "@/lib/utils";
import {
  Users, CreditCard, Package, Wallet, ClipboardList, ReceiptText, BookOpen, BarChart3, Target, Brain, FolderOpen, ShieldCheck, Lock, RotateCcw, ShieldPlus, ShieldOff, Crown, KeyRound, Scale, UsersRound,
} from "lucide-react";

const MODULE_ICONS = {
  members: Users, loans: CreditCard, loan_products: Package, finance: Wallet,
  collection_sheets: ClipboardList, groups: UsersRound, expenses: ReceiptText, accounting: BookOpen, reconciliation: Scale,
  reports: BarChart3, targets: Target, insights: Brain, documents: FolderOpen,
  tenantaudit: ShieldCheck,
};

// Within a module, "view…" is what every other action builds on — you
// can't approve a loan you can't open — so ticking any other action ticks
// view too, and unticking view clears the module.
const baseAction = (module) =>
  module.actions.find((a) => a.key === "view")?.key ?? null;

/**
 * Per-module permission editor for a staff member.
 *
 * value    — { [moduleKey]: [actionKey, ...] }
 * options  — GET staff/permission-options/ ({ modules, admin_only, role_defaults })
 * role     — the role being assigned (drives "Reset to role default")
 * isFeatureEnabled — hides modules the tenant's plan doesn't include
 * adminRestrictions — business_admin only: ["loans.disburse", …] rights switched off
 * canEditAdminRights — false shows them read-only with adminRightsNote
 */
export default function PermissionMatrix({
  value, onChange, options, role, isFeatureEnabled,
  adminRestrictions, onAdminRestrictionsChange, canEditAdminRights = false, adminRightsNote,
}) {
  const modules = (options?.modules || []).filter(
    (m) => !m.feature || !isFeatureEnabled || isFeatureEnabled(m.feature),
  );

  if (role === "business_admin") {
    const rights = (options?.admin_rights || []).filter(
      (r) => !r.feature || !isFeatureEnabled || isFeatureEnabled(r.feature),
    );
    const denied = new Set(adminRestrictions || []);
    const toggleRight = (key, allowed) => {
      const next = new Set(denied);
      if (allowed) next.delete(key); else next.add(key);
      onAdminRestrictionsChange?.(rights.map((r) => r.key).filter((k) => next.has(k)));
    };
    return (
      <div className="space-y-4">
        <div className="flex items-start gap-3 rounded-xl border border-brand-primary/20 bg-brand-primary/5 p-4">
          <Crown className="shrink-0 h-5 w-5 text-brand-primary dark:text-brand-secondary" />
          <div>
            <p className="text-sm font-semibold text-foreground">Business admins have full access</p>
            <p className="mt-0.5 text-sm text-muted-foreground">
              Every area is allowed, including staff, branches, settings, integrations and billing,
              except the admin rights switched off below.
            </p>
          </div>
        </div>

        {rights.length > 0 && (
          <div className="rounded-xl border border-border bg-card">
            <div className="flex items-center gap-2 px-4 py-3 border-b border-border">
              <ShieldCheck className="h-4 w-4 text-brand-primary dark:text-brand-secondary" />
              <p className="text-sm font-semibold text-foreground">Admin rights</p>
              <span className="ml-auto text-xs tabular-nums text-muted-foreground">
                {rights.length - rights.filter((r) => denied.has(r.key)).length} of {rights.length} allowed
              </span>
            </div>
            <div className="divide-y divide-border">
              {rights.map((r) => {
                const allowed = !denied.has(r.key);
                return (
                  <label
                    key={r.key}
                    className={cn("flex items-start gap-3 px-4 py-3", canEditAdminRights ? "cursor-pointer" : "cursor-not-allowed opacity-80")}
                  >
                    <div className="min-w-0 flex-1">
                      <p className="text-sm font-medium text-foreground">{r.label}</p>
                      <p className="mt-0.5 text-xs text-muted-foreground">{r.description}</p>
                    </div>
                    <span className={cn("mt-0.5 text-xs font-semibold", allowed ? "text-brand-primary dark:text-brand-secondary" : "text-muted-foreground")}>
                      {allowed ? "Allowed" : "Off"}
                    </span>
                    <Switch
                      checked={allowed}
                      disabled={!canEditAdminRights}
                      onCheckedChange={(v) => toggleRight(r.key, v)}
                      aria-label={r.label}
                    />
                  </label>
                );
              })}
            </div>
            {!canEditAdminRights && adminRightsNote && (
              <p className="flex items-center gap-2 border-t border-border px-4 py-2.5 text-xs text-muted-foreground">
                <Lock className="h-3.5 w-3.5 shrink-0" />{adminRightsNote}
              </p>
            )}
          </div>
        )}
      </div>
    );
  }

  const granted = (key) => value?.[key] || [];
  const setModule = (key, actions) => {
    const next = { ...(value || {}) };
    if (actions.length) next[key] = actions;
    else delete next[key];
    onChange(next);
  };

  const toggleAction = (module, actionKey) => {
    const current = granted(module.key);
    const base = baseAction(module);
    if (current.includes(actionKey)) {
      setModule(module.key, actionKey === base ? [] : current.filter((a) => a !== actionKey));
    } else {
      const next = new Set([...current, actionKey]);
      if (base) next.add(base);
      setModule(module.key, module.actions.map((a) => a.key).filter((a) => next.has(a)));
    }
  };

  const toggleModule = (module, on) =>
    setModule(module.key, on ? module.actions.map((a) => a.key) : []);

  const resetToRole = () => onChange({ ...(options?.role_defaults?.[role] || {}) });
  const grantAll = () =>
    onChange(Object.fromEntries(modules.map((m) => [m.key, m.actions.map((a) => a.key)])));
  const clearAll = () => onChange({});

  const totalActions = modules.reduce((n, m) => n + m.actions.length, 0);
  const grantedActions = modules.reduce((n, m) => n + granted(m.key).length, 0);
  const grantedModules = modules.filter((m) => granted(m.key).length).length;

  return (
    <div className="relative space-y-4">
      {/* Summary + bulk actions */}
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-brand-primary/20 bg-card px-4 py-3">
        <div className="flex items-center gap-3">
          <KeyRound className="h-4 w-4 text-brand-primary" />
          <div>
            <p className="text-sm font-semibold text-foreground">
              {grantedModules} of {modules.length} areas
            </p>
            <p className="text-xs text-muted-foreground">
              {grantedActions} of {totalActions} actions allowed
            </p>
          </div>
        </div>
        <div className="flex flex-wrap gap-1.5">
          <Button type="button" variant="ghost" size="sm" className="h-8 gap-1.5 text-xs" onClick={resetToRole} disabled={!role}>
            <RotateCcw className="h-3.5 w-3.5" /> Role default
          </Button>
          <Button type="button" variant="ghost" size="sm" className="h-8 gap-1.5 text-xs" onClick={grantAll}>
            <ShieldPlus className="h-3.5 w-3.5" /> Allow all
          </Button>
          <Button type="button" variant="ghost" size="sm" className="h-8 gap-1.5 text-xs" onClick={clearAll}>
            <ShieldOff className="h-3.5 w-3.5" /> Clear
          </Button>
        </div>
      </div>

      {/* One card per module */}
      <div className="grid gap-3">
        {modules.map((module) => {
          const Icon = MODULE_ICONS[module.key] || KeyRound;
          const current = granted(module.key);
          const all = current.length === module.actions.length;
          const some = current.length > 0;
          return (
            <div
              key={module.key}
              className={cn(
                "relative rounded-xl border transition-colors",
                some ? "border-brand-primary/30 bg-card" : "border-border bg-card",
              )}
            >
              <div className="flex items-start gap-3 px-4 py-3">
                <Icon
                  className={cn(
                    "mt-0.5 h-[18px] w-[18px] shrink-0",
                    some ? "text-brand-primary dark:text-brand-secondary" : "text-muted-foreground/70",
                  )}
                />
                <div className="min-w-0 flex-1">
                  <div className="flex items-center gap-2">
                    <p className="text-sm font-semibold text-foreground">{module.label}</p>
                    <span
                      className={cn(
                        "inline-flex items-center gap-1.5 whitespace-nowrap rounded-full px-2 py-0.5 text-[11px] font-medium tabular-nums ring-1 ring-inset",
                        all ? "bg-brand-primary/10 text-brand-primary ring-brand-primary/25 dark:bg-brand-primary/30 dark:text-white"
                          : some ? "bg-amber-50 text-amber-800 ring-amber-200 dark:bg-amber-500/10 dark:text-amber-300 dark:ring-amber-500/30"
                          : "bg-transparent text-muted-foreground ring-border",
                      )}
                    >
                      <span
                        className={cn(
                          "h-1.5 w-1.5 rounded-full",
                          all ? "bg-brand-primary dark:bg-brand-secondary" : some ? "bg-amber-400" : "bg-muted-foreground/40",
                        )}
                      />
                      {all ? "Full access" : some ? `${current.length} of ${module.actions.length}` : "No access"}
                    </span>
                  </div>
                  <p className="mt-0.5 text-xs text-muted-foreground">{module.description}</p>
                </div>
                <Switch
                  className="data-[state=checked]:bg-brand-primary"
                  checked={all}
                  onCheckedChange={(on) => toggleModule(module, on)}
                  aria-label={`Full access to ${module.label}`}
                />
              </div>

              <div className="grid grid-cols-1 gap-1.5 border-t border-border/60 px-4 py-3 sm:grid-cols-2 lg:grid-cols-3">
                {module.actions.map((action) => {
                  const checked = current.includes(action.key);
                  return (
                    <label
                      key={action.key}
                      className={cn(
                        "flex cursor-pointer items-center gap-2 rounded-lg px-2.5 py-1.5 text-sm transition-colors",
                        checked ? "bg-brand-primary/10 font-medium text-brand-primary" : "text-muted-foreground hover:bg-brand-primary/5",
                      )}
                    >
                      <Checkbox
                        className="border-brand-primary/40 data-[state=checked]:border-brand-primary data-[state=checked]:bg-brand-primary data-[state=checked]:text-white"
                        checked={checked}
                        onCheckedChange={() => toggleAction(module, action.key)}
                      />
                      {action.label}
                    </label>
                  );
                })}
              </div>
            </div>
          );
        })}
      </div>

      {/* Areas that can't be delegated */}
      {options?.admin_only?.length > 0 && (
        <div className="rounded-xl border border-dashed border-border px-4 py-3">
          <p className="flex items-center gap-1.5 text-xs font-semibold text-foreground">
            <Lock className="h-3.5 w-3.5 text-muted-foreground" />
            Business admins only
          </p>
          <p className="mt-1 text-xs text-muted-foreground">
            Anyone who could manage these could grant themselves everything else, so they stay with the Business Admin role:
          </p>
          <div className="mt-2 flex flex-wrap gap-1.5">
            {options.admin_only.map((area) => (
              <span key={area} className="rounded-md bg-muted px-2 py-0.5 text-xs text-muted-foreground">
                {area}
              </span>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}
