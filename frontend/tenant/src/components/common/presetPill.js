import { cn } from "@/lib/utils";

/**
 * Class names for a date-preset pill (Today / This Week / This Month …).
 * One look for every filter bar: unselected pills are outlined white chips
 * that tint brand-green on hover; the selected one is solid brand green.
 */
export function presetPillClass(active, extra) {
  return cn(
    "shrink-0 whitespace-nowrap rounded-full border px-3.5 py-1.5 text-xs font-semibold transition-colors",
    "focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-primary/30",
    active
      ? "border-brand-primary bg-brand-primary text-white shadow-sm"
      : "border-border bg-card text-foreground/70 shadow-[0_1px_2px_rgba(0,0,0,0.04)] hover:border-brand-primary/40 hover:bg-brand-primary/5 hover:text-brand-primary dark:hover:text-brand-secondary",
    extra,
  );
}
