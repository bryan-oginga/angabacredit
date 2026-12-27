/**
 * pages/staff/accounting/books/BooksActions.jsx
 *
 * Staff-entered changes to the books (business admin only):
 *   /accounting/books/manual-journal   Manual journal entry
 *   /accounting/books/banking          Cash & bank accounts: add account, transfer, capital / drawings
 * plus the dialogs the Chart of Accounts page uses to add / rename accounts.
 */
import { useCallback, useEffect, useState } from "react";
import { Link, useLocation, useNavigate } from "react-router-dom";
import ReportService from "@/services/api/ReportService";
import { useLocalization } from "@/contexts/localization/LocalizationContext";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Card, CardContent } from "@/components/ui/card";
import {
  Dialog, DialogContent, DialogHeader, DialogTitle, DialogDescription, DialogFooter,
} from "@/components/ui/dialog";
import { AlertCircle, ArrowLeftRight, Banknote, CheckCircle2, Loader2, Plus, Trash2 } from "lucide-react";
import { cn } from "@/lib/utils";
import { toISO } from "@/pages/staff/reports/useReportDates";
import { fmtMoney } from "@/pages/staff/reports/ReportUI";
import { usePermissions } from '@/hooks/permissions/usePermissions';

const errorText = (e, fallback) => e?.response?.data?.detail || fallback;
const today = () => toISO(new Date());
const selectCls = "h-9 w-full rounded-md border border-input bg-background px-2 text-sm";

// Posting journals and managing accounts — accounting.add (business_admin
// always; other staff when granted on their profile).
export function useIsBooksAdmin() {
  const { hasPermission } = usePermissions();
  return hasPermission("accounting.add");
}

function useAccounts() {
  const [accounts, setAccounts] = useState([]);
  const [error, setError] = useState(null);
  const load = useCallback(async () => {
    try {
      const data = await ReportService.getBooksStatement("accounts", { as_of: today() });
      setAccounts(data.accounts || []);
    } catch (e) {
      setError(e?.response?.data?.code === "ledger_disabled"
        ? "Double-entry books aren't switched on for your organisation yet."
        : errorText(e, "Could not load accounts."));
    }
  }, []);
  useEffect(() => { load(); }, [load]);
  return { accounts, error, reload: load };
}

function ErrorLine({ error }) {
  return error ? (
    <div className="flex items-center gap-2 rounded-md border border-destructive/20 bg-destructive/10 px-3 py-2 text-sm text-destructive">
      <AlertCircle className="h-4 w-4 shrink-0" /> {error}
    </div>
  ) : null;
}

function Field({ label, children, className }) {
  return (
    <label className={cn("block space-y-1 text-xs", className)}>
      <span className="font-medium text-foreground">{label}</span>
      {children}
    </label>
  );
}

/** Generic save-a-form dialog. `onSubmit` returns a promise; errors show inline. */
function FormDialog({ open, onOpenChange, title, description, submitLabel = "Save", onSubmit, children }) {
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState(null);
  useEffect(() => { if (open) { setError(null); setSaving(false); } }, [open]);
  const submit = async () => {
    setSaving(true); setError(null);
    try { await onSubmit(); onOpenChange(false); }
    catch (e) { setError(errorText(e, "Could not save.")); }
    finally { setSaving(false); }
  };
  return (
    <Dialog open={open} onOpenChange={(v) => !saving && onOpenChange(v)}>
      <DialogContent className="sm:max-w-md">
        <DialogHeader>
          <DialogTitle>{title}</DialogTitle>
          {description && <DialogDescription>{description}</DialogDescription>}
        </DialogHeader>
        <div className="space-y-3">{children}<ErrorLine error={error} /></div>
        <DialogFooter>
          <Button variant="ghost" onClick={() => onOpenChange(false)} disabled={saving}>Cancel</Button>
          <Button onClick={submit} disabled={saving}>
            {saving && <Loader2 className="mr-1.5 h-4 w-4 animate-spin" />}{submitLabel}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

// ── Account dialogs (used by the Chart of Accounts page too) ─────────────────

const TYPES = [["asset", "Asset"], ["liability", "Liability"], ["equity", "Equity"], ["income", "Income"], ["expense", "Expense"]];

export function NewAccountDialog({ open, onOpenChange, onSaved, cashOnly = false, suggestedCode = "" }) {
  const [form, setForm] = useState({});
  useEffect(() => {
    if (open) setForm({ code: suggestedCode, name: "", type: "asset", description: "", is_cash: cashOnly });
  }, [open, cashOnly, suggestedCode]);
  const set = (k) => (e) => setForm((f) => ({ ...f, [k]: e.target.type === "checkbox" ? e.target.checked : e.target.value }));
  return (
    <FormDialog open={open} onOpenChange={onOpenChange} title={cashOnly ? "Add bank account" : "New account"}
      description={cashOnly ? "A bank or mobile-money account money can be moved in and out of." : undefined}
      onSubmit={async () => { await ReportService.sendBooks("post", "accounts/new/", form); onSaved?.(); }}>
      <div className="grid grid-cols-3 gap-2">
        <Field label="Code"><Input value={form.code || ""} onChange={set("code")} placeholder="1031" /></Field>
        <Field label="Name" className="col-span-2"><Input value={form.name || ""} onChange={set("name")} placeholder={cashOnly ? "Equity Bank" : ""} /></Field>
      </div>
      {!cashOnly && (
        <>
          <Field label="Type">
            <select className={selectCls} value={form.type} onChange={set("type")}>
              {TYPES.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
            </select>
          </Field>
          {form.type === "asset" && (
            <label className="flex items-center gap-2 text-xs">
              <input type="checkbox" checked={!!form.is_cash} onChange={set("is_cash")} /> Cash / bank account (shows in Cash Flow and transfers)
            </label>
          )}
        </>
      )}
      <Field label="Description (optional)"><Input value={form.description || ""} onChange={set("description")} /></Field>
    </FormDialog>
  );
}

export function EditAccountDialog({ account, onOpenChange, onSaved }) {
  const [form, setForm] = useState({});
  useEffect(() => { if (account) setForm({ name: account.name, description: account.description || "" }); }, [account]);
  if (!account) return null;
  const payload = account.is_system ? { description: form.description } : form;
  return (
    <FormDialog open={!!account} onOpenChange={onOpenChange} title={`Edit ${account.code}`}
      description={account.is_system ? "System accounts are posted to automatically — only the description can change." : undefined}
      onSubmit={async () => { await ReportService.sendBooks("patch", `accounts/${account.code}/`, payload); onSaved?.(); }}>
      <Field label="Name"><Input value={form.name || ""} disabled={account.is_system}
        onChange={(e) => setForm((f) => ({ ...f, name: e.target.value }))} /></Field>
      <Field label="Description"><Input value={form.description || ""}
        onChange={(e) => setForm((f) => ({ ...f, description: e.target.value }))} /></Field>
    </FormDialog>
  );
}

export async function removeAccount(account) {
  if (!window.confirm(`Remove ${account.code} ${account.name}? An account that has been used is deactivated instead of deleted.`)) return null;
  return ReportService.sendBooks("delete", `accounts/${account.code}/`);
}

// ── Manual journal ────────────────────────────────────────────────────────────

const emptyLine = () => ({ account: "", debit: "", credit: "", memo: "" });

export function ManualJournalPage() {
  const navigate = useNavigate();
  // Opened from the journal's "Edit": prefill from that entry; posting replaces it.
  const editing = useLocation().state?.edit || null;
  const amt = (v) => (Number(v) ? String(Number(v)) : "");
  const { currencySymbol } = useLocalization();
  const isAdmin = useIsBooksAdmin();
  const { accounts, error: loadError } = useAccounts();
  const [form, setForm] = useState(() => editing
    ? { date: String(editing.date).slice(0, 10), memo: editing.memo || "", reference: editing.reference || "" }
    : { date: today(), memo: "", reference: "" });
  const [lines, setLines] = useState(() => editing?.lines?.length
    ? editing.lines.map((l) => ({ account: l.code, debit: amt(l.debit), credit: amt(l.credit), memo: l.memo || "" }))
    : [emptyLine(), emptyLine()]);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState(null);
  const [saved, setSaved] = useState(null);

  const active = accounts.filter((a) => a.is_active !== false);
  const num = (v) => Number(String(v || "").replace(/,/g, "")) || 0;
  const totalDr = lines.reduce((s, l) => s + num(l.debit), 0);
  const totalCr = lines.reduce((s, l) => s + num(l.credit), 0);
  const balanced = totalDr > 0 && Math.abs(totalDr - totalCr) < 0.005;

  const setLine = (i, k, v) => setLines((ls) => ls.map((l, j) => {
    if (j !== i) return l;
    const next = { ...l, [k]: v };
    if (k === "debit" && v) next.credit = "";     // one side per line
    if (k === "credit" && v) next.debit = "";
    return next;
  }));

  const submit = async () => {
    setSaving(true); setError(null); setSaved(null);
    try {
      const entry = await ReportService.sendBooks("post", "journal/manual/", {
        ...form, lines: lines.filter((l) => l.account && (num(l.debit) || num(l.credit)))
          .map((l) => ({ ...l, debit: num(l.debit), credit: num(l.credit) })),
        ...(editing ? { replaces: editing.id } : {}),
      });
      if (editing) { navigate("/accounting/books/journal", { replace: true }); return; }
      setSaved(entry);
      setForm({ date: today(), memo: "", reference: "" });
      setLines([emptyLine(), emptyLine()]);
    } catch (e) { setError(errorText(e, "Could not post the entry.")); }
    finally { setSaving(false); }
  };

  if (!isAdmin) return <div className="p-6 text-sm text-muted-foreground">You don't have permission to post journal entries.</div>;

  return (
    <div className="min-h-screen bg-background py-6 px-4 sm:px-6 lg:px-16 xl:px-28">
      <div className="max-w-5xl mx-auto space-y-4">
        <h1 className="text-2xl font-bold text-brand-primary flex items-center gap-2.5">
          {editing ? `Edit JE${editing.id}` : "New Journal Entry"}
        </h1>
        <p className="text-sm text-muted-foreground">
          {editing
            ? "Change the date, accounts or amounts and save. The old entry is cancelled on its own date and this one replaces it."
            : "For adjustments the system doesn't post itself. Loan, repayment and expense entries are automatic — correct those at the source."}
        </p>
        <ErrorLine error={loadError || error} />
        {saved && (
          <div className="flex items-center gap-2 rounded-md border border-emerald-500/30 bg-emerald-500/10 px-3 py-2 text-sm text-emerald-700">
            <CheckCircle2 className="h-4 w-4" /> Posted JE{saved.id} — <button className="underline" onClick={() => navigate("/accounting/books/journal")}>view journal</button>
          </div>
        )}

        <Card className="border border-border shadow-sm">
          <CardContent className="space-y-4 pt-5">
            <div className="grid gap-3 sm:grid-cols-4">
              <Field label="Date"><Input type="date" value={form.date} onChange={(e) => setForm((f) => ({ ...f, date: e.target.value }))} /></Field>
              <Field label="Description" className="sm:col-span-2"><Input value={form.memo} onChange={(e) => setForm((f) => ({ ...f, memo: e.target.value }))} placeholder="e.g. Correct misposted fee" /></Field>
              <Field label="Reference (optional)"><Input value={form.reference} onChange={(e) => setForm((f) => ({ ...f, reference: e.target.value }))} /></Field>
            </div>

            <div className="overflow-x-auto">
              <table className="w-full min-w-[640px] text-sm">
                <thead className="text-xs capitalize tracking-wide text-muted-foreground">
                  <tr><th className="p-2 text-left">Account</th><th className="p-2 text-left">Line note</th>
                    <th className="p-2 text-right w-36">Debit</th><th className="p-2 text-right w-36">Credit</th><th className="w-8" /></tr>
                </thead>
                <tbody>
                  {lines.map((l, i) => (
                    <tr key={i} className="border-t border-border">
                      <td className="p-2">
                        <select className={selectCls} value={l.account} onChange={(e) => setLine(i, "account", e.target.value)} aria-label={`Line ${i + 1} account`}>
                          <option value="">Choose account…</option>
                          {active.map((a) => <option key={a.code} value={a.code}>{a.code} {a.name}</option>)}
                        </select>
                      </td>
                      <td className="p-2"><Input value={l.memo} onChange={(e) => setLine(i, "memo", e.target.value)} /></td>
                      <td className="p-2"><Input inputMode="decimal" className="text-right" value={l.debit} onChange={(e) => setLine(i, "debit", e.target.value)} /></td>
                      <td className="p-2"><Input inputMode="decimal" className="text-right" value={l.credit} onChange={(e) => setLine(i, "credit", e.target.value)} /></td>
                      <td className="p-2">
                        {lines.length > 2 && (
                          <button onClick={() => setLines((ls) => ls.filter((_, j) => j !== i))} aria-label="Remove line" className="text-muted-foreground hover:text-destructive">
                            <Trash2 className="h-4 w-4" />
                          </button>
                        )}
                      </td>
                    </tr>
                  ))}
                  <tr className="border-t-2 border-border font-semibold">
                    <td className="p-2">
                      <Button variant="ghost" size="sm" className="gap-1" onClick={() => setLines((ls) => [...ls, emptyLine()])}><Plus className="h-3.5 w-3.5" /> Add line</Button>
                    </td>
                    <td className="p-2 text-right text-xs text-muted-foreground">Totals</td>
                    <td className="p-2 text-right tabular-nums">{fmtMoney(totalDr, currencySymbol)}</td>
                    <td className="p-2 text-right tabular-nums">{fmtMoney(totalCr, currencySymbol)}</td>
                    <td />
                  </tr>
                </tbody>
              </table>
            </div>

            <div className="flex flex-wrap items-center justify-between gap-3">
              <span className={cn("text-sm", balanced ? "text-emerald-600" : "text-muted-foreground")}>
                {balanced ? "Balanced — ready to post" : `Debits and credits must be equal${totalDr || totalCr ? ` (difference ${fmtMoney(Math.abs(totalDr - totalCr), currencySymbol)})` : ""}`}
              </span>
              <Button onClick={submit} disabled={!balanced || !form.memo.trim() || saving}>
                {saving && <Loader2 className="mr-1.5 h-4 w-4 animate-spin" />} {editing ? "Save changes" : "Post entry"}
              </Button>
            </div>
          </CardContent>
        </Card>
      </div>
    </div>
  );
}

// ── Banking: cash & bank accounts, transfers, capital ────────────────────────

export function BankingPage() {
  const { currencySymbol } = useLocalization();
  const isAdmin = useIsBooksAdmin();
  const { accounts, error, reload } = useAccounts();
  const [dialog, setDialog] = useState(null); // "account" | "transfer" | "capital"
  const [form, setForm] = useState({});
  const cash = accounts.filter((a) => a.is_cash && a.is_active !== false);
  const total = cash.reduce((s, a) => s + Number(a.balance || 0), 0);
  const codes = new Set(accounts.map((a) => a.code));
  let suggested = 1031;
  while (codes.has(String(suggested)) && suggested < 1099) suggested += 1;

  const open = (kind) => {
    setForm({ date: today(), amount: "", memo: "", reference: "", from_code: cash[0]?.code || "",
      to_code: cash[1]?.code || "", cash_code: cash[0]?.code || "", kind: "capital" });
    setDialog(kind);
  };
  const set = (k) => (e) => setForm((f) => ({ ...f, [k]: e.target.value }));
  const cashSelect = (key) => (
    <select className={selectCls} value={form[key] || ""} onChange={set(key)}>
      {cash.map((a) => <option key={a.code} value={a.code}>{a.code} {a.name}</option>)}
    </select>
  );
  const common = (
    <>
      <div className="grid grid-cols-2 gap-2">
        <Field label="Date"><Input type="date" value={form.date || ""} onChange={set("date")} /></Field>
        <Field label="Amount"><Input inputMode="decimal" value={form.amount || ""} onChange={set("amount")} /></Field>
      </div>
      <Field label="Note (optional)"><Input value={form.memo || ""} onChange={set("memo")} /></Field>
      <Field label="Reference (optional)"><Input value={form.reference || ""} onChange={set("reference")} /></Field>
    </>
  );

  return (
    <div className="min-h-screen bg-background py-6 px-4 sm:px-6 lg:px-16 xl:px-28">
      <div className="max-w-4xl mx-auto space-y-4">
        <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3">
          <h1 className="text-2xl font-bold text-brand-primary flex items-center gap-2.5">
            Cash &amp; Bank Accounts
          </h1>
          {isAdmin && (
            <div className="flex flex-wrap gap-2">
              <Button size="sm" variant="outline" className="gap-1.5" onClick={() => open("account")}><Plus className="h-4 w-4" /> Add account</Button>
              <Button size="sm" variant="outline" className="gap-1.5" onClick={() => open("transfer")} disabled={cash.length < 2}><ArrowLeftRight className="h-4 w-4" /> Transfer</Button>
              <Button size="sm" className="gap-1.5" onClick={() => open("capital")} disabled={!cash.length}><Banknote className="h-4 w-4" /> Capital / drawing</Button>
            </div>
          )}
        </div>
        <ErrorLine error={error} />

        <Card className="border border-border shadow-sm">
          <CardContent className="p-0">
            <table className="w-full text-sm">
              <tbody>
                {cash.map((a) => (
                  <tr key={a.code} className="border-b border-border">
                    <td className="px-4 py-3 font-mono text-xs text-muted-foreground w-20">{a.code}</td>
                    <td className="px-4 py-3">
                      <Link to={`/accounting/books/ledger/${a.code}`} className="font-medium hover:text-brand-primary hover:underline">{a.name}</Link>
                      {a.description && <p className="text-xs text-muted-foreground">{a.description}</p>}
                    </td>
                    <td className={cn("px-4 py-3 text-right tabular-nums font-semibold", Number(a.balance) < 0 && "text-red-600")}>
                      {fmtMoney(a.balance, currencySymbol)}
                    </td>
                  </tr>
                ))}
                <tr className="bg-muted/50 font-bold">
                  <td /><td className="px-4 py-3">Total cash</td>
                  <td className="px-4 py-3 text-right tabular-nums">{fmtMoney(total, currencySymbol)}</td>
                </tr>
              </tbody>
            </table>
          </CardContent>
        </Card>
        <p className="text-xs text-muted-foreground">
          A negative balance usually means money paid out (loans, expenses) before the opening cash was recorded — add it with “Capital / drawing”.
        </p>
      </div>

      <NewAccountDialog open={dialog === "account"} onOpenChange={(v) => !v && setDialog(null)} onSaved={reload}
        cashOnly suggestedCode={String(suggested)} />

      <FormDialog open={dialog === "transfer"} onOpenChange={(v) => !v && setDialog(null)} title="Transfer between accounts"
        submitLabel="Transfer" onSubmit={async () => { await ReportService.sendBooks("post", "transfers/", form); reload(); }}>
        <div className="grid grid-cols-2 gap-2">
          <Field label="From">{cashSelect("from_code")}</Field>
          <Field label="To">{cashSelect("to_code")}</Field>
        </div>
        {common}
      </FormDialog>

      <FormDialog open={dialog === "capital"} onOpenChange={(v) => !v && setDialog(null)} title="Capital or drawing"
        description="Money the owners put into the business, or take out of it."
        submitLabel="Record" onSubmit={async () => { await ReportService.sendBooks("post", "capital/", form); reload(); }}>
        <div className="grid grid-cols-2 gap-2">
          <Field label="Movement">
            <select className={selectCls} value={form.kind} onChange={set("kind")}>
              <option value="capital">Capital in</option>
              <option value="drawing">Drawing out</option>
            </select>
          </Field>
          <Field label="Account">{cashSelect("cash_code")}</Field>
        </div>
        {common}
      </FormDialog>
    </div>
  );
}
