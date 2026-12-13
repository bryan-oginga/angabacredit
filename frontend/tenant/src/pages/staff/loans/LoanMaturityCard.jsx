import { useEffect, useState } from "react";
import LoanService from "@/services/api/LoanService";
import { Button } from "@/components/ui/button";
import { CalendarClock, Loader2, Pencil } from "lucide-react";
import { MATURITY_ACTIONS } from "./MaturityActionSection";

const labelOf = (v) => (MATURITY_ACTIONS.find(([k]) => k === v) || [v, "Nothing automatic"])[1];

/* The loan's at-maturity action: the product's setting unless changed here. */
const CYCLES = ["cycle", "cycle_carry"];
const money = (v) => Number(v || 0).toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 });

export default function LoanMaturityCard({ loanId, canEdit, canWriteOff, fmtDate, onChanged }) {
  const [info, setInfo] = useState(null);
  const [editing, setEditing] = useState(false);
  const [choice, setChoice] = useState("");
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState(null);
  const [rate, setRate] = useState("");
  const [days, setDays] = useState("");
  const [grace, setGrace] = useState("");

  useEffect(() => { LoanService.getMaturityAction(loanId).then(setInfo).catch(() => setInfo(false)); }, [loanId]);
  if (!info) return null;

  const save = async () => {
    setSaving(true); setError(null);
    try {
      const effective = choice || info.client_action || info.product_action;
      const extra = { maturity_grace_days: grace,
                      ...(CYCLES.includes(effective) ? { cycle_rate: rate, cycle_days: days } : {}) };
      setInfo(await LoanService.setMaturityAction(loanId, choice, extra));
      setEditing(false); onChanged?.();
    } catch (e) {
      setError(e?.response?.data?.detail || "Could not save.");
    } finally { setSaving(false); }
  };

  const options = [
    ["", info.client_action
      ? `Client's setting (${info.client_action === "none" ? "Nothing automatic" : labelOf(info.client_action)})`
      : `Product default (${labelOf(info.product_action)})`],
    ...MATURITY_ACTIONS.filter(([k]) => k && (k !== "write_off" || canWriteOff)).map(([k, l]) => [k, l]),
    ["none", "Nothing automatic for this loan"],
  ];

  return (
    <div className="rounded-2xl bg-card border border-border overflow-hidden shadow-sm">
      <div className="flex items-center justify-between gap-2 px-4 py-3 border-b border-border bg-muted/70">
        <div className="flex items-center gap-2">
          <CalendarClock className="h-3.5 w-3.5 text-brand-primary/50" />
          <p className="text-[11px] font-bold uppercase tracking-[0.12em] text-muted-foreground">At maturity</p>
        </div>
        {canEdit && !editing && !info.actioned_on && (
          <Button variant="outline" size="sm" className="h-7 gap-1 text-[11px]"
            onClick={() => {
              setChoice(info.action || ""); setEditing(true); setError(null);
              setRate(info.cycle?.cycle_rate ?? ""); setDays(info.cycle?.cycle_days ?? "");
              setGrace(info.loan_grace_days ?? "");
            }}>
            <Pencil className="h-3 w-3" /> Change
          </Button>
        )}
      </div>
      <div className="px-4 py-3 space-y-1.5 text-sm">
        {editing ? (
          <div className="space-y-2">
            <select className="w-full rounded-md border border-input bg-background px-2 py-2 text-sm" value={choice}
              onChange={(e) => setChoice(e.target.value)}>
              {options.map(([k, l]) => <option key={k || "default"} value={k}>{l}</option>)}
            </select>
            {CYCLES.includes(choice || info.client_action || info.product_action) && (
              <div className="grid grid-cols-2 gap-2">
                <label className="text-xs text-muted-foreground">Interest per period (%)
                  <input type="number" min="0" step="0.01" value={rate} onChange={(e) => setRate(e.target.value)}
                    placeholder="From the loan" className="mt-1 w-full rounded-md border border-input bg-background px-2 py-1.5 text-sm" />
                </label>
                <label className="text-xs text-muted-foreground">Period (days)
                  <input type="number" min="1" step="1" value={days} onChange={(e) => setDays(e.target.value)}
                    placeholder="Monthly" className="mt-1 w-full rounded-md border border-input bg-background px-2 py-1.5 text-sm" />
                </label>
              </div>
            )}
            <label className="block text-xs text-muted-foreground">Grace days
              <input type="number" min="0" step="1" value={grace} onChange={(e) => setGrace(e.target.value)}
                placeholder={`Product's (${info.product_grace_days ?? 0})`}
                className="mt-1 w-full rounded-md border border-input bg-background px-2 py-1.5 text-sm" />
              <span className="mt-0.5 block">0 = the next period's interest is added on the due date itself.</span>
            </label>
            {error && <p className="text-xs text-destructive">{error}</p>}
            <div className="flex justify-end gap-2">
              <Button size="sm" variant="ghost" onClick={() => setEditing(false)} disabled={saving}>Cancel</Button>
              <Button size="sm" onClick={save} disabled={saving}>{saving && <Loader2 className="mr-1 h-3.5 w-3.5 animate-spin" />}Save</Button>
            </div>
          </div>
        ) : (
          <>
            <p className="font-semibold text-foreground">
              {labelOf(info.effective_action)}
              {info.action === "" && info.client_action && <span className="ml-1.5 text-xs font-normal text-muted-foreground">(client's setting)</span>}
              {info.action === "" && !info.client_action && info.product_action && <span className="ml-1.5 text-xs font-normal text-muted-foreground">(product default)</span>}
              {info.action === "none" && <span className="ml-1.5 text-xs font-normal text-muted-foreground">(off for this loan)</span>}
              {info.action && info.action !== "none" && <span className="ml-1.5 text-xs font-normal text-muted-foreground">(set for this loan)</span>}
            </p>
            {info.actioned_on ? (
              <p className="text-xs text-muted-foreground">Ran on {fmtDate(info.actioned_on)}.</p>
            ) : info.effective_action && info.runs_on ? (
              <p className="text-xs text-muted-foreground">
                Matures {fmtDate(info.maturity_date)}; runs on {fmtDate(info.runs_on)} if anything is still unpaid.
              </p>
            ) : null}
            {info.cycle && <NextRollover c={info.cycle} graceDays={info.grace_days} fmtDate={fmtDate} />}
          </>
        )}
      </div>
    </div>
  );
}

/* What the next period of the monthly rollover will do (nothing is changed until then). */
function NextRollover({ c, graceDays, fmtDate }) {
  const unpaid = Number(c.interest_unpaid_now || 0);
  const penalty = Number(c.penalty_if_unpaid || 0);
  return (
    <div className="mt-2 rounded-lg border border-border bg-muted/40 px-3 py-2 text-xs space-y-1">
      <p className="font-semibold text-foreground">Next rollover</p>
      <p className="text-muted-foreground">
        Due {fmtDate(c.due_date)}; {graceDays} grace day{graceDays === 1 ? "" : "s"}, then it rolls on <b className="text-foreground">{fmtDate(c.rolls_on)}</b> to {fmtDate(c.next_due_date)}.
      </p>
      <p className="text-muted-foreground">
        Principal {money(c.principal)} carries forward with <b className="text-foreground">{money(c.interest_next)}</b> interest ({Number(c.rate)}%).
      </p>
      {penalty > 0 ? (
        <p className="text-muted-foreground">
          {unpaid > 0
            ? <>Interest unpaid now: <b className="text-foreground">{money(unpaid)}</b>. If any is still unpaid on {fmtDate(c.rolls_on)}, a penalty of <b className="text-foreground">{money(penalty)}</b> is added ({c.penalty_rule}){c.penalty_daily ? ", every day until it is paid" : ", once"}.</>
            : <>All interest due is paid, so no penalty (otherwise {money(penalty)}, {c.penalty_rule}).</>}
        </p>
      ) : (
        <p className="text-muted-foreground">No penalty on this loan{unpaid > 0 ? `; unpaid interest of ${money(unpaid)} carries forward` : ""}.</p>
      )}
    </div>
  );
}
