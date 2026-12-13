/**
 * Settings → Edit Organization → Loan Statuses.
 *
 * The organisation's own labels under the fixed loan statuses: "Legal",
 * "Collateral Sold" under Defaulted, "Restructured" under Closed… A sub-status
 * only labels a loan; the status still decides penalties, reminders and the
 * books. Saves on its own (not part of the settings form).
 */
import { useEffect, useMemo, useState } from "react";
import { Check, Loader2, Pencil, Plus, Tags, Trash2, X } from "lucide-react";
import LoanService from "@/services/api/LoanService";
import { cn } from "@/lib/utils";
import { Switch } from "@/components/ui/switch";
import { SUB_STATUS_COLOURS, subStatusStyle } from "@/components/loans/subStatus";

const GROUPS = [
  { value: "active", label: "Open", desc: "Running loans." },
  { value: "written_off", label: "Defaulted", desc: "Written off. Later payments are recoveries." },
  { value: "closed", label: "Closed", desc: "Paid off or rolled over." },
];
const SUGGESTED = {
  active: ["Promised to pay", "Payment plan"],
  written_off: ["Defaulted", "Collateral Sold", "Write-Off", "Legal", "Fraud"],
  closed: ["Restructured"],
};
const AUTO_FOR_GROUP = {
  active: ["collateral_sale"],
  written_off: ["collateral_sale"],
  closed: ["rollover", "collateral_sale"],
};

const errText = (e) => {
  const d = e?.response?.data;
  if (!d) return "Couldn't save.";
  if (typeof d.detail === "string") return d.detail;
  const first = Object.values(d)[0];
  return Array.isArray(first) ? first[0] : String(first);
};

function ColourPicker({ value, onChange }) {
  return (
    <div className="flex flex-wrap gap-1.5">
      {Object.keys(SUB_STATUS_COLOURS).map((c) => (
        <button key={c} type="button" onClick={() => onChange(c)} aria-label={c}
                className={cn("h-5 w-5 rounded-full ring-offset-2 ring-offset-card", SUB_STATUS_COLOURS[c].dot,
                  value === c ? "ring-2 ring-foreground/60" : "opacity-70 hover:opacity-100")} />
      ))}
    </div>
  );
}

function Editor({ group, initial, autoOptions, onSave, onCancel, busy }) {
  const [name, setName] = useState(initial?.name ?? "");
  const [colour, setColour] = useState(initial?.colour ?? (group === "written_off" ? "red" : group === "closed" ? "slate" : "amber"));
  const [auto, setAuto] = useState(initial?.auto_apply ?? "");
  const [description, setDescription] = useState(initial?.description ?? "");
  const allowed = autoOptions.filter((o) => AUTO_FOR_GROUP[group].includes(o.value));

  return (
    <div className="space-y-2 rounded-lg border border-brand-primary/30 bg-card p-2.5">
      <input value={name} onChange={(e) => setName(e.target.value)} placeholder="Name, e.g. Legal" maxLength={40} autoFocus
             className="w-full rounded-md border border-border bg-muted px-2 py-1.5 text-xs text-foreground focus:outline-none focus:ring-2 focus:ring-brand-primary/25" />
      {!initial && (
        <div className="flex flex-wrap gap-1">
          {SUGGESTED[group].map((s) => (
            <button key={s} type="button" onClick={() => setName(s)}
                    className="rounded-full border border-border px-2 py-0.5 text-[10px] text-muted-foreground hover:border-brand-primary/40 hover:text-brand-primary">
              {s}
            </button>
          ))}
        </div>
      )}
      <input value={description} onChange={(e) => setDescription(e.target.value)} placeholder="What it means (optional)" maxLength={200}
             className="w-full rounded-md border border-border bg-muted px-2 py-1.5 text-xs text-foreground focus:outline-none focus:ring-2 focus:ring-brand-primary/25" />
      <ColourPicker value={colour} onChange={setColour} />
      {allowed.length > 0 && (
        <select value={auto} onChange={(e) => setAuto(e.target.value)}
                className="w-full rounded-md border border-border bg-muted px-2 py-1.5 text-xs text-foreground">
          <option value="">Set by staff only</option>
          {allowed.map((o) => <option key={o.value} value={o.value}>Set automatically {o.label.charAt(0).toLowerCase() + o.label.slice(1)}</option>)}
        </select>
      )}
      <div className="flex justify-end gap-1.5">
        <button type="button" onClick={onCancel} disabled={busy}
                className="inline-flex items-center gap-1 rounded-md px-2 py-1 text-[11px] font-semibold text-muted-foreground hover:text-foreground">
          <X className="h-3 w-3" /> Cancel
        </button>
        <button type="button" disabled={busy || !name.trim()}
                onClick={() => onSave({ name: name.trim(), colour, auto_apply: auto, description: description.trim(), group })}
                className="inline-flex items-center gap-1 rounded-md bg-brand-primary px-2.5 py-1 text-[11px] font-semibold text-white disabled:opacity-50">
          {busy ? <Loader2 className="h-3 w-3 animate-spin" /> : <Check className="h-3 w-3" />} Save
        </button>
      </div>
    </div>
  );
}

// Kept between visits so re-opening the tab shows the list at once instead of
// a loading line that then grows into the list (which made the modal jump).
let cached = null;

export default function LoanSubStatusesCard({ showTitle = true }) {
  const [data, setData] = useState(cached);
  const [tab, setTab] = useState(null);
  const [editing, setEditing] = useState(null);   // {group} new | {id} existing
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState(null);

  const load = () => LoanService.listSubStatuses()
    .then((d) => { cached = d; setData(d); })
    .catch(() => { if (!cached) setData(false); });
  useEffect(() => { load(); }, []);

  const byGroup = useMemo(() => {
    const out = { active: [], written_off: [], closed: [] };
    (data?.results || []).forEach((s) => out[s.group]?.push(s));
    return out;
  }, [data]);

  if (data === false) return null;

  // Open on the first status that has labels, unless staff picked a tab.
  const current = tab ?? (GROUPS.find((g) => byGroup[g.value].length)?.value || "active");
  const group = GROUPS.find((g) => g.value === current);
  const items = byGroup[current];

  const run = async (fn) => {
    setBusy(true); setMsg(null);
    try { await fn(); setEditing(null); await load(); }
    catch (e) { setMsg(errText(e)); }
    finally { setBusy(false); }
  };

  return (
    <div className={cn("space-y-4", showTitle && "rounded-xl border border-border p-3")}>
      <div className="flex items-start gap-2">
        {showTitle && <Tags className="h-4 w-4 mt-0.5 shrink-0 text-brand-primary dark:text-brand-secondary" />}
        <div>
          {showTitle && <p className="text-xs font-semibold text-foreground">Loan sub-statuses</p>}
          <p className="text-xs text-muted-foreground">
            Your own labels under a loan&apos;s status, e.g. Legal under Defaulted. They don&apos;t change balances or reminders.
          </p>
        </div>
      </div>

      {/* Status switcher */}
      <div className="grid w-full grid-cols-3 rounded-xl bg-muted p-1">
        {GROUPS.map((g) => {
          const on = current === g.value;
          return (
            <button key={g.value} type="button"
                    onClick={() => { setTab(g.value); setEditing(null); setMsg(null); }}
                    className={cn("flex items-center justify-center gap-2 rounded-lg px-3 py-1.5 text-[13px] font-semibold transition-all",
                      on ? "bg-card text-foreground shadow-sm" : "text-muted-foreground hover:text-foreground")}>
              {g.label}
            </button>
          );
        })}
      </div>

      {/* The list fits its statuses, up to six rows; more than that scroll. */}
      <div className="flex flex-col">
        <div className="flex flex-col overflow-hidden rounded-xl border border-border bg-card">
          <div className="flex items-center justify-between gap-3 border-b border-border px-4 py-3">
            <div className="flex items-center gap-2.5">
              <span className={cn("h-8 w-1 rounded-full",
                current === "active" ? "bg-emerald-500" : current === "written_off" ? "bg-red-500" : "bg-slate-400")} />
              <div>
                <p className="text-sm font-semibold text-foreground">{group.label} sub-statuses</p>
                <p className="text-[11px] text-muted-foreground">{group.desc}</p>
              </div>
            </div>
            {data && editing?.group !== current && (
              <button type="button" onClick={() => setEditing({ group: current })} disabled={busy}
                      className="inline-flex shrink-0 items-center gap-1 rounded-md bg-brand-primary px-2.5 py-1.5 text-[11px] font-semibold text-white hover:bg-brand-primary/90 disabled:opacity-50">
                <Plus className="h-3.5 w-3.5" /> Add
              </button>
            )}
          </div>

          {msg && <p className="border-b border-border bg-red-50 px-4 py-2 text-[11px] text-red-600 dark:bg-red-950/30">{msg}</p>}

          {data === null ? (
            <div className="divide-y divide-border">
              {[0, 1, 2].map((i) => (
                <div key={i} className="flex items-center gap-3 px-4 py-3">
                  <div className="h-2.5 w-2.5 rounded-full bg-muted" />
                  <div className="h-3 w-32 animate-pulse rounded bg-muted" />
                </div>
              ))}
            </div>
          ) : (
            <div className="flex max-h-[270px] flex-col divide-y divide-border overflow-y-auto">
              {editing?.group === current && (
                <div className="p-3">
                  <Editor group={current} autoOptions={data.auto_apply} busy={busy} onCancel={() => setEditing(null)}
                          onSave={(body) => run(() => LoanService.createSubStatus(body))} />
                </div>
              )}

              {items.length === 0 && editing?.group !== current && (
                <div className="flex flex-1 flex-col items-center justify-center gap-1.5 px-4 py-10 text-center">
                  <Tags className="h-6 w-6 text-brand-primary dark:text-brand-secondary" />
                  <p className="text-sm font-semibold text-foreground">No sub-statuses under {group.label}</p>
                  <p className="text-[11px] text-muted-foreground">
                    Try {SUGGESTED[current].map((x) => `"${x}"`).join(" or ")}.
                  </p>
                </div>
              )}

              {items.map((s) => editing?.id === s.id ? (
                <div key={s.id} className="p-3">
                  <Editor group={current} initial={s} autoOptions={data.auto_apply} busy={busy}
                          onCancel={() => setEditing(null)}
                          onSave={(body) => run(() => LoanService.updateSubStatus(s.id, body))} />
                </div>
              ) : (
                <div key={s.id} className="group flex items-center gap-3 px-4 py-2.5 transition-colors hover:bg-muted/40">
                  <span className={cn("h-2.5 w-2.5 shrink-0 rounded-full", subStatusStyle(s.colour).dot, !s.is_active && "opacity-40")} />
                  <div className={cn("min-w-0 flex-1", !s.is_active && "opacity-50")}>
                    <div className="flex flex-wrap items-center gap-2">
                      <p className="text-[13px] font-semibold text-foreground">{s.name}</p>
                      {s.auto_apply && (
                        <span className="rounded-full bg-muted px-2 py-0.5 text-[10px] font-medium text-muted-foreground">
                          Auto {s.auto_apply === "rollover" ? "on rollover" : "on collateral sale"}
                        </span>
                      )}
                    </div>
                    {s.description && <p className="truncate text-[11px] text-muted-foreground">{s.description}</p>}
                  </div>
                  <span className="w-16 shrink-0 text-right text-[11px] tabular-nums text-muted-foreground">
                    {s.loans} loan{s.loans === 1 ? "" : "s"}
                  </span>
                  <div className="flex w-14 shrink-0 items-center justify-end gap-0.5 opacity-0 transition-opacity group-hover:opacity-100 focus-within:opacity-100">
                    <button type="button" onClick={() => setEditing({ id: s.id })} disabled={busy} aria-label="Edit" title="Edit"
                            className="rounded p-1.5 text-muted-foreground hover:bg-muted hover:text-brand-primary">
                      <Pencil className="h-3.5 w-3.5" />
                    </button>
                    <button type="button" disabled={busy || s.loans > 0} aria-label="Delete"
                            title={s.loans > 0 ? "In use on loans. Switch it off instead." : "Delete"}
                            onClick={() => { if (window.confirm(`Delete "${s.name}"?`)) run(() => LoanService.deleteSubStatus(s.id)); }}
                            className="rounded p-1.5 text-muted-foreground hover:bg-muted hover:text-red-600 disabled:opacity-30 disabled:hover:bg-transparent disabled:hover:text-muted-foreground">
                      <Trash2 className="h-3.5 w-3.5" />
                    </button>
                  </div>
                  <Switch checked={s.is_active} disabled={busy} aria-label={s.is_active ? "Switch off" : "Switch on"}
                          onCheckedChange={(v) => run(() => LoanService.updateSubStatus(s.id, { is_active: v }))}
                          className="shrink-0 data-[state=checked]:bg-brand-primary" />
                </div>
              ))}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
