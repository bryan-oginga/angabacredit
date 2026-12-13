import { useEffect, useState } from "react";
import LoanService from "@/services/api/LoanService";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { CalendarClock, Loader2 } from "lucide-react";
import { AmountInput } from "@/components/ui/amount-input";

/* What happens to a loan on this product that's still unpaid after its last
   installment. Runs once per loan, the morning after maturity + grace days. */

export const MATURITY_ACTIONS = [
  ["", "Nothing automatic", "Loans stay as they are; late-payment penalty rules still apply."],
  ["flag", "Flag for review", "The loan is flagged so staff decide what to do."],
  ["penalty", "Charge a penalty", "One penalty is added to the loan."],
  ["rollover", "Roll over", "The unpaid balance moves to a new loan on the same product."],
  ["rollover_penalty", "Charge a penalty and roll over", "The penalty is added first, then the balance (with it) moves to a new loan."],
  ["cycle", "Roll into the next period (penalty if interest unpaid)", "Same loan: the principal carries to the next due date with new interest. If that period's interest is still unpaid after the grace days, one penalty is charged."],
  ["cycle_carry", "Roll into the next period (no penalty)", "Same loan: the principal carries forward with new interest; unpaid interest carries forward too. No penalty."],
  ["write_off", "Write off", "The loan is written off; later payments still post as recoveries."],
];

const FIELDS = ["maturity_action", "maturity_grace_days", "maturity_penalty_basis", "maturity_penalty_value", "max_auto_rollovers",
  "rollover_charge_percent", "stop_charges_after_days",
  "cycle_rate", "cycle_monthly", "cycle_days", "maturity_penalty_daily", "extension_days", "extension_rate"];
const select = "mt-1 w-full rounded-md border border-input bg-background px-2 py-2 text-sm";

export default function MaturityActionSection({ productId, onDirtyChange }) {
  const [form, setForm] = useState(null);
  const [saved, setSaved] = useState(null);
  const [saving, setSaving] = useState(false);
  const [message, setMessage] = useState(null);

  useEffect(() => {
    LoanService.getLoanProduct(productId).then((p) => {
      const f = Object.fromEntries(FIELDS.map((k) => [k, p[k] ?? ""]));
      f.maturity_penalty_basis = f.maturity_penalty_basis || "percent";
      setForm(f); setSaved(f);
    }).catch(() => setForm(false));
  }, [productId]);

  // Tell the page about unsaved edits, so its main Save can warn instead of losing them.
  const isDirty = !!form && !!saved && JSON.stringify(form) !== JSON.stringify(saved);
  useEffect(() => { onDirtyChange?.(isDirty); }, [isDirty]); // eslint-disable-line react-hooks/exhaustive-deps

  if (form === null) return <p className="text-xs text-muted-foreground">Loading…</p>;
  if (form === false) return null;

  const set = (k) => (e) => setForm((f) => ({ ...f, [k]: e.target.value }));
  const needsPenalty = ["penalty", "rollover_penalty", "cycle"].includes(form.maturity_action);
  const rolls = ["rollover", "rollover_penalty"].includes(form.maturity_action);
  const cycles = ["cycle", "cycle_carry"].includes(form.maturity_action);
  const dirty = JSON.stringify(form) !== JSON.stringify(saved);

  const save = async () => {
    setSaving(true); setMessage(null);
    if (needsPenalty && !(Number(form.maturity_penalty_value) > 0)) {
      setMessage({ error: true, text: "Enter the penalty to charge." }); setSaving(false); return;
    }
    const payload = {
      ...form,
      maturity_grace_days: Number(form.maturity_grace_days || 0),
      max_auto_rollovers: Number(form.max_auto_rollovers || 0),
      maturity_penalty_value: form.maturity_penalty_value === "" ? null : form.maturity_penalty_value,
      cycle_rate: form.cycle_rate === "" ? null : form.cycle_rate,
      cycle_monthly: form.cycle_monthly === true || form.cycle_monthly === "true",
      cycle_days: form.cycle_days === "" || form.cycle_days == null ? null : Number(form.cycle_days),
      maturity_penalty_daily: form.maturity_penalty_daily === true || form.maturity_penalty_daily === "true",
      extension_days: form.extension_days === "" || form.extension_days == null ? null : Number(form.extension_days),
      extension_rate: form.extension_rate === "" || form.extension_rate == null ? null : form.extension_rate,
      rollover_charge_percent: form.rollover_charge_percent === "" || form.rollover_charge_percent == null ? null : form.rollover_charge_percent,
      stop_charges_after_days: form.stop_charges_after_days === "" || form.stop_charges_after_days == null || Number(form.stop_charges_after_days) <= 0
        ? null : Number(form.stop_charges_after_days),
    };
    try {
      await LoanService.updateLoanProduct(productId, payload);
      setSaved(form); setMessage({ text: "Saved. It applies to this product's running loans too." });
    } catch (err) {
      const d = err?.response?.data;
      setMessage({ error: true, text: d && typeof d === "object" ? Object.values(d).flat().join(" ") : "Could not save." });
    } finally { setSaving(false); }
  };

  const chosen = MATURITY_ACTIONS.find(([k]) => k === form.maturity_action);

  return (
    <div className="rounded-2xl border border-border bg-card p-5 space-y-4">
      <div>
        <h3 className="text-base font-bold flex items-center gap-2">
          <CalendarClock className="h-4 w-4 text-brand-primary dark:text-brand-secondary" /> At maturity
        </h3>
        <p className="text-xs text-muted-foreground mt-0.5">
          What happens to a loan still unpaid after its last installment. It runs once per loan, the morning after the
          maturity date plus the grace days. Staff can change it for any single loan from the loan page.
        </p>
      </div>

      <div className="grid gap-3 sm:grid-cols-3">
        <label className={`text-xs font-medium ${form.maturity_action ? "sm:col-span-2" : ""}`}>Action
          <select className={select} value={form.maturity_action} onChange={set("maturity_action")}>
            {MATURITY_ACTIONS.map(([k, l]) => <option key={k || "none"} value={k}>{l}</option>)}
          </select>
          {chosen && <span className="mt-1 block font-normal text-muted-foreground">{chosen[2]}</span>}
        </label>
        {form.maturity_action && (
          <label className="text-xs font-medium">Grace days after maturity
            <Input className="mt-1" type="number" min="0" value={form.maturity_grace_days} onChange={set("maturity_grace_days")} />
          </label>
        )}
        {needsPenalty && (
          <>
            <label className="text-xs font-medium">Penalty
              <select className={select} value={form.maturity_penalty_basis} onChange={set("maturity_penalty_basis")}>
                <option value="percent">% of the unpaid balance</option>
                <option value="principal">% of the principal owed</option>
                <option value="fixed">Fixed amount</option>
              </select>
            </label>
            <label className="text-xs font-medium">{form.maturity_penalty_basis === "fixed" ? "Amount" : "Rate (%)"}
              <AmountInput decimals={3} className="mt-1" step="0.001" min="0" value={form.maturity_penalty_value ?? ""}
                onChange={set("maturity_penalty_value")} />
            </label>
            {form.maturity_action === "cycle" && (
              <label className="text-xs font-medium">How often
                <select className={select} value={String(form.maturity_penalty_daily === true || form.maturity_penalty_daily === "true")}
                  onChange={(e) => setForm((f) => ({ ...f, maturity_penalty_daily: e.target.value === "true" }))}>
                  <option value="false">Once per period</option>
                  <option value="true">Every day until paid</option>
                </select>
              </label>
            )}
          </>
        )}
        {cycles && (
          <>
            <label className="text-xs font-medium">Interest per later period (%)
              <Input className="mt-1" type="number" step="0.01" min="0" value={form.cycle_rate ?? ""} placeholder="Same as the first term"
                onChange={set("cycle_rate")} />
            </label>
            <label className="text-xs font-medium">Later periods
              <select className={select}
                value={form.cycle_days ? "days" : String(form.cycle_monthly === true || form.cycle_monthly === "true")}
                onChange={(e) => {
                  const v = e.target.value;
                  setForm((f) => v === "days"
                    ? { ...f, cycle_monthly: false, cycle_days: f.cycle_days || 15 }
                    : { ...f, cycle_monthly: v === "true", cycle_days: "" });
                }}>
                <option value="false">Same length as the term</option>
                <option value="true">Monthly</option>
                <option value="days">Every … days</option>
              </select>
              <span className="mt-1 block font-normal text-muted-foreground">E.g. a 15-day loan at 15% that rolls every 15 days at 15%.</span>
            </label>
            {!!form.cycle_days && (
              <label className="text-xs font-medium">Days per period
                <Input className="mt-1" type="number" min="1" step="1" value={form.cycle_days ?? ""}
                  onChange={set("cycle_days")} />
              </label>
            )}
          </>
        )}
        <label className="text-xs font-medium">Extension days
          <Input className="mt-1" type="number" min="1" step="1" value={form.extension_days ?? ""} placeholder="e.g. 30"
            onChange={set("extension_days")} />
          <span className="mt-1 block font-normal text-muted-foreground">Offered by "Extend term" on the loan page.</span>
        </label>
        <label className="text-xs font-medium">Extension rate (%)
          <Input className="mt-1" type="number" min="0" step="0.01" value={form.extension_rate ?? ""} placeholder="e.g. 30"
            onChange={set("extension_rate")} />
          <span className="mt-1 block font-normal text-muted-foreground">E.g. a 15-day loan at 15% extended to 30 days at 30%.</span>
        </label>
        {rolls && (
          <label className="text-xs font-medium">Rollovers in a row
            <Input className="mt-1" type="number" min="0" value={form.max_auto_rollovers} onChange={set("max_auto_rollovers")} />
            <span className="mt-1 block font-normal text-muted-foreground">After this many, the loan is flagged instead. 0 = no limit.</span>
          </label>
        )}
        {rolls && (
          <label className="text-xs font-medium">Rollover charge (% of the balance)
            <Input className="mt-1" type="number" min="0" step="0.01" value={form.rollover_charge_percent ?? ""}
              placeholder="Product interest and fees" onChange={set("rollover_charge_percent")} />
            <span className="mt-1 block font-normal text-muted-foreground">
              E.g. 27: a 10,000 balance rolls to 12,700. No processing fee or product charges again. Blank = the product's interest and fees.
            </span>
          </label>
        )}
        <label className="text-xs font-medium">Stop charges after (days late)
          <Input className="mt-1" type="number" min="0" step="1" value={form.stop_charges_after_days ?? ""} placeholder="No limit"
            onChange={set("stop_charges_after_days")} />
          <span className="mt-1 block font-normal text-muted-foreground">
            E.g. 90: once a loan is more than 90 days late, no more penalties, interest, rollovers or extensions. Counted from the first loan of a rollover.
          </span>
        </label>
      </div>

      {message && <p className={message.error ? "text-sm text-destructive" : "text-sm text-brand-primary dark:text-brand-secondary"}>{message.text}</p>}
      <div className="flex justify-end">
        <Button size="sm" onClick={save} disabled={saving || !dirty}>
          {saving && <Loader2 className="mr-1 h-3.5 w-3.5 animate-spin" />}Save
        </Button>
      </div>
    </div>
  );
}
