/**
 * "Additional charges" for one loan (insurance, valuation, CRB check…), on top of
 * the product's processing and chattel fees. Each is a fixed amount or a % of
 * principal, and either added to what the client repays or — on products that
 * pay out net — taken off the payout. Saved as LoanApplication.extra_fees.
 */
import { Plus, Trash2 } from "lucide-react";
import { cn } from "@/lib/utils";
import { AmountInput } from "@/components/ui/amount-input";

export const EMPTY_FEE = { name: "", type: "fixed", value: "", deduct: false, for_others: false };

// Rows that are filled in enough to send (blank rows are ignored).
export const cleanFees = (fees) =>
  (fees || []).filter((f) => f.name.trim() && Number(f.value) > 0)
    .map((f) => ({ name: f.name.trim(), type: f.type, value: f.value, deduct: !!f.deduct,
                   ...(f.for_others ? { for_others: true } : {}) }));

const input = "w-full rounded-lg border border-border bg-card px-2.5 py-2 text-sm text-foreground focus:outline-none focus:ring-2 focus:ring-brand-primary/20 focus:border-brand-primary/40";

// compact — no explanatory text under the heading (Loan Calculator).
export default function ExtraFeesEditor({ fees, onChange, currencySymbol, canDeduct, compact = false }) {
  const update = (i, patch) => onChange(fees.map((f, j) => (j === i ? { ...f, ...patch } : f)));
  const remove = (i) => onChange(fees.filter((_, j) => j !== i));

  return (
    <div className="space-y-3">
      <div>
        <p className="text-sm font-semibold text-foreground">Additional charges</p>
        {!compact && (
          <p className="text-xs text-muted-foreground mt-0.5">
            {canDeduct ? "e.g. valuation. Tick “Deduct” to take it off the payout." : "e.g. valuation. The client repays it with the loan."}
          </p>
        )}
      </div>
      {fees.map((f, i) => (
        <div key={i} className="grid grid-cols-12 gap-2 items-center">
          <input className={cn(input, "col-span-12 sm:col-span-5")} placeholder="Charge name, e.g. Insurance"
                 maxLength={60} value={f.name} onChange={(e) => update(i, { name: e.target.value })} />
          <select className={cn(input, "col-span-4 sm:col-span-2")} value={f.type}
                  onChange={(e) => update(i, { type: e.target.value })} aria-label="Charge type">
            <option value="fixed">{currencySymbol}</option>
            <option value="percent">%</option>
          </select>
          <AmountInput unstyled min="0" step="0.01" className={cn(input, "col-span-5 sm:col-span-2")}
                 placeholder={f.type === "percent" ? "% of principal" : "Amount"} value={f.value}
                 onChange={(e) => update(i, { value: e.target.value })} />
          {canDeduct ? (
            <label className="col-span-2 sm:col-span-2 flex items-center gap-1.5 text-xs text-muted-foreground cursor-pointer">
              <input type="checkbox" className="accent-brand-primary" checked={!!f.deduct}
                     onChange={(e) => update(i, { deduct: e.target.checked })} />
              Deduct
            </label>
          ) : <span className="col-span-2" />}
          <button type="button" onClick={() => remove(i)} aria-label="Remove charge"
                  className="col-span-1 justify-self-end text-muted-foreground hover:text-red-600">
            <Trash2 className="h-4 w-4" />
          </button>
          {!compact && (
            <label className="col-span-12 -mt-1 flex items-center gap-1.5 text-xs text-muted-foreground cursor-pointer"
                   title="e.g. insurance or NTSA money you pass on: held as money owed, not counted as income">
              <input type="checkbox" className="accent-brand-primary" checked={!!f.for_others}
                     onChange={(e) => update(i, { for_others: e.target.checked })} />
              Collected for someone else (not income)
            </label>
          )}
        </div>
      ))}
      {fees.length < 10 && (
        <button type="button" onClick={() => onChange([...fees, { ...EMPTY_FEE }])}
                className="inline-flex items-center gap-1 text-xs font-semibold text-brand-primary hover:underline">
          <Plus className="h-3.5 w-3.5" /> Add charge
        </button>
      )}
    </div>
  );
}
