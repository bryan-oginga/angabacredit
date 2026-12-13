/**
 * Loan classification bands for the CBK reports: name, days in arrears it starts
 * at, minimum provision %, and whether it counts as non-performing.
 * Defaults to CBK Prudential Guideline CBK/PG/04; each lender can match the
 * return they actually file. A band runs until the next one starts.
 */
import { Plus, RotateCcw, Trash2 } from "lucide-react";
import { cn } from "@/lib/utils";

const cell = "w-full rounded-md border border-border bg-card px-2 py-1.5 text-xs text-foreground focus:outline-none focus:ring-2 focus:ring-brand-primary/25";

export function sameBands(a, b) {
  const norm = (x) => (x || []).map((r) => [String(r.label).trim(), Number(r.from_days), Number(r.provision_pct), !!r.non_performing]);
  return JSON.stringify(norm(a)) === JSON.stringify(norm(b));
}

export default function LoanClassificationEditor({ value, onChange, defaults }) {
  const rows = value?.length ? value : defaults || [];
  const isDefault = sameBands(rows, defaults);

  const update = (i, patch) => onChange(rows.map((r, j) => (j === i ? { ...r, ...patch } : r)));
  const remove = (i) => rows.length > 2 && onChange(rows.filter((_, j) => j !== i));
  const add = () => {
    const last = rows[rows.length - 1];
    onChange([...rows, { label: "", from_days: Number(last?.from_days || 0) + 30, provision_pct: "100", non_performing: true }]);
  };
  const toDays = (i) => `${Number(rows[i + 1].from_days) - 1}`;

  return (
    <div className="p-3.5 bg-muted rounded-xl border border-border space-y-3">
      <div className="flex items-start justify-between gap-3">
        <div>
          <p className="text-sm font-semibold text-foreground">Loan Classification &amp; Provisioning</p>
          <p className="text-xs text-muted-foreground mt-0.5">
            Used by the CBK reports and the System Audit Report. Starts as CBK Prudential Guideline CBK/PG/04;
            change it to match the return you file.
          </p>
        </div>
        {!isDefault && (
          <button type="button" onClick={() => onChange(defaults)}
                  className="shrink-0 inline-flex items-center gap-1 text-[11px] font-semibold text-brand-primary hover:underline">
            <RotateCcw className="h-3 w-3" /> CBK default
          </button>
        )}
      </div>

      <div className="overflow-x-auto rounded-lg border border-border">
        <table className="w-full text-xs">
          <thead className="bg-brand-primary text-white">
            <tr>
              <th className="px-2 py-2 text-left font-semibold">Class</th>
              <th className="px-2 py-2 text-left font-semibold w-36">Days in arrears</th>
              <th className="px-2 py-2 text-left font-semibold w-24">Provision %</th>
              <th className="px-2 py-2 text-center font-semibold w-16">NPL</th>
              <th className="w-8" />
            </tr>
          </thead>
          <tbody className="bg-card">
            {rows.map((r, i) => (
              <tr key={i} className="border-t border-border">
                <td className="px-2 py-1.5">
                  <input className={cell} value={r.label} maxLength={40} placeholder="e.g. Watch"
                         onChange={(e) => update(i, { label: e.target.value })} />
                </td>
                <td className="px-2 py-1.5">
                  <div className="flex items-center gap-1.5">
                    <input type="number" min="0" className={cn(cell, "w-16")} value={r.from_days} disabled={i === 0}
                           onChange={(e) => update(i, { from_days: e.target.value.replace(/\D/g, "") })} />
                    <span className="text-muted-foreground whitespace-nowrap">{i + 1 < rows.length ? `to ${toDays(i)}` : "and over"}</span>
                  </div>
                </td>
                <td className="px-2 py-1.5">
                  <input type="number" min="0" max="100" step="0.01" className={cell} value={r.provision_pct}
                         onChange={(e) => update(i, { provision_pct: e.target.value })} />
                </td>
                <td className="px-2 py-1.5 text-center">
                  <input type="checkbox" className="accent-brand-primary" checked={!!r.non_performing}
                         aria-label="Counts as non-performing" onChange={(e) => update(i, { non_performing: e.target.checked })} />
                </td>
                <td className="px-1 py-1.5">
                  {rows.length > 2 && i > 0 && (
                    <button type="button" onClick={() => remove(i)} aria-label="Remove class"
                            className="text-muted-foreground hover:text-red-600"><Trash2 className="h-3.5 w-3.5" /></button>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {rows.length < 10 && (
        <button type="button" onClick={add}
                className="inline-flex items-center gap-1 text-xs font-semibold text-brand-primary hover:underline">
          <Plus className="h-3.5 w-3.5" /> Add class
        </button>
      )}
      <p className="text-[11px] text-muted-foreground">
        NPL = counts towards non-performing loans and the NPL ratio. Provisions are worked out on gross balances.
      </p>
    </div>
  );
}
