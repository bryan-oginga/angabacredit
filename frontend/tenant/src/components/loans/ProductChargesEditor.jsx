/**
 * Charges every loan on a product carries (LoanProduct.charges) — e.g. a
 * "Risk sharing fee" of KSh 30 a day. Each is an amount or a % of principal,
 * charged once / per installment / per day / week / month over the loan's term,
 * and recovered in the installments (spread evenly) or taken off the payout.
 * Shared by AddLoanProduct / UpdateLoanProduct. See loans.services.product_charges.
 */
import { Plus, Trash2 } from "lucide-react";
import { cn } from "@/lib/utils";
import { AmountInput } from "@/components/ui/amount-input";

export const EMPTY_CHARGE = { name: "", type: "fixed", value: "", frequency: "daily", recovery: "installment", minimum: "" };

const FREQUENCIES = [
  ["once", "Once per loan"],
  ["installment", "Per installment"],
  ["daily", "Per day"],
  ["weekly", "Per week"],
  ["monthly", "Per month"],
];

// Rows filled in enough to send (blank rows are ignored).
export const cleanCharges = (charges) =>
  (charges || []).filter((c) => c.name?.trim() && Number(c.value) > 0)
    .map((c) => ({ name: c.name.trim(), type: c.type, value: c.value, frequency: c.frequency, recovery: c.recovery,
                   ...(Number(c.minimum) > 0 ? { minimum: c.minimum } : {}),
                   ...(c.for_others ? { for_others: true } : {}) }));

const label = "block text-xs font-medium text-muted-foreground";
const input = "w-full rounded-lg border border-border bg-card px-2.5 py-2 text-sm text-foreground focus:outline-none focus:ring-2 focus:ring-brand-primary/20 focus:border-brand-primary/40";

// canDeduct: the product pays out net, so a charge can come off the payout.
export default function ProductChargesEditor({ charges, onChange, currencySymbol, canDeduct }) {
  const update = (i, patch) => onChange(charges.map((c, j) => (j === i ? { ...c, ...patch } : c)));
  const remove = (i) => onChange(charges.filter((_, j) => j !== i));

  return (
    <div className="space-y-3">
      {charges.map((c, i) => (
        <div key={i} className="rounded-xl border border-border bg-muted/30 p-3">
          <div className="mb-2 flex items-center justify-between">
            <p className="text-xs font-semibold text-muted-foreground">Charge {i + 1}</p>
            <button type="button" onClick={() => remove(i)} aria-label="Remove charge" title="Remove"
                    className="rounded p-1 text-muted-foreground hover:bg-muted hover:text-red-600">
              <Trash2 className="h-4 w-4" />
            </button>
          </div>
          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
            <label className="space-y-1 lg:col-span-2">
              <span className={label}>Name</span>
              <input className={input} placeholder="e.g. Risk sharing" maxLength={60}
                     value={c.name} onChange={(e) => update(i, { name: e.target.value })} />
            </label>
            <div className="space-y-1">
              <span className={label}>Amount</span>
              <div className="flex gap-1.5">
                <select className={cn(input, "w-[72px] shrink-0")} value={c.type} aria-label="Amount or percentage"
                        onChange={(e) => update(i, { type: e.target.value })}>
                  <option value="fixed">{currencySymbol}</option>
                  <option value="percent">%</option>
                </select>
                <AmountInput unstyled min="0" step="0.01" className={cn(input, "min-w-0")} aria-label="Amount"
                       placeholder={c.type === "percent" ? "%" : "0"} value={c.value}
                       onChange={(e) => update(i, { value: e.target.value })} />
              </div>
            </div>
            <label className="space-y-1">
              <span className={label}>How often</span>
              <select className={input} value={c.frequency} onChange={(e) => update(i, { frequency: e.target.value })}>
                {FREQUENCIES.map(([k, v]) => <option key={k} value={k}>{v}</option>)}
              </select>
            </label>
            {c.frequency !== "once" && (
              <label className="space-y-1 lg:col-span-2">
                <span className={label}>Minimum total per loan <span className="font-normal">(optional)</span></span>
                <AmountInput unstyled min="0" step="0.01" className={input} placeholder="No minimum"
                       value={c.minimum ?? ""} onChange={(e) => update(i, { minimum: e.target.value })} />
              </label>
            )}
            <div className={cn("space-y-1", c.frequency !== "once" ? "lg:col-span-2" : "lg:col-span-4")}>
              <span className={label}>How it&apos;s collected</span>
              {canDeduct ? (
                <select className={input} value={c.recovery} aria-label="How it's collected"
                        onChange={(e) => update(i, { recovery: e.target.value })}>
                  <option value="installment">In installments</option>
                  <option value="deduct">Deduct from payout</option>
                </select>
              ) : (
                <p className="rounded-lg border border-dashed border-border px-2.5 py-2 text-sm text-muted-foreground">
                  In installments <span className="text-xs">(full disbursement can&apos;t deduct from the payout)</span>
                </p>
              )}
            </div>
            <label className="flex items-start gap-2 text-sm text-foreground cursor-pointer sm:col-span-2 lg:col-span-4">
              <input type="checkbox" className="mt-0.5 accent-brand-primary" checked={!!c.for_others}
                     onChange={(e) => update(i, { for_others: e.target.checked })} />
              <span>
                Collected for someone else
                <span className="block text-xs text-muted-foreground">
                  e.g. insurance, tracking or NTSA money you pass on. It&apos;s held as money owed, not counted as your income.
                </span>
              </span>
            </label>
          </div>
        </div>
      ))}
      {charges.length < 10 && (
        <button type="button" onClick={() => onChange([...charges, { ...EMPTY_CHARGE }])}
                className="inline-flex items-center gap-1 text-sm font-semibold text-brand-primary hover:underline">
          <Plus className="h-4 w-4" /> Add charge
        </button>
      )}
    </div>
  );
}
