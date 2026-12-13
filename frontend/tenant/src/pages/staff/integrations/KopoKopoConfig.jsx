import React, { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Switch } from "@/components/ui/switch";
import { Alert, AlertDescription } from "@/components/ui/alert";
import {
  Wallet, Loader2, Check, Copy, CheckCircle2, AlertCircle, X, Pencil, PlugZap, Webhook, Trash2,
} from "lucide-react";
import { cn } from "@/lib/utils";
import { useCurrency } from "@/hooks/useCurrency";
import KopoKopoService from "@/services/api/KopoKopoService";
import ConfirmDialog from "@/components/common/ConfirmDialog";
import BackToIntegrations from "./BackToIntegrations";
import { AmountInput } from "@/components/ui/amount-input";

// Kopo Kopo — an M-Pesa merchant account (till, STK prompts, Send Money).
// Payments through it go through the same matching and books steps as
// M-Pesa; this page only holds the account and its switches.

const errorText = (e, fallback) => {
  const d = e?.response?.data;
  if (!d || typeof d === "string") return fallback;
  if (d.detail) return d.detail;
  const first = Object.entries(d)[0];
  if (!first) return fallback;
  const [key, val] = first;
  return `${key.replace(/_/g, " ")}: ${Array.isArray(val) ? val[0] : val}`;
};

const when = (v) => (v ? new Date(v).toLocaleString("en-KE", { dateStyle: "medium", timeStyle: "short" }) : "—");

function CopyRow({ label, value }) {
  const [copied, setCopied] = useState(false);
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(value || "");
      setCopied(true);
      setTimeout(() => setCopied(false), 1500);
    } catch { /* clipboard blocked */ }
  };
  return (
    <div className="space-y-1">
      <p className="text-[10px] font-bold uppercase tracking-widest text-muted-foreground">{label}</p>
      <div className="flex items-start gap-2">
        <code className="flex-1 text-xs font-mono bg-muted rounded-md px-3 py-2 break-all">{value}</code>
        <Button type="button" variant="outline" size="sm" onClick={copy} className="shrink-0">
          {copied ? <Check className="h-3.5 w-3.5 text-brand-primary" /> : <Copy className="h-3.5 w-3.5" />}
        </Button>
      </div>
    </div>
  );
}

function Toggle({ id, label, help, checked, onChange }) {
  return (
    <div className="flex items-start justify-between gap-4 rounded-lg border border-border px-3 py-2.5">
      <div>
        <Label htmlFor={id} className="text-sm font-medium">{label}</Label>
        {help && <p className="text-xs text-muted-foreground mt-0.5">{help}</p>}
      </div>
      <Switch id={id} checked={!!checked} onCheckedChange={onChange} />
    </div>
  );
}

function SetupForm({ existing, onCancel, onSaved, showToast }) {
  const [form, setForm] = useState(() => ({
    environment: existing?.environment || "sandbox",
    account_type: existing?.account_type || "till",
    client_id: "", client_secret: "", api_key: "",
    till_number: existing?.till_number || "",
    stk_till_number: existing?.stk_till_number || "",
    collections_enabled: existing?.collections_enabled ?? true,
    use_for_stk: existing?.use_for_stk ?? false,
    payouts_enabled: existing?.payouts_enabled ?? false,
    prefer_from_amount: existing?.prefer_from_amount ?? "",
    is_active: existing?.is_active ?? true,
  }));
  const [saving, setSaving] = useState(false);
  const set = (k, v) => setForm((f) => ({ ...f, [k]: v }));
  const saved = existing?.has_credentials || {};

  const save = async (e) => {
    e.preventDefault();
    setSaving(true);
    try {
      const payload = { ...form, prefer_from_amount: form.prefer_from_amount === "" ? null : form.prefer_from_amount };
      const result = await KopoKopoService.saveConfig(payload);
      showToast("success", existing ? "Kopo Kopo details saved." : "Kopo Kopo connected. Test it, then register the webhooks.");
      onSaved(result);
    } catch (err) {
      showToast("error", errorText(err, "Couldn't save the Kopo Kopo details."));
    } finally {
      setSaving(false);
    }
  };

  const secret = (key, label) => (
    <div className="space-y-1.5">
      <Label htmlFor={`k2-${key}`}>{label}{!saved[key] && " *"}</Label>
      <Input id={`k2-${key}`} type="password" autoComplete="off" value={form[key]}
             onChange={(e) => set(key, e.target.value)} className="font-mono"
             placeholder={saved[key] ? "Saved — leave blank to keep" : ""} required={!saved[key]} />
    </div>
  );

  return (
    <Card>
      <CardHeader className="pb-3">
        <CardTitle className="text-base flex items-center gap-2">
          <Wallet className="h-4 w-4 text-brand-primary dark:text-brand-secondary" />
          {existing ? "Edit Kopo Kopo" : "Connect Kopo Kopo"}
        </CardTitle>
        <p className="text-xs text-muted-foreground">
          In Kopo Kopo, open Applications and copy the Client ID, Client Secret and API Key of your Angaba Credit application.
        </p>
      </CardHeader>
      <CardContent>
        <form onSubmit={save} className="space-y-5">
          <div className="grid gap-4 sm:grid-cols-2">
            <div className="space-y-1.5">
              <Label htmlFor="k2-env">Environment</Label>
              <select id="k2-env" value={form.environment} onChange={(e) => set("environment", e.target.value)}
                      className="w-full h-9 rounded-md border border-input bg-background px-3 text-sm">
                <option value="sandbox">Sandbox (testing)</option>
                <option value="live">Live</option>
              </select>
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="k2-type">Clients pay to</Label>
              <select id="k2-type" value={form.account_type} onChange={(e) => set("account_type", e.target.value)}
                      className="w-full h-9 rounded-md border border-input bg-background px-3 text-sm">
                <option value="till">Till (Buy Goods)</option>
                <option value="paybill">Paybill</option>
              </select>
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="k2-till">{form.account_type === "paybill" ? "Paybill's till number from Kopo Kopo *" : "Till number *"}</Label>
              <Input id="k2-till" value={form.till_number} onChange={(e) => set("till_number", e.target.value)}
                     className="font-mono" required placeholder="e.g. 5555555" />
            </div>
            {secret("client_id", "Client ID")}
            {secret("client_secret", "Client Secret")}
            {secret("api_key", "API Key")}
            <div className="space-y-1.5">
              <Label htmlFor="k2-stktill">
                Online Payments Account (for prompts){form.account_type === "paybill" && form.use_for_stk && " *"}
              </Label>
              <Input id="k2-stktill" value={form.stk_till_number} onChange={(e) => set("stk_till_number", e.target.value)}
                     className="font-mono"
                     placeholder={form.account_type === "paybill" ? "Needed for prompts — a paybill can't take them" : "Only if Kopo Kopo gave you a K-number"} />
            </div>
          </div>

          <div className="grid gap-3 sm:grid-cols-2">
            <Toggle id="k2-coll" label="Post till payments to loans" checked={form.collections_enabled}
                    onChange={(v) => set("collections_enabled", v)}
                    help={form.account_type === "paybill"
                      ? "Matched by the account the client types (loan number, ID or phone), else their number. Others wait in Reconciliation."
                      : "Matched by the number the client pays from. Others wait in Reconciliation."} />
            <Toggle id="k2-stk" label="Send repayment prompts through Kopo Kopo" checked={form.use_for_stk}
                    onChange={(v) => set("use_for_stk", v)}
                    help="Staff, app and USSD prompts go to your Kopo Kopo till instead of M-Pesa." />
            <Toggle id="k2-pay" label="Send loans through Kopo Kopo" checked={form.payouts_enabled}
                    onChange={(v) => set("payouts_enabled", v)}
                    help="Adds Kopo Kopo to the disburse dialog: to the borrower's M-Pesa, or a school or supplier paybill/till." />
            <Toggle id="k2-active" label="Integration on" checked={form.is_active}
                    onChange={(v) => set("is_active", v)} help="Switch off to pause Kopo Kopo without losing the setup." />
          </div>

          {form.payouts_enabled && (
            <div className="space-y-1.5 max-w-sm">
              <Label htmlFor="k2-prefer">Pick Kopo Kopo for loans from (KSh)</Label>
              <AmountInput id="k2-prefer" min="0" step="1" value={form.prefer_from_amount ?? ""}
                     onChange={(e) => set("prefer_from_amount", e.target.value)} placeholder="Leave blank to always pick M-Pesa" />
              <p className="text-xs text-muted-foreground">
                Kopo Kopo charges a flat KSh 50 per payment, cheaper than Safaricom only on bigger loans. Staff can still change it per loan.
              </p>
            </div>
          )}

          <div className="flex gap-2 justify-end">
            {onCancel && <Button type="button" variant="outline" onClick={onCancel}>Cancel</Button>}
            <Button type="submit" disabled={saving} className="bg-brand-primary hover:bg-brand-primary/90 text-white">
              {saving && <Loader2 className="h-4 w-4 mr-2 animate-spin" />} Save
            </Button>
          </div>
        </form>
      </CardContent>
    </Card>
  );
}

function DataTable({ columns, rows, empty }) {
  return (
    <div className="overflow-x-auto rounded-lg border border-border">
      <table className="w-full text-sm">
        <thead>
          <tr className="bg-brand-primary text-white">
            {columns.map((c) => (
              <th key={c.key} className={cn("px-3 py-2 text-left text-xs font-semibold whitespace-nowrap", c.right && "text-right")}>{c.label}</th>
            ))}
          </tr>
        </thead>
        <tbody className="divide-y divide-border">
          {rows.length === 0 ? (
            <tr><td colSpan={columns.length} className="px-3 py-8 text-center text-xs text-muted-foreground">{empty}</td></tr>
          ) : rows.map((r) => (
            <tr key={r.id} className="hover:bg-muted/50">
              {columns.map((c) => (
                <td key={c.key} className={cn("px-3 py-2 text-xs whitespace-nowrap", c.right && "text-right")}>
                  {c.render ? c.render(r) : r[c.key]}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function ResolvePayout({ payout, onDone, showToast, fmt }) {
  const [outcome, setOutcome] = useState(null);
  const [receipt, setReceipt] = useState("");
  const [busy, setBusy] = useState(false);

  const submit = async () => {
    setBusy(true);
    try {
      await KopoKopoService.resolvePayout(payout.id, {
        outcome, receipt: outcome === "completed" ? receipt.trim() : "", note: "Checked Kopo Kopo dashboard",
      });
      showToast("success", outcome === "completed" ? "Marked paid — the loan is now active." : "Marked not paid — the loan can be retried.");
      setOutcome(null);
      onDone();
    } catch (e) {
      showToast("error", errorText(e, "Couldn't update the payout."));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="flex gap-1.5 justify-end">
      <Button size="sm" variant="outline" onClick={() => { setReceipt(""); setOutcome("completed"); }}>Paid</Button>
      <Button size="sm" variant="outline" onClick={() => setOutcome("failed")} className="text-red-600">Not paid</Button>
      <ConfirmDialog
        open={outcome === "completed"} onOpenChange={(v) => !v && setOutcome(null)} loading={busy}
        confirmLabel="Mark paid" onConfirm={submit} confirmDisabled={!receipt.trim()}
        title={`Mark loan ${payout.loan} as paid?`}
        description={`Only if ${fmt(payout.amount)} to ${payout.to} shows as sent in your Kopo Kopo dashboard. The loan goes active and its schedule starts today.`}
      >
        <div className="space-y-1.5">
          <Label htmlFor={`k2ref-${payout.id}`}>M-Pesa reference from Kopo Kopo *</Label>
          <Input id={`k2ref-${payout.id}`} value={receipt} onChange={(e) => setReceipt(e.target.value)}
                 className="font-mono" placeholder="e.g. QCL160124A7" autoFocus />
        </div>
      </ConfirmDialog>
      <ConfirmDialog
        open={outcome === "failed"} onOpenChange={(v) => !v && setOutcome(null)} loading={busy}
        tone="danger" confirmLabel="Mark not paid" onConfirm={submit}
        title={`Mark loan ${payout.loan} as not paid?`}
        description="Only if Kopo Kopo shows the payment did NOT go out. The loan moves to Disbursement failed and can be retried — if the money did leave, a retry pays it twice."
      />
    </div>
  );
}

const STATUS_STYLE = {
  posted: "text-brand-primary dark:text-brand-secondary",
  unmatched: "text-amber-600",
  received: "text-muted-foreground",
};

const KopoKopoConfig = () => {
  const { fmt } = useCurrency();
  const [config, setConfig] = useState(null);
  const [loading, setLoading] = useState(true);
  const [editing, setEditing] = useState(false);
  const [payments, setPayments] = useState([]);
  const [payouts, setPayouts] = useState([]);
  const [busy, setBusy] = useState(null);       // "test" | "hooks" | "remove"
  const [confirmRemove, setConfirmRemove] = useState(false);
  const [toast, setToast] = useState(null);

  const showToast = (type, message) => {
    setToast({ type, message });
    setTimeout(() => setToast(null), type === "error" ? 9000 : 4000);
  };

  const loadActivity = () => {
    KopoKopoService.getPayments().then(setPayments).catch(() => setPayments([]));
    KopoKopoService.getPayouts({ open: 1 }).then(setPayouts).catch(() => setPayouts([]));
  };

  useEffect(() => {
    KopoKopoService.getConfig()
      .then((c) => { setConfig(c); if (c) loadActivity(); })
      .catch((e) => showToast("error", errorText(e, "Couldn't load Kopo Kopo.")))
      .finally(() => setLoading(false));
  }, []);

  const run = async (kind, fn, okMessage) => {
    setBusy(kind);
    try {
      const res = await fn();
      if (res?.config) setConfig(res.config);
      showToast("success", res?.detail || okMessage);
    } catch (e) {
      const data = e?.response?.data;
      if (data?.config) setConfig(data.config);
      showToast("error", errorText(e, "Kopo Kopo didn't accept that."));
    } finally {
      setBusy(null);
    }
  };

  const remove = async () => {
    setBusy("remove");
    try {
      await KopoKopoService.removeConfig();
      setConfig(null);
      setConfirmRemove(false);
      showToast("success", "Kopo Kopo disconnected.");
    } catch (e) {
      showToast("error", errorText(e, "Couldn't disconnect Kopo Kopo."));
    } finally {
      setBusy(null);
    }
  };

  // Kopo Kopo hasn't confirmed these for over 10 minutes — staff check the dashboard.
  const stuck = payouts.filter((p) => Date.now() - new Date(p.created_at).getTime() > 10 * 60 * 1000);

  if (loading) {
    return (
      <div className="flex h-[60vh] items-center justify-center">
        <Loader2 className="h-7 w-7 animate-spin text-brand-primary" />
      </div>
    );
  }

  return (
    <div className="min-h-screen bg-background p-6 md:p-10">
      {toast && (
        <div className="fixed top-6 right-6 z-[100]">
          <Alert className={cn("flex items-center gap-3 shadow-xl border-l-4 min-w-[320px] bg-card",
            toast.type === "success" ? "border-l-brand-primary" : "border-l-red-500")}>
            {toast.type === "success" ? <CheckCircle2 className="h-5 w-5 text-brand-primary" /> : <AlertCircle className="h-5 w-5 text-red-600" />}
            <AlertDescription className="flex-1 font-medium">{toast.message}</AlertDescription>
            <Button variant="ghost" size="sm" onClick={() => setToast(null)} className="h-6 w-6 p-0"><X className="h-4 w-4" /></Button>
          </Alert>
        </div>
      )}

      <div className="max-w-6xl mx-auto space-y-6">
        <BackToIntegrations section="payments" />
        <div className="border-b border-border pb-6">
          <h1 className="text-2xl font-bold text-foreground">Kopo Kopo</h1>
          <p className="text-sm text-muted-foreground mt-1">
            Till payments posted to loans, repayment prompts, and loans sent through your Kopo Kopo account
          </p>
        </div>

        {(!config || editing) && (
          <SetupForm existing={config} onCancel={config ? () => setEditing(false) : null}
                     onSaved={(c) => { setConfig(c); setEditing(false); loadActivity(); }} showToast={showToast} />
        )}

        {config && !editing && (
          <Card>
            <CardHeader className="pb-3">
              <div className="flex flex-wrap items-start justify-between gap-3">
                <CardTitle className="text-base flex items-center gap-2">
                  <Wallet className="h-4 w-4 text-brand-primary dark:text-brand-secondary" />
                  {config.account_type === "paybill" ? "Paybill" : "Till"} <span className="font-mono">{config.till_number}</span>
                  <span className={cn("text-[10px] font-semibold rounded-full px-2 py-0.5",
                    config.environment === "live" ? "bg-brand-primary text-white" : "bg-amber-100 text-amber-700")}>
                    {config.environment === "live" ? "Live" : "Sandbox"}
                  </span>
                  {!config.is_active && <span className="text-[10px] font-semibold rounded-full px-2 py-0.5 bg-muted text-muted-foreground">Off</span>}
                </CardTitle>
                <div className="flex flex-wrap gap-2">
                  <Button size="sm" variant="outline" disabled={!!busy}
                          onClick={() => run("test", KopoKopoService.testConnection, "Connected to Kopo Kopo.")}>
                    {busy === "test" ? <Loader2 className="h-3.5 w-3.5 mr-1.5 animate-spin" /> : <PlugZap className="h-3.5 w-3.5 mr-1.5" />}
                    Test connection
                  </Button>
                  <Button size="sm" variant="outline" disabled={!!busy}
                          onClick={() => run("hooks", KopoKopoService.registerWebhooks, "Webhooks registered.")}>
                    {busy === "hooks" ? <Loader2 className="h-3.5 w-3.5 mr-1.5 animate-spin" /> : <Webhook className="h-3.5 w-3.5 mr-1.5" />}
                    {config.webhooks_registered_at ? "Register webhooks again" : "Register webhooks"}
                  </Button>
                  <Button size="sm" variant="outline" onClick={() => setEditing(true)}>
                    <Pencil className="h-3.5 w-3.5 mr-1.5" /> Edit
                  </Button>
                  <Button size="sm" variant="outline" className="text-red-600" onClick={() => setConfirmRemove(true)}>
                    <Trash2 className="h-3.5 w-3.5" />
                  </Button>
                </div>
              </div>
            </CardHeader>
            <CardContent className="space-y-5">
              {!config.webhooks_registered_at && (
                <div className="rounded-lg border border-amber-300 bg-amber-50 dark:bg-amber-950/30 px-4 py-3 text-xs text-amber-800 dark:text-amber-300">
                  Kopo Kopo won't tell the system about till payments until you click <strong>Register webhooks</strong>.
                </div>
              )}
              <div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-4 text-xs">
                {[
                  ["Till payments to loans", config.collections_enabled],
                  ["Repayment prompts", config.use_for_stk],
                  ["Loans sent", config.payouts_enabled],
                  ["Webhooks", !!config.webhooks_registered_at],
                ].map(([label, on]) => (
                  <div key={label} className="flex items-center gap-1.5">
                    {on ? <CheckCircle2 className="h-3.5 w-3.5 text-brand-primary dark:text-brand-secondary" />
                        : <X className="h-3.5 w-3.5 text-muted-foreground" />}
                    <span className={on ? "text-foreground" : "text-muted-foreground"}>{label}</span>
                  </div>
                ))}
              </div>
              {config.payouts_enabled && config.prefer_from_amount && (
                <p className="text-xs text-muted-foreground">
                  The disburse dialog picks Kopo Kopo for loans of {fmt(config.prefer_from_amount)} and above.
                </p>
              )}
              <div className="space-y-3">
                <p className="text-xs text-muted-foreground">
                  The system registers and sends these itself. Copy them only if Kopo Kopo's application form asks for callback URLs.
                </p>
                <div className="grid gap-3 md:grid-cols-3">
                  <CopyRow label="Till payments" value={config.callback_urls?.payments} />
                  <CopyRow label="Repayment prompts" value={config.callback_urls?.stk} />
                  <CopyRow label="Loans sent" value={config.callback_urls?.payout} />
                </div>
              </div>
            </CardContent>
            <ConfirmDialog
              open={confirmRemove} onOpenChange={setConfirmRemove} loading={busy === "remove"}
              tone="danger" confirmLabel="Disconnect" onConfirm={remove}
              title="Disconnect Kopo Kopo?"
              description="Till payments stop posting to loans and Kopo Kopo disappears from the disburse dialog. Payments already received stay in your records."
            />
          </Card>
        )}

        {config && stuck.length > 0 && (
          <Card className="border-amber-300">
            <CardHeader className="pb-3">
              <CardTitle className="text-base flex items-center gap-2">
                <AlertCircle className="h-4 w-4 text-amber-600" />
                Loans to check in Kopo Kopo
              </CardTitle>
              <p className="text-xs text-muted-foreground">
                Kopo Kopo hasn't confirmed these. Find them in your Kopo Kopo dashboard, then mark each one.
              </p>
            </CardHeader>
            <CardContent>
              <DataTable empty="" rows={stuck} columns={[
                { key: "loan", label: "Loan", render: (r) => <Link className="text-brand-primary hover:underline" to={`/loan-applications/${r.loan_id}`}>{r.loan}</Link> },
                { key: "to", label: "To" },
                { key: "amount", label: "Amount", right: true, render: (r) => fmt(r.amount) },
                { key: "created_at", label: "Sent", render: (r) => when(r.created_at) },
                { key: "message", label: "Note", render: (r) => <span className="text-muted-foreground">{r.message || "—"}</span> },
                { key: "act", label: "", right: true, render: (r) => <ResolvePayout payout={r} onDone={loadActivity} showToast={showToast} fmt={fmt} /> },
              ]} />
            </CardContent>
          </Card>
        )}

        {config && (
          <Card>
            <CardHeader className="pb-3">
              <CardTitle className="text-base">Recent payments</CardTitle>
            </CardHeader>
            <CardContent>
              <DataTable empty="No payments yet." rows={payments} columns={[
                { key: "received_at", label: "Received", render: (r) => when(r.received_at) },
                { key: "receipt", label: "M-Pesa ref", render: (r) => <span className="font-mono">{r.receipt}</span> },
                { key: "payer", label: "Paid by", render: (r) => r.payer || r.phone || "—" },
                ...(config.account_type === "paybill"
                  ? [{ key: "account", label: "Account", render: (r) => <span className="font-mono">{r.account || "—"}</span> }]
                  : []),
                { key: "amount", label: "Amount", right: true, render: (r) => fmt(r.amount) },
                { key: "loan", label: "Loan", render: (r) => r.loan || "—" },
                { key: "status", label: "Status", render: (r) => (
                  <span className={cn("font-semibold capitalize", STATUS_STYLE[r.status])}>{r.status}</span>) },
              ]} />
              <p className="text-xs text-muted-foreground mt-3">
                Payments we couldn't match wait in{" "}
                <Link to="/finance/reconciliation" className="text-brand-primary hover:underline">Reconciliation</Link>.
              </p>
            </CardContent>
          </Card>
        )}
      </div>
    </div>
  );
};

export default KopoKopoConfig;
