import { useSearchParams } from "react-router-dom";
import { cn } from "@/lib/utils";

/* Tab bar for detail pages (loan, client). Each tab shows one full-width
   column of sections, so boxes never sit side by side and drift out of line
   as their content grows. The open tab lives in ?tab= so links and reloads
   land on it. */
export function useTabParam(defaultKey) {
  const [params, setParams] = useSearchParams();
  const value = params.get("tab") || defaultKey;
  const setValue = (key) => setParams((p) => {
    const next = new URLSearchParams(p);
    if (key === defaultKey) next.delete("tab"); else next.set("tab", key);
    return next;
  }, { replace: true });
  return [value, setValue];
}

export function DetailTabs({ tabs, value, onChange, className }) {
  // Underlined tabs, but loud enough to read as tabs: full-strength labels with
  // icons and a thick green bar under the open one (faint grey text alone read
  // as a heading, and new staff didn't notice the other tabs).
  return (
    <div className={cn("overflow-x-auto overflow-y-hidden border-b-2 border-border", className)}>
      <nav className="-mb-0.5 flex gap-8" role="tablist">
        {tabs.filter(Boolean).map((t) => {
          const active = t.key === value;
          const Icon = t.icon;
          return (
            <button
              key={t.key}
              type="button"
              role="tab"
              aria-selected={active}
              onClick={() => onChange(t.key)}
              className={cn(
                "inline-flex items-center gap-2 whitespace-nowrap border-b-[3px] px-1 pb-3 pt-1 text-[15px] font-semibold transition-colors",
                active
                  ? "border-brand-primary text-brand-primary dark:border-brand-secondary dark:text-brand-secondary"
                  : "border-transparent text-foreground/70 hover:border-brand-primary/30 hover:text-brand-primary",
              )}
            >
              {Icon && <Icon className="h-4 w-4" />}
              {t.label}
              {t.count != null && t.count > 0 && (
                <span className="text-xs font-bold text-muted-foreground">{t.count}</span>
              )}
            </button>
          );
        })}
      </nav>
    </div>
  );
}
