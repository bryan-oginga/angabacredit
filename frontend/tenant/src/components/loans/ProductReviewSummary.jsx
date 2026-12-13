import { CalendarClock, ClipboardCheck, Coins, Package, ShieldCheck } from "lucide-react";
import { cn } from "@/lib/utils";

const ICONS = { product: Package, terms: CalendarClock, fees: Coins, rules: ShieldCheck };

/**
 * The "review before saving" overview on the loan product forms: a brand
 * header with the product's name, rate and status, then the settings grouped
 * into sections of label / value rows.
 *
 * sections: [{ key: "product"|"terms"|"fees"|"rules", title, rows: [{ label, value, hint? }] }]
 */
export default function ProductReviewSummary({ name, interestRate, isActive, sections, title = "Review before saving" }) {
  return (
    <div className="overflow-hidden rounded-xl border border-brand-primary/20 bg-card shadow-sm">
      <div className="flex flex-wrap items-center justify-between gap-3 bg-brand-primary px-5 py-4 text-white">
        <div className="flex items-center gap-3 min-w-0">
          <ClipboardCheck className="h-5 w-5 shrink-0 text-brand-secondary" />
          <div className="min-w-0">
            <p className="text-[11px] font-semibold uppercase tracking-widest text-white/70">{title}</p>
            <p className="truncate text-lg font-bold">{name || "Unnamed product"}</p>
          </div>
        </div>
        <div className="flex items-center gap-3">
          <div className="text-right">
            <p className="text-[11px] uppercase tracking-wider text-white/70">Interest</p>
            <p className="text-lg font-bold text-brand-secondary">{interestRate || "—"}%</p>
          </div>
          <span className={cn(
            "rounded-full px-3 py-1 text-xs font-semibold",
            isActive ? "bg-brand-secondary text-brand-primary" : "bg-white/15 text-white",
          )}>
            {isActive ? "Active" : "Inactive"}
          </span>
        </div>
      </div>

      <div className="grid gap-px bg-border sm:grid-cols-2">
        {sections.filter((s) => s.rows.length).map((s) => {
          const Icon = ICONS[s.key] || Package;
          return (
            <div key={s.key} className="bg-card p-4">
              <p className="mb-3 flex items-center gap-2 text-xs font-bold uppercase tracking-wider text-brand-primary dark:text-brand-secondary">
                <Icon className="h-4 w-4" /> {s.title}
              </p>
              <dl className="space-y-2">
                {s.rows.map((r) => (
                  <div key={r.label} className="flex items-start justify-between gap-4 text-sm">
                    <dt className="shrink-0 text-muted-foreground">{r.label}</dt>
                    <dd className="text-right font-semibold text-foreground">
                      {r.value}
                      {r.hint && <span className="block text-[11px] font-normal text-muted-foreground">{r.hint}</span>}
                    </dd>
                  </div>
                ))}
              </dl>
            </div>
          );
        })}
      </div>
    </div>
  );
}
