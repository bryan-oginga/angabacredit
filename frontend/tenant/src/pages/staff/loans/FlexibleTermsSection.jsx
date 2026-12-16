/**
 * pages/staff/loans/FlexibleTermsSection.jsx
 *
 * "Flexible terms" for the loan product forms (Add/UpdateLoanProduct):
 * interest method, rate period, repayment cycle, term and rounding, with a
 * live schedule preview from the backend's terms engine. "Standard terms"
 * keeps each form's original duration/frequency controls exactly as they were.
 */
import { useEffect, useState } from "react";
import LoanService from "@/services/api/LoanService";
import { useLocalization } from "@/contexts/localization/LocalizationContext";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { AlertCircle, ChevronDown, Loader2 } from "lucide-react";
import { cn } from "@/lib/utils";
import { fmtMoney } from "@/pages/staff/reports/ReportUI";
import { AmountInput } from "@/components/ui/amount-input";

export const FLEX_DEFAULTS = {
  enabled: false,
  repayment_cycle: "monthly",
  term_unit: "months",
  term: "3",
  interest_method: "reducing_equal_installment",
  interest_rate_period: "month",
  installment_rounding: "0",
  min_term: "", max_term: "", min_interest_rate: "", max_interest_rate: "",
  other_cycles: [],
};

const CYCLES = [
  ["daily", "Daily"], ["weekly", "Weekly"], ["biweekly", "Every 2 weeks"], ["monthly", "Monthly (same date)"],
  ["bimonthly", "Every 2 months"], ["quarterly", "Quarterly"], ["lump_sum", "Lump sum at the end"],
];
const TERM_UNITS = [["days", "Days"], ["weeks", "Weeks"], ["months", "Months"], ["years", "Years"]];
const METHODS = [
  ["reducing_equal_installment", "Reducing balance — equal installments", "Same payment every time; interest on what's still owed (bank-style)."],
  ["reducing_equal_principal", "Reducing balance — equal principal", "Same principal each time; payments shrink as interest falls."],
  ["flat", "Flat", "Interest on the original amount for the whole term."],
  ["interest_only", "Interest only", "Interest each period; all principal with the last payment."],
  ["default", "Organisation default", "Follows Settings → interest calculation method."],
];
const RATE_PERIODS = [["month", "per month"], ["week", "per week"], ["day", "per day"], ["year", "per year"], ["loan", "for the whole loan"]];
const ROUNDING = [["0", "No rounding"], ["1", "Nearest 1"], ["10", "Nearest 10"], ["100", "Nearest 100"]];

/** Form state from a saved product (edit form). */
export function flexFromProduct(p) {
  if (!p?.repayment_cycle) return { ...FLEX_DEFAULTS };
  return {
    enabled: true,
    repayment_cycle: p.repayment_cycle,
    term_unit: p.term_unit || "months",
    term: String(p.loan_duration || ""),
    interest_method: p.interest_method || "default",
    interest_rate_period: p.interest_rate_period || "loan",
    installment_rounding: String(Number(p.installment_rounding || 0)),
    min_term: p.min_term ?? "", max_term: p.max_term ?? "",
    min_interest_rate: p.min_interest_rate ?? "", max_interest_rate: p.max_interest_rate ?? "",
    other_cycles: p.other_cycles || [],
  };
}

/** Fields to send with the product. Standard mode resets them to the original rules. */
export function flexPayload(flex) {
  if (!flex.enabled) {
    return { repayment_cycle: "", term_unit: "", interest_rate_period: "loan", installment_rounding: "0", other_cycles: [] };
  }
  return {
    repayment_cycle: flex.repayment_cycle,
    // Cycles a loan may use instead (chosen per loan on the application).
    other_cycles: (flex.other_cycles || []).filter((c) => c !== flex.repayment_cycle),
    term_unit: flex.term_unit,
    loan_duration: flex.term,
    interest_method: flex.interest_method,
    interest_rate_period: flex.interest_rate_period,
    installment_rounding: flex.installment_rounding,
    // Blank limit = no limit (null), so officers can't go outside a set range.
    min_term: flex.min_term === "" ? null : flex.min_term,
    max_term: flex.max_term === "" ? null : flex.max_term,
    min_interest_rate: flex.min_interest_rate === "" ? null : flex.min_interest_rate,
    max_interest_rate: flex.max_interest_rate === "" ? null : flex.max_interest_rate,
    loan_type: flex.repayment_cycle === "lump_sum" ? "bullet" : "installment",
    duration_unit: "days",
  };
}

export function TermsModeSwitch({ flex, setFlex }) {
  return (
    <div className="grid grid-cols-2 gap-3">
      {[
        [false, "Standard terms", "Rate for the whole loan; repayments every 7, 14 or 30 days."],
        [true, "Flexible terms", "Rate per month/week/day/year, any cycle (daily to quarterly), any term."],
      ].map(([value, title, desc]) => (
        <button
          key={title} type="button" onClick={() => setFlex((f) => ({ ...f, enabled: value }))}
          className={cn("text-left rounded-xl border-2 p-3.5 transition-all",
            flex.enabled === value ? "border-brand-primary bg-brand-primary/5" : "border-border bg-card")}
        >
          <span className="text-sm font-bold text-foreground">{title}</span>
          <p className="text-xs text-muted-foreground mt-1">{desc}</p>
        </button>
      ))}
    </div>
  );
}

const selectCls = "h-9 w-full rounded-md border border-input bg-background px-2 text-sm";

export function FlexibleTermsSection({ flex, setFlex, interestRate }) {
  const { currencySymbol } = useLocalization();
  const [principal, setPrincipal] = useState("10000");
  const [preview, setPreview] = useState(null);
  const [error, setError] = useState(null);
  const [loading, setLoading] = useState(false);
  const [showPreview, setShowPreview] = useState(false);
  const set = (k) => (e) => setFlex((f) => ({ ...f, [k]: e.target.value }));
  const fmt = (n) => fmtMoney(n, currencySymbol);

  useEffect(() => {
    if (!flex.term || !interestRate) { setPreview(null); return undefined; }
    const timer = setTimeout(async () => {
      setLoading(true); setError(null);
      try {
        setPreview(await LoanService.previewProductSchedule({
          interest_rate: interestRate, principal: principal || "10000",
          repayment_cycle: flex.repayment_cycle, term_unit: flex.term_unit, loan_duration: flex.term,
          interest_method: flex.interest_method, interest_rate_period: flex.interest_rate_period,
          installment_rounding: flex.installment_rounding,
        }));
      } catch (e) {
        setPreview(null);
        const d = e?.response?.data;
        setError(d?.detail || (d && Object.values(d).flat()[0]) || "Could not preview this schedule.");
      } finally { setLoading(false); }
    }, 400);
    return () => clearTimeout(timer);
  }, [flex, interestRate, principal]);

  const method = METHODS.find(([v]) => v === flex.interest_method);
  const rows = preview?.rows || [];
  const shown = rows.length > 8 ? [...rows.slice(0, 5), null, ...rows.slice(-2)] : rows;

  return (
    <div className="grid gap-5">
      <div className="grid gap-4 sm:grid-cols-2">
        <div className="space-y-1.5">
          <Label>Interest method</Label>
          <select className={selectCls} value={flex.interest_method} onChange={set("interest_method")}>
            {METHODS.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
          </select>
          {method && <p className="text-xs text-muted-foreground">{method[2]}</p>}
        </div>
        <div className="space-y-1.5">
          <Label>The interest rate ({interestRate || "—"}%) is</Label>
          <select className={selectCls} value={flex.interest_rate_period} onChange={set("interest_rate_period")}>
            {RATE_PERIODS.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
          </select>
          <p className="text-xs text-muted-foreground">Change the rate itself in step 1.</p>
        </div>
        <div className="space-y-1.5">
          <Label>Repayment cycle</Label>
          <select className={selectCls} value={flex.repayment_cycle} onChange={set("repayment_cycle")}>
            {CYCLES.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
          </select>
        </div>
        <div className="space-y-1.5">
          <Label>Loan term</Label>
          <div className="flex gap-2">
            <Input type="number" min="1" className="w-28" value={flex.term} onChange={set("term")} />
            <select className={selectCls} value={flex.term_unit} onChange={set("term_unit")}>
              {TERM_UNITS.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
            </select>
          </div>
        </div>
        {/* Other cycles a client may pick, spread across the card's full width. */}
        <div className="space-y-1.5 sm:col-span-2">
          <p className="text-xs text-muted-foreground">Also allow per loan (client's choice):</p>
          <div className="flex flex-wrap justify-between gap-x-4 gap-y-1.5">
            {CYCLES.filter(([v]) => v !== flex.repayment_cycle).map(([v, l]) => (
              <label key={v} className="flex items-center gap-1.5 whitespace-nowrap text-xs">
                <input type="checkbox" className="h-3.5 w-3.5 accent-brand-primary"
                       checked={(flex.other_cycles || []).includes(v)}
                       onChange={(e) => setFlex((f) => ({
                         ...f,
                         other_cycles: e.target.checked
                           ? [...(f.other_cycles || []), v]
                           : (f.other_cycles || []).filter((c) => c !== v),
                       }))} />
                {l}
              </label>
            ))}
          </div>
        </div>
      </div>

      {/* Rounding and the officer limits on one row. */}
      <div className="grid gap-4 sm:grid-cols-3">
        <div className="space-y-1.5">
          <Label>Round installments up to</Label>
          <select className={selectCls} value={flex.installment_rounding} onChange={set("installment_rounding")}>
            {ROUNDING.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
          </select>
          <p className="text-xs text-muted-foreground">The last installment absorbs the difference.</p>
        </div>
        <div className="space-y-1.5">
          <Label>Officers may set the term between</Label>
          <div className="flex items-center gap-2">
            <Input type="number" min="1" className="min-w-0 flex-1" placeholder="min" value={flex.min_term} onChange={set("min_term")} />
            <span className="text-xs text-muted-foreground">and</span>
            <Input type="number" min="1" className="min-w-0 flex-1" placeholder="max" value={flex.max_term} onChange={set("max_term")} />
            <span className="shrink-0 text-xs text-muted-foreground">{flex.term_unit}</span>
          </div>
        </div>
        <div className="space-y-1.5">
          <Label>…and the rate between</Label>
          <div className="flex items-center gap-2">
            <Input type="number" min="0" step="0.01" className="min-w-0 flex-1" placeholder="min %" value={flex.min_interest_rate} onChange={set("min_interest_rate")} />
            <span className="text-xs text-muted-foreground">and</span>
            <Input type="number" min="0" step="0.01" className="min-w-0 flex-1" placeholder="max %" value={flex.max_interest_rate} onChange={set("max_interest_rate")} />
          </div>
          <p className="text-xs text-muted-foreground">Leave blank for no limit.</p>
        </div>
      </div>

      <div className="rounded-xl border border-border">
        <div className={cn("flex flex-wrap items-center gap-3 bg-muted/50 px-4 py-2.5", showPreview ? "rounded-t-xl border-b border-border" : "rounded-xl")}>
          <button type="button" onClick={() => setShowPreview((v) => !v)} aria-expanded={showPreview}
            className="flex items-center gap-1.5 text-sm font-semibold hover:text-brand-primary">
            <ChevronDown className={cn("h-4 w-4 transition-transform", !showPreview && "-rotate-90")} />
            Schedule preview
          </button>
          {showPreview ? (<>
            <span className="text-xs text-muted-foreground">for a loan of</span>
            <AmountInput min="1" className="h-8 w-32 text-xs" value={principal} onChange={(e) => setPrincipal(e.target.value)} />
            <span className="text-xs text-muted-foreground">disbursed today (excluding fees)</span>
          </>) : preview && (
            <span className="text-xs text-muted-foreground">
              {preview.installments} installments · {fmt(preview.total_repayment)} to repay on {fmt(principal)}
            </span>
          )}
          {loading && <Loader2 className="h-4 w-4 animate-spin text-muted-foreground" />}
        </div>
        {showPreview && error && (
          <p className="flex items-center gap-2 px-4 py-3 text-sm text-destructive"><AlertCircle className="h-4 w-4" />{error}</p>
        )}
        {showPreview && !error && !preview && (
          <p className="px-4 py-3 text-sm text-muted-foreground">Set an interest rate (step 1) and a term to see the schedule.</p>
        )}
        {showPreview && preview && (
          <>
            <div className="grid grid-cols-3 gap-3 px-4 py-3 text-sm">
              <div><p className="text-xs text-muted-foreground">Installments</p><p className="font-semibold">{preview.installments} · {preview.term}</p></div>
              <div><p className="text-xs text-muted-foreground">Total interest</p><p className="font-semibold">{fmt(preview.total_interest)}</p></div>
              <div><p className="text-xs text-muted-foreground">Total to repay</p><p className="font-semibold">{fmt(preview.total_repayment)}</p></div>
            </div>
            <div className="overflow-x-auto">
              <table className="w-full text-sm">
                <thead className="text-xs capitalize tracking-wide text-muted-foreground">
                  <tr className="border-t border-border">
                    <th className="px-4 py-2 text-left">#</th><th className="px-4 py-2 text-left">Due</th>
                    <th className="px-4 py-2 text-right">Payment</th><th className="px-4 py-2 text-right">Principal</th>
                    <th className="px-4 py-2 text-right">Interest</th>
                  </tr>
                </thead>
                <tbody>
                  {shown.map((r, i) => r ? (
                    <tr key={r.number} className="border-t border-border">
                      <td className="px-4 py-1.5 text-muted-foreground">{r.number}</td>
                      <td className="px-4 py-1.5">{r.due_date}</td>
                      <td className="px-4 py-1.5 text-right tabular-nums font-medium">{fmt(r.amount)}</td>
                      <td className="px-4 py-1.5 text-right tabular-nums">{fmt(r.principal)}</td>
                      <td className="px-4 py-1.5 text-right tabular-nums">{fmt(r.interest)}</td>
                    </tr>
                  ) : (
                    <tr key={`gap-${i}`} className="border-t border-border"><td colSpan={5} className="px-4 py-1 text-center text-xs text-muted-foreground">⋯ {rows.length - 7} more ⋯</td></tr>
                  ))}
                </tbody>
              </table>
            </div>
          </>
        )}
      </div>
    </div>
  );
}
