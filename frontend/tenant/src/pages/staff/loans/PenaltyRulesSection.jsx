import { useEffect, useState } from "react";
import LoanService from "@/services/api/LoanService";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { AlertTriangle, Loader2, Pencil, Plus, Trash2 } from "lucide-react";
import { AmountInput } from "@/components/ui/amount-input";

/* A product's penalty rules. With none, the organisation's default applies
   (one-time 5% of each overdue installment after the grace period). */

const KINDS = [["late", "Late installment"], ["after_maturity", "After maturity"]];
const BASES = [
  ["installment_p", "% of the overdue installment (principal only)"],
  ["installment_pi", "% of the overdue installment (principal + interest)"],
  ["installment_total", "% of the overdue installment (incl. fees)"],
  ["overdue_p", "% of all unpaid principal only"],
  ["overdue_pi", "% of all unpaid principal + interest"],
  ["overdue_total", "% of all unpaid principal + interest + fees"],
  ["fixed", "Fixed amount"],
];
const FREQUENCIES = [["once", "Once"], ["daily", "Every day"], ["weekly", "Every week"], ["monthly", "Every month"]];
const EMPTY = {
  name: "", kind: "late", basis: "installment_pi", rate: "", amount: "", grace_days: 3, backdate_grace: false, frequency: "once",
  max_times: "", cap_percent: "", cap_amount: "", applies_from: "", is_active: true,
};

const select = "mt-1 w-full rounded-md border border-input bg-background px-2 py-2 text-sm";

const rulePayload = (form) => {
  const payload = Object.fromEntries(Object.entries(form).map(([k, v]) => [k, v === "" ? null : v]));
  if (payload.basis === "fixed") payload.rate = null; else payload.amount = null;
  return payload;
};

// The server writes `summary` for saved rules; a wizard draft has none yet.
const draftSummary = (r) => [
  r.basis === "fixed" ? `${r.amount || 0} fixed` : `${r.rate || 0}% ${BASES.find(([k]) => k === r.basis)?.[1].replace(/^% /, "")}`,
  FREQUENCIES.find(([k]) => k === r.frequency)?.[1].toLowerCase(),
  `${r.grace_days || 0}-day grace${r.backdate_grace && Number(r.grace_days) > 0 ? ", then counted back from the due date" : ""}`,
].join(" · ");

/* A switch in a box the height of an input, so it lines up with the fields beside it. */
function Toggle({ label, checked, onChange, disabled }) {
  return (
    <button type="button" role="switch" aria-checked={checked} disabled={disabled} onClick={() => onChange(!checked)}
      className="flex h-9 w-full items-center justify-between gap-3 self-end rounded-md border border-input bg-background px-3 text-xs font-medium disabled:cursor-not-allowed disabled:opacity-50">
      {label}
      <span className={`relative h-5 w-9 shrink-0 rounded-full transition-colors ${checked ? "bg-brand-primary" : "bg-muted-foreground/30"}`}>
        <span className={`absolute left-0.5 top-0.5 h-4 w-4 rounded-full bg-white shadow transition-transform ${checked ? "translate-x-4" : ""}`} />
      </span>
    </button>
  );
}

/* Without a productId (the Add Loan Product wizard) rules stay in the draft
   until savePenaltyRulesDraft() writes them to the new product. */
export async function savePenaltyRulesDraft(productId, rules) {
  const failed = [];
  for (const { id, summary, ...rule } of rules) { // eslint-disable-line no-unused-vars
    try { await LoanService.addPenaltyRule(productId, rulePayload(rule)); }
    catch { failed.push(`penalty "${rule.name}"`); }
  }
  return failed;
}

export default function PenaltyRulesSection({ productId, draft, onDraftChange }) {
  const isDraft = !productId;
  const [rules, setRules] = useState(isDraft ? draft ?? [] : null);
  const [form, setForm] = useState(null);      // null | rule being added/edited
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState(null);

  const load = () => LoanService.listPenaltyRules(productId).then(setRules).catch(() => setRules([]));
  useEffect(() => { if (!isDraft) load(); }, [productId]); // eslint-disable-line react-hooks/exhaustive-deps

  const setDraft = (next) => { setRules(next); onDraftChange?.(next); };

  const set = (k) => (e) => setForm((f) => ({ ...f, [k]: e.target.type === "checkbox" ? e.target.checked : e.target.value }));

  const save = async () => {
    if (isDraft) {
      const rule = { ...form, id: form.id || `draft-${Date.now()}` };
      rule.summary = draftSummary(rule);
      setDraft(form.id ? rules.map((r) => (r.id === form.id ? rule : r)) : [...rules, rule]);
      setForm(null);
      return;
    }
    setSaving(true); setError(null);
    const payload = rulePayload(form);
    try {
      if (form.id) await LoanService.updatePenaltyRule(productId, form.id, payload);
      else await LoanService.addPenaltyRule(productId, payload);
      setForm(null); load();
    } catch (err) {
      const data = err?.response?.data;
      setError(data && typeof data === "object" ? Object.values(data).flat().join(" ") : "Could not save the rule.");
    } finally { setSaving(false); }
  };

  const remove = async (rule) => {
    if (isDraft) { setDraft(rules.filter((r) => r.id !== rule.id)); return; }
    if (!window.confirm(`Delete "${rule.name}"? Penalties already charged stay on the loans.`)) return;
    await LoanService.deletePenaltyRule(productId, rule.id);
    load();
  };

  return (
    <div className="rounded-2xl border border-border bg-card p-5 space-y-4">
      <div className="flex items-start justify-between gap-3">
        <div>
          <h3 className="text-base font-bold flex items-center gap-2"><AlertTriangle className="h-4 w-4 text-amber-500" /> Penalties</h3>
          <p className="text-xs text-muted-foreground mt-0.5">
            Default: 5% of each overdue installment, once. Add a rule to set your own (0% for none).
          </p>
        </div>
        {!form && <Button size="sm" variant="outline" className="gap-1 shrink-0" onClick={() => setForm({ ...EMPTY })}><Plus className="h-3.5 w-3.5" /> Add rule</Button>}
      </div>

      {rules === null ? <p className="text-xs text-muted-foreground">Loading…</p> : rules.length === 0 && !form ? (
        <p className="text-xs text-muted-foreground italic">Using the default.</p>
      ) : (
        <ul className="divide-y divide-border rounded-lg border">
          {rules.map((r) => (
            <li key={r.id} className="flex items-start gap-3 px-3 py-2.5">
              <div className="flex-1 min-w-0">
                <p className="text-sm font-semibold">{r.name}
                  {!r.is_active && <span className="ml-2 text-[10px] font-bold capitalize text-muted-foreground">off</span>}
                </p>
                <p className="text-xs text-muted-foreground">
                  {KINDS.find(([k]) => k === r.kind)?.[1]} · {r.summary}
                  {r.max_times ? ` · max ${r.max_times} times` : ""}
                  {r.cap_percent ? ` · capped at ${Number(r.cap_percent)}% of principal + interest + fees` : ""}
                  {r.cap_amount ? ` · max ${Number(r.cap_amount).toLocaleString()} per loan` : ""}
                  {r.applies_from ? ` · from ${r.applies_from}` : ""}
                </p>
              </div>
              <button type="button" className="text-muted-foreground hover:text-brand-primary" title="Edit"
                onClick={() => setForm({ ...EMPTY, ...Object.fromEntries(Object.entries(r).map(([k, v]) => [k, v ?? ""])) })}>
                <Pencil className="h-3.5 w-3.5" />
              </button>
              <button type="button" className="text-muted-foreground hover:text-destructive" title="Delete" onClick={() => remove(r)}>
                <Trash2 className="h-3.5 w-3.5" />
              </button>
            </li>
          ))}
        </ul>
      )}

      {form && (
        <div className="rounded-lg border border-brand-primary/30 bg-brand-primary/5 p-4 space-y-3">
          <div className="grid gap-3 sm:grid-cols-3">
            <label className="text-xs font-medium sm:col-span-2">Name
              <Input className="mt-1" value={form.name} onChange={set("name")} placeholder="Late penalty 5% (3-day grace)" />
            </label>
            <label className="text-xs font-medium">When
              <select className={select} value={form.kind} onChange={set("kind")}>
                {KINDS.map(([k, v]) => <option key={k} value={k}>{v}</option>)}
              </select>
            </label>
            <label className="text-xs font-medium sm:col-span-2">Charge
              <select className={select} value={form.basis} onChange={set("basis")}>
                {BASES.map(([k, v]) => <option key={k} value={k}>{v}</option>)}
              </select>
            </label>
            {form.basis === "fixed" ? (
              <label className="text-xs font-medium">Amount<AmountInput className="mt-1" value={form.amount} onChange={set("amount")} /></label>
            ) : (
              <label className="text-xs font-medium">Rate (%)<Input className="mt-1" type="number" step="0.001" value={form.rate} onChange={set("rate")} /></label>
            )}
            <label className="text-xs font-medium">Grace days
              <Input className="mt-1" type="number" min="0" value={form.grace_days} onChange={set("grace_days")} />
            </label>
            <label className="text-xs font-medium">How often
              <select className={select} value={form.frequency} onChange={set("frequency")}>
                {FREQUENCIES.map(([k, v]) => <option key={k} value={k}>{v}</option>)}
              </select>
            </label>
            {form.frequency !== "once" && (
              <label className="text-xs font-medium">Stop after (times)
                <Input className="mt-1" type="number" min="1" value={form.max_times} onChange={set("max_times")} placeholder="No limit" />
              </label>
            )}
            <label className="text-xs font-medium">Cap (% of P + I + fees)
              <Input className="mt-1" type="number" step="0.001" value={form.cap_percent} onChange={set("cap_percent")} placeholder="No cap" />
            </label>
            <label className={`text-xs font-medium ${form.frequency === "once" ? "sm:col-span-3" : "sm:col-span-2"}`}>Cap (amount per loan)
              <AmountInput className="mt-1" min="0" step="0.01" value={form.cap_amount} onChange={set("cap_amount")} placeholder="No cap, e.g. 3000" />
            </label>
            <label className="text-xs font-medium">Applies from
              <Input className="mt-1" type="date" value={form.applies_from} onChange={set("applies_from")} />
            </label>
            <Toggle label="Count back after grace" checked={!!form.backdate_grace && Number(form.grace_days) > 0}
              disabled={!(Number(form.grace_days) > 0)} onChange={(v) => setForm((f) => ({ ...f, backdate_grace: v }))} />
            <Toggle label="Active" checked={!!form.is_active} onChange={(v) => setForm((f) => ({ ...f, is_active: v }))} />
          </div>
          {error && <p className="text-sm text-destructive">{error}</p>}
          <div className="flex justify-end gap-2">
            <Button variant="ghost" size="sm" onClick={() => { setForm(null); setError(null); }} disabled={saving}>Cancel</Button>
            <Button size="sm" onClick={save} disabled={saving || !form.name.trim()}>
              {saving && <Loader2 className="mr-1 h-3.5 w-3.5 animate-spin" />}Save rule
            </Button>
          </div>
        </div>
      )}
    </div>
  );
}
