/* Shared pieces for list pages (Loan Applications, Clients): summary cards
   that double as quick filters, and a toolbar of search + labelled filters. */
import { Check, ListFilter, PlusCircle, Search, X } from "lucide-react";
import {
  DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuLabel, DropdownMenuSeparator, DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { cn } from "@/lib/utils";

const TONES = {
  default: "text-foreground",
  brand:   "text-brand-primary dark:text-brand-secondary",
  green:   "text-emerald-600 dark:text-emerald-400",
  amber:   "text-amber-600 dark:text-amber-400",
  red:     "text-red-600 dark:text-red-400",
  muted:   "text-muted-foreground",
};

/** A summary card. With onClick it acts as a filter; `active` marks the one in use.
    `filled` gives it the solid green background. */
export function StatCard({ label, value, sub, icon: Icon, tone = "default", active = false, filled = false, onClick }) {
  const Tag = onClick ? "button" : "div";
  return (
    <Tag type={onClick ? "button" : undefined} onClick={onClick}
         className={cn(
           "group flex min-w-0 flex-col gap-2 rounded-xl border px-4 py-3.5 text-left shadow-sm transition-all",
           filled ? "bg-brand-primary" : "bg-card",
           onClick && "hover:border-brand-primary/40 hover:shadow",
           active ? "border-brand-primary ring-1 ring-brand-primary" : filled ? "border-brand-primary" : "border-border",
         )}>
      <div className="flex items-center justify-between gap-2">
        <p className={cn("truncate text-xs font-medium", filled ? "text-white/75" : "text-muted-foreground")}>{label}</p>
        {Icon && <Icon className={cn("h-4 w-4 shrink-0", filled ? "text-white/75" : TONES[tone] === TONES.default ? TONES.brand : TONES[tone])} />}
      </div>
      <p className={cn("text-2xl font-bold tabular-nums leading-none", filled ? "text-white" : TONES[tone])}>{value}</p>
      {sub && <p className={cn("truncate text-[11px]", filled ? "text-white/75" : "text-muted-foreground")}>{sub}</p>}
    </Tag>
  );
}

export function StatGrid({ children, className }) {
  return <div className={cn("grid grid-cols-2 gap-3 md:grid-cols-3 xl:grid-cols-5", className)}>{children}</div>;
}

/** Search box with a clear button. */
export function SearchField({ value, onChange, placeholder, className }) {
  return (
    <div className={cn("relative w-full sm:w-60", className)}>
      <Search className="pointer-events-none absolute left-2.5 top-1/2 h-4 w-4 -translate-y-1/2 text-muted-foreground" />
      <input type="text" value={value} placeholder={placeholder} onChange={(e) => onChange(e.target.value)}
             className="h-9 w-full rounded-lg border border-border bg-muted/40 pl-8 pr-7 text-sm text-foreground transition-colors placeholder:text-muted-foreground/80 hover:bg-muted/60 focus:border-brand-primary/40 focus:bg-card focus:outline-none focus:ring-2 focus:ring-brand-primary/15" />
      {value && (
        <button type="button" onClick={() => onChange("")} aria-label="Clear search"
                className="absolute right-2 top-1/2 -translate-y-1/2 rounded p-0.5 text-muted-foreground hover:bg-muted hover:text-foreground">
          <X className="h-3.5 w-3.5" />
        </button>
      )}
    </div>
  );
}

/** A filter button with a menu. Unset: dashed "+ Status". Set: "Status | Overdue" in green.
    The first option is the "all" one. */
export function FilterSelect({ label, value, onChange, options }) {
  const all = options[0]?.value;
  const set = value !== all;
  const current = options.find((o) => o.value === value);
  return (
    <DropdownMenu>
      <DropdownMenuTrigger asChild>
        <button type="button"
                className={cn(
                  "inline-flex h-9 items-center gap-1.5 whitespace-nowrap rounded-lg border px-3 text-sm font-medium transition-colors focus:outline-none focus-visible:ring-2 focus-visible:ring-brand-primary/20",
                  set ? "border-brand-primary/40 bg-brand-primary/5 text-foreground"
                      : "border-dashed border-border text-muted-foreground hover:border-brand-primary/40 hover:text-foreground",
                )}>
          {set ? <ListFilter className="h-3.5 w-3.5 text-brand-primary dark:text-brand-secondary" />
               : <PlusCircle className="h-3.5 w-3.5" />}
          {label}
          {set && (
            <>
              <span className="mx-0.5 h-4 w-px bg-border" />
              <span className="rounded-md bg-brand-primary px-1.5 py-0.5 text-[11px] font-semibold leading-none text-white">
                {current?.label}
              </span>
            </>
          )}
        </button>
      </DropdownMenuTrigger>
      <DropdownMenuContent align="start" className="min-w-[180px] rounded-xl p-1.5">
        <DropdownMenuLabel className="px-2 pb-1 pt-0.5 text-[10px] font-bold uppercase tracking-wider text-muted-foreground">
          {label}
        </DropdownMenuLabel>
        {options.map((o) => (
          <DropdownMenuItem key={o.value} onSelect={() => onChange(o.value)}
                            className="flex cursor-pointer items-center justify-between gap-3 rounded-lg px-2 py-1.5 text-sm focus:bg-brand-primary/5">
            <span className={cn(o.value === value && "font-semibold text-brand-primary dark:text-brand-secondary")}>{o.label}</span>
            {o.value === value && <Check className="h-3.5 w-3.5 text-brand-primary dark:text-brand-secondary" />}
          </DropdownMenuItem>
        ))}
        {set && (
          <>
            <DropdownMenuSeparator />
            <DropdownMenuItem onSelect={() => onChange(all)}
                              className="cursor-pointer justify-center rounded-lg px-2 py-1.5 text-xs font-semibold text-muted-foreground">
              Clear filter
            </DropdownMenuItem>
          </>
        )}
      </DropdownMenuContent>
    </DropdownMenu>
  );
}

/** "Reset" link, shown only while something is filtered. */
export function ClearFilters({ show, onClear }) {
  if (!show) return null;
  return (
    <button type="button" onClick={onClear}
            className="inline-flex h-9 items-center gap-1 rounded-lg px-2 text-xs font-semibold text-muted-foreground hover:bg-muted hover:text-foreground">
      Reset <X className="h-3.5 w-3.5" />
    </button>
  );
}

/** Page title with a small count badge. */
export function ListTitle({ children, count }) {
  return (
    <div className="mr-2 flex items-center gap-2">
      <h2 className="whitespace-nowrap text-lg font-bold tracking-tight text-foreground">{children}</h2>
      {count != null && (
        <span className="rounded-full bg-muted px-2 py-0.5 text-xs font-semibold tabular-nums text-muted-foreground">
          {Number(count).toLocaleString()}
        </span>
      )}
    </div>
  );
}
