/**
 * Settings → Clients → Client accounts.
 *
 * Accounts the organisation keeps for clients besides their loans, e.g.
 * Repossession (code REPO). Clients pay into one through the paybill with the
 * account number <ID number>#<code> — 30111222#REPO. Money is held there
 * until staff move it (Reconciliation). Every client also has a Client
 * balance, where loan overpayments land.
 * Backend: finance/api/views/member_account_views.py
 */
import { useEffect, useState } from "react";
import { Check, Loader2, Pencil, Plus, Wallet, X } from "lucide-react";
import MemberAccountService from "@/services/api/MemberAccountService";
import { useLocalization } from "@/contexts/localization/LocalizationContext";
import { fmtMoney } from "@/pages/staff/reports/ReportUI";
import { cn } from "@/lib/utils";

const SUGGESTED = [["Repossession", "REPO"], ["Savings", "SAV"], ["Deposit", "DEP"]];
const errText = (e) => e?.response?.data?.detail || "Couldn't save.";
const inputCls = "w-full rounded-md border border-border bg-muted px-2.5 py-1.5 text-sm text-foreground focus:outline-none focus:ring-2 focus:ring-brand-primary/25";

function Editor({ initial, onSave, onCancel, busy }) {
  const [name, setName] = useState(initial?.name ?? "");
  const [code, setCode] = useState(initial?.code ?? "");
  const [description, setDescription] = useState(initial?.description ?? "");
  const clean = code.replace(/[^a-z0-9]/gi, "").toUpperCase().slice(0, 10);

  return (
    <div className="space-y-2 rounded-lg border border-brand-primary/30 bg-card p-3">
      <div className="grid gap-2 sm:grid-cols-[1fr_140px]">
        <input value={name} onChange={(e) => setName(e.target.value)} placeholder="Name, e.g. Repossession" maxLength={80} autoFocus className={inputCls} />
        <input value={clean} onChange={(e) => setCode(e.target.value)} placeholder="Code, e.g. REPO" className={cn(inputCls, "font-mono uppercase")} />
      </div>
      {!initial && (
        <div className="flex flex-wrap gap-1">
          {SUGGESTED.map(([n, c]) => (
            <button key={c} type="button" onClick={() => { setName(n); setCode(c); }}
                    className="rounded-full border border-border px-2 py-0.5 text-[11px] text-muted-foreground hover:border-brand-primary/40 hover:text-brand-primary">
              {n} · {c}
            </button>
          ))}
        </div>
      )}
      <input value={description} onChange={(e) => setDescription(e.target.value)} placeholder="What it's for (optional)" maxLength={255} className={inputCls} />
      {clean.length >= 2 && (
        <p className="text-xs text-muted-foreground">
          Clients pay with account number <span className="font-mono font-semibold text-foreground">IDNUMBER#{clean}</span>
        </p>
      )}
      <div className="flex justify-end gap-1.5">
        <button type="button" onClick={onCancel} disabled={busy}
                className="inline-flex items-center gap-1 rounded-md px-2 py-1 text-xs font-semibold text-muted-foreground hover:text-foreground">
          <X className="h-3.5 w-3.5" /> Cancel
        </button>
        <button type="button" disabled={busy || !name.trim() || clean.length < 2}
                onClick={() => onSave({ name: name.trim(), code: clean, description: description.trim() })}
                className="inline-flex items-center gap-1 rounded-md bg-brand-primary px-3 py-1 text-xs font-semibold text-white disabled:opacity-50">
          {busy ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Check className="h-3.5 w-3.5" />} Save
        </button>
      </div>
    </div>
  );
}

export default function AccountTypesCard() {
  const { currencySymbol } = useLocalization();
  const money = (n) => fmtMoney(n, currencySymbol);
  const [data, setData] = useState(null);
  const [editing, setEditing] = useState(null);   // "new" | id
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState(null);

  const load = () => MemberAccountService.listTypes().then(setData).catch(() => setData(false));
  useEffect(() => { load(); }, []);

  const run = async (fn) => {
    setBusy(true); setMsg(null);
    try { await fn(); setEditing(null); await load(); }
    catch (e) { setMsg(errText(e)); }
    finally { setBusy(false); }
  };

  return (
    <div className="rounded-xl border border-border bg-card p-5 space-y-4">
      <div className="flex items-start gap-3">
        <Wallet className="h-5 w-5 mt-0.5 shrink-0 text-brand-primary dark:text-brand-secondary" />
        <div>
          <p className="font-semibold text-foreground">Client accounts</p>
          <p className="text-sm text-muted-foreground">
            Accounts besides loans, e.g. Repossession. Clients pay through your paybill with the account
            number <span className="font-mono">IDNUMBER#CODE</span>, and the money is held in that account until you
            move it in Reconciliation. A plain ID number still pays their loan. Every client also has
            a <span className="font-medium text-foreground">Client balance</span>, where overpayments go.
          </p>
        </div>
      </div>
      {msg && <p className="text-sm text-red-600">{msg}</p>}

      {data === null && <div className="flex items-center gap-2 text-sm text-muted-foreground"><Loader2 className="h-4 w-4 animate-spin" /> Loading…</div>}
      {data === false && <p className="text-sm text-red-600">Couldn&apos;t load accounts.</p>}

      {data && (
        <div className="space-y-2">
          {data.results.length === 0 && editing !== "new" && (
            <p className="text-sm italic text-muted-foreground">No accounts yet. Add one to start taking payments into it.</p>
          )}
          {data.results.map((t) => editing === t.id ? (
            <Editor key={t.id} initial={t} busy={busy} onCancel={() => setEditing(null)}
                    onSave={(body) => run(() => MemberAccountService.updateType(t.id, body))} />
          ) : (
            <div key={t.id} className={cn("flex flex-wrap items-center gap-3 rounded-lg border border-border px-3 py-2.5", !t.is_active && "opacity-60")}>
              <div className="min-w-0 flex-1">
                <p className="text-sm font-semibold text-foreground">
                  {t.name} <span className="ml-1 font-mono text-xs text-brand-primary dark:text-brand-secondary">#{t.code}</span>
                  {!t.is_active && <span className="ml-2 text-xs font-normal text-muted-foreground">(switched off: the paybill no longer routes to it)</span>}
                </p>
                <p className="truncate text-xs text-muted-foreground">
                  {t.description ? `${t.description} · ` : ""}{t.accounts} client{t.accounts === 1 ? "" : "s"} · {money(t.total_balance)} held
                </p>
              </div>
              <button type="button" onClick={() => setEditing(t.id)} disabled={busy} aria-label="Edit"
                      className="text-muted-foreground hover:text-brand-primary"><Pencil className="h-4 w-4" /></button>
              <button type="button" disabled={busy}
                      onClick={() => run(() => MemberAccountService.updateType(t.id, { is_active: !t.is_active }))}
                      className="text-xs font-semibold text-muted-foreground hover:text-brand-primary">
                {t.is_active ? "Switch off" : "Switch on"}
              </button>
            </div>
          ))}
          {editing === "new" ? (
            <Editor busy={busy} onCancel={() => setEditing(null)} onSave={(body) => run(() => MemberAccountService.createType(body))} />
          ) : (
            <button type="button" onClick={() => setEditing("new")} disabled={busy}
                    className="flex w-full items-center justify-center gap-1.5 rounded-lg border border-dashed border-border py-2 text-sm font-semibold text-muted-foreground hover:border-brand-primary/40 hover:text-brand-primary">
              <Plus className="h-4 w-4" /> Add account
            </button>
          )}
        </div>
      )}
    </div>
  );
}
