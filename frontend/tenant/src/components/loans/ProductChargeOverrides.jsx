/**
 * The loan product's own charges (LoanProduct.charges — e.g. Insurance KSh 1,000
 * per day, Risk sharing fee) in the Adjust Rates panel, so the officer can set a
 * different figure for this loan or waive one (0) for this client.
 *
 * values: { [charge name]: "" | number-string } — "" keeps the product's figure.
 * Sent as extra_fees entries {source: "product", name, value, override: true};
 * loans.services.product_charges applies them by name. The figure is per period
 * (per day / installment…), in the product's unit, and a product minimum no
 * longer applies once it's changed.
 */
import { AmountInput } from "@/components/ui/amount-input";
import { cn } from "@/lib/utils";

const PER = { once: "once", installment: "per installment", daily: "per day", weekly: "per week", monthly: "per month" };

export const chargeOverrideFees = (charges, values) =>
  (charges || []).filter((c) => values?.[c.name] !== undefined && values[c.name] !== "")
    .map((c) => ({ source: "product", name: c.name, type: c.type, value: String(values[c.name]), override: true }));

// Back from a saved quote / loan's extra_fees → the editor's values.
export const chargeOverrideValues = (fees) =>
  Object.fromEntries((fees || []).filter((f) => f.source === "product" && f.override).map((f) => [f.name, String(f.value)]));

const input = "w-full rounded-lg border border-border bg-card px-2.5 py-2 text-sm text-foreground focus:outline-none focus:ring-2 focus:ring-brand-primary/20 focus:border-brand-primary/40";

export const describeCharge = (c, currencySymbol) => {
  const v = c.type === "percent" ? `${Number(c.value)}% of principal` : `${currencySymbol} ${Number(c.value).toLocaleString()}`;
  return `${v} ${PER[c.frequency] || ""}`.trim() + (Number(c.minimum) > 0 ? `, at least ${currencySymbol} ${Number(c.minimum).toLocaleString()}` : "");
};

export default function ProductChargeOverrides({ charges, values, onChange, currencySymbol, compact = false }) {
  if (!charges?.length) return null;
  const set = (name, v) => onChange({ ...values, [name]: v });

  return (
    <div className="space-y-3">
      <div>
        <p className="text-sm font-semibold text-foreground">Product charges</p>
        {!compact && (
        <p className="text-xs text-muted-foreground mt-0.5">
          Change a figure for this loan, or waive it. Empty keeps the product figure.
        </p>
        )}
      </div>
      <div className="rounded-lg border border-border divide-y divide-border">
        {charges.map((c) => {
          const v = values?.[c.name] ?? "";
          const changed = v !== "";
          const waived = changed && Number(v) === 0;
          const per = PER[c.frequency] || "";
          return (
            <div key={c.name} className="flex flex-wrap items-center gap-x-4 gap-y-2 px-3 py-3">
              <div className="flex-1 min-w-[10rem]">
                <div className="flex items-center gap-2">
                  <p className={cn("text-sm font-medium truncate", waived && "text-muted-foreground")}>{c.name}</p>
                  {waived && (
                    <span className="rounded-full border border-border px-1.5 py-px text-[10px] font-semibold capitalize tracking-wide text-muted-foreground">
                      Waived
                    </span>
                  )}
                </div>
                <p className="text-xs text-muted-foreground mt-0.5">
                  {describeCharge(c, currencySymbol)}{c.recovery === "deduct" ? " · deducted from payout" : ""}
                </p>
              </div>
              <div className="flex items-center gap-2">
                <div className="relative w-32">
                  <AmountInput unstyled min="0" step="0.01"
                         className={cn(input, "pr-12", changed && "border-brand-primary")}
                         placeholder={String(Number(c.value))} value={v}
                         onChange={(e) => set(c.name, e.target.value)}
                         aria-label={`${c.name} for this loan${per ? ` (${per})` : ""}`} />
                  <span className="absolute right-2.5 top-1/2 -translate-y-1/2 text-xs text-muted-foreground pointer-events-none">
                    {c.type === "percent" ? "%" : currencySymbol}
                  </span>
                </div>
                <div className="w-12 text-right">
                  {changed ? (
                    <button type="button" onClick={() => set(c.name, "")}
                            className="text-xs font-semibold text-muted-foreground hover:text-red-600">
                      Reset
                    </button>
                  ) : (
                    <button type="button" onClick={() => set(c.name, "0")}
                            className="text-xs font-semibold text-brand-primary hover:underline">
                      Waive
                    </button>
                  )}
                </div>
              </div>
            </div>
          );
        })}
      </div>
    </div>
  );
}
