import React, { useEffect, useMemo, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Switch } from "@/components/ui/switch";
import { Alert, AlertDescription } from "@/components/ui/alert";
import {
  Building2, Plus, Loader2, Check, Copy, CheckCircle2, AlertCircle, X, Pencil, PlugZap,
  RefreshCw, ListChecks, Trash2, Minus, FlaskConical, ShieldCheck, ChevronDown, Search, Send, Smartphone, Layers,
} from "lucide-react";
import { cn } from "@/lib/utils";
import { useCurrency } from "@/hooks/useCurrency";
import BankingService from "@/services/api/BankingService";
import ConfirmDialog from "@/components/common/ConfirmDialog";
import BackToIntegrations from "./BackToIntegrations";
import SupportService from "@/services/api/support.service";
import { useAuth } from "@/hooks/auth/useAuth";
import { useLocalization } from "@/contexts/localization/LocalizationContext";

// Bank & mobile money integrations — one page for every bank and payment API
// (MTN MoMo, Centenary, Equity…). The list and each provider's setup fields
// come from the backend (banking.providers), so a lender only ever sees the
// fields for the one they picked.

const KINDS = [
  { kind: "mobile_money", label: "Mobile money", icon: Smartphone },
  { kind: "bank", label: "Banks", icon: Building2 },
  { kind: "aggregator", label: "Payment aggregators", icon: Layers },
];
const kindIcon = (kind) => KINDS.find((k) => k.kind === kind)?.icon || Building2;

const errorText = (e, fallback) => {
  const d = e?.response?.data;
  if (!d) return fallback;
  if (typeof d === "string") return fallback;
  if (d.detail) return d.detail;
  const first = Object.entries(d)[0];
  if (!first) return fallback;
  const [key, val] = first;
  if (val && typeof val === "object" && !Array.isArray(val)) {
    const [k2, v2] = Object.entries(val)[0] || [];
    return `${k2}: ${Array.isArray(v2) ? v2[0] : v2}`;
  }
  return `${key.replace(/_/g, " ")}: ${Array.isArray(val) ? val[0] : val}`;
};

const CAPABILITY_LABELS = {
  collections: "Repayments posted automatically",
  collections_request: "Payment prompts to clients' phones",
  payout_mobile: "Loans to mobile money",
  payout_bank: "Loans to any bank",
};

function CopyRow({ label, value, mono = true, multiline = false, action = null }) {
  const [copied, setCopied] = useState(false);
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(value || "");
      setCopied(true);
      setTimeout(() => setCopied(false), 1500);
    } catch { /* clipboard blocked */ }
  };
  return (
    <div className="flex items-start gap-3 py-2">
      <span className="w-24 shrink-0 pt-1 text-xs text-muted-foreground">{label}</span>
      {multiline ? (
        <pre className="flex-1 min-w-0 text-[11px] font-mono whitespace-pre-wrap break-all max-h-32 overflow-auto pt-1">{value}</pre>
      ) : (
        <code className={cn("flex-1 min-w-0 text-xs break-all pt-1", mono && "font-mono")}>{value}</code>
      )}
      {action}
      <Button type="button" variant="ghost" size="sm" onClick={copy} className="h-7 w-7 p-0 shrink-0" aria-label={`Copy ${label}`}>
        {copied ? <Check className="h-3.5 w-3.5 text-brand-primary" /> : <Copy className="h-3.5 w-3.5 text-muted-foreground" />}
      </Button>
    </div>
  );
}

// One short line per bank for the picker: what it can do, from its capabilities.
function bankSummary(p) {
  if (!p.available) return "We connect it for you";
  const caps = p.capabilities || [];
  const parts = [];
  if (caps.includes("collections") || caps.includes("collections_poll")) parts.push("Repayments");
  if (caps.includes("collections_request")) parts.push("Payment prompts");
  const mobile = caps.includes("payout_mobile");
  const bank = caps.includes("payout_bank");
  if (mobile && bank) parts.push("Mobile money & bank payouts");
  else if (mobile) parts.push("Mobile money payouts");
  else if (bank) parts.push("Bank payouts");
  return parts.join(" · ");
}

function ConnectionForm({ providers, existing, initial = "", onCancel, onSaved, showToast }) {
  const [provider, setProvider] = useState(existing?.provider || "");
  const [form, setForm] = useState(() => ({
    label: existing?.label || "",
    account_number: existing?.account_number || "",
    account_name: existing?.account_name || "",
    short_code: existing?.short_code || "",
    collections_enabled: existing?.collections_enabled ?? true,
    payouts_enabled: existing?.payouts_enabled ?? false,
  }));
  const [creds, setCreds] = useState(existing?.credentials || {});
  const [saving, setSaving] = useState(false);
  const [query, setQuery] = useState("");
  const [requested, setRequested] = useState(null);   // a directory bank to ask us to connect
  const [requestNote, setRequestNote] = useState("");
  const [requesting, setRequesting] = useState(false);
  const [requestSent, setRequestSent] = useState(false);
  const { user } = useAuth();
  const { countryCode } = useLocalization();

  // The lender's country first (live ones first), then other live ones, then the rest A–Z;
  // grouped as mobile money, banks, aggregators.
  const groups = useMemo(() => {
    const q = query.trim().toLowerCase();
    const mine = (p) => (p.countries || []).includes(countryCode);
    const rank = (p) => (mine(p) ? (p.available ? 0 : 1) : p.available ? 2 : 3);
    const sorted = providers
      .filter((p) => !q || p.name.toLowerCase().includes(q) || (p.short_name || "").toLowerCase().includes(q))
      .sort((a, b) => rank(a) - rank(b) || a.name.localeCompare(b.name));
    return KINDS.map((k) => ({ ...k, items: sorted.filter((p) => (p.kind || "bank") === k.kind) }))
      .filter((g) => g.items.length);
  }, [providers, query, countryCode]);

  const sendRequest = async () => {
    setRequesting(true);
    try {
      const who = [user?.first_name, user?.last_name].filter(Boolean).join(" ") || user?.email || "Lender";
      await SupportService.createTicket({
        name: who,
        email: user?.email || "",
        subject: `Bank connection request: ${requested.name}`,
        description: `Please connect ${requested.name} (${countryCode || "country not set"}) for automatic repayments and payouts.`
          + (requestNote.trim() ? `\n\nNotes: ${requestNote.trim()}` : ""),
        category: "feature",
        priority: "medium",
      });
      setRequestSent(true);
    } catch (err) {
      showToast("error", errorText(err, "Couldn't send the request. Try again or contact support."));
    } finally {
      setRequesting(false);
    }
  };

  // Opened from "Add payment provider" (?provider=mtn_momo): go straight to it.
  useEffect(() => {
    if (existing || !initial) return;
    const p = providers.find((x) => x.key === initial);
    if (p) pick(p);
  }, [initial, providers]); // eslint-disable-line react-hooks/exhaustive-deps

  const spec = providers.find((p) => p.key === provider);
  // A business short code (CODE#ref) only means something where clients pay into the account themselves.
  const usesShortCode = spec && (spec.capabilities.includes("collections") || spec.capabilities.includes("collections_poll"));
  const isMobile = spec?.kind === "mobile_money";
  const canPay = spec && (spec.capabilities.includes("payout_mobile") || spec.capabilities.includes("payout_bank"));
  const [showMore, setShowMore] = useState(false);
  const mainFields = spec ? spec.fields.filter((f) => !f.advanced) : [];
  const moreFields = spec ? spec.fields.filter((f) => f.advanced) : [];
  const setCred = (key, value) => setCreds((c) => ({ ...c, [key]: value }));
  const masked = (key) => /^•+$/.test(creds[key] || "");

  const renderField = (f) => (
    <div key={f.key} className={cn("space-y-1.5 min-w-0", f.type === "pem" && "sm:col-span-1")}>
      <Label htmlFor={`cred-${f.key}`}>{f.label}{f.required && " *"}</Label>
      {f.type === "choice" ? (
        <select
          id={`cred-${f.key}`} value={creds[f.key] || f.default || ""}
          onChange={(e) => setCred(f.key, e.target.value)}
          className="flex h-9 w-full rounded-md border border-input bg-background px-3 text-sm"
        >
          {f.choices.map((c) => <option key={c.value} value={c.value}>{c.label}</option>)}
        </select>
      ) : f.type === "pem" ? (
        <textarea
          id={`cred-${f.key}`} rows={2} spellCheck={false} autoComplete="off"
          value={masked(f.key) ? "" : (creds[f.key] || "")}
          onChange={(e) => setCred(f.key, e.target.value)}
          placeholder={existing && masked(f.key) ? "Saved — paste a new one to replace it" : "Paste -----BEGIN ...-----"}
          className="flex w-full rounded-md border border-input bg-background px-3 py-1.5 text-[11px] font-mono resize-y"
        />
      ) : (
        <Input
          id={`cred-${f.key}`} type={f.type === "secret" ? "password" : "text"} autoComplete="off"
          value={creds[f.key] || ""}
          onFocus={() => f.type === "secret" && masked(f.key) && setCred(f.key, "")}
          onChange={(e) => setCred(f.key, e.target.value)}
          placeholder={f.type === "secret" && existing ? "Leave blank to keep the saved value" : ""}
        />
      )}
      {f.help && <p className="text-[11px] text-muted-foreground truncate" title={f.help}>{f.help}</p>}
    </div>
  );

  const pick = (p) => {
    if (existing) return;
    if (!p.available) {
      setRequested(p); setRequestSent(false); setRequestNote("");
      return;
    }
    setProvider(p.key);
    setCreds(Object.fromEntries(p.fields.map((f) => [f.key, f.default || ""])));
  };

  const set = (k, v) => setForm((f) => ({ ...f, [k]: v }));

  const save = async (e) => {
    e.preventDefault();
    setSaving(true);
    try {
      const payload = { ...form, credentials: creds };
      const saved = existing
        ? await BankingService.updateConnection(existing.id, payload)
        : await BankingService.createConnection({ ...payload, provider });
      showToast("success", existing ? "Account updated." : "Account connected. Finish the setup below.");
      onSaved(saved);
    } catch (err) {
      showToast("error", errorText(err, "Couldn't save the account."));
    } finally {
      setSaving(false);
    }
  };

  return (
    <Card>
      <CardHeader className="pb-3">
        <CardTitle className="text-base flex items-center gap-2">
          <Building2 className="h-4 w-4 text-brand-primary dark:text-brand-secondary" />
          {existing ? `Edit ${existing.provider_name}` : "Connect a bank or mobile money account"}
        </CardTitle>
      </CardHeader>
      <CardContent>
        <form onSubmit={save} className="space-y-6">
          {/* 1. Choose the bank */}
          <div className="space-y-2">
            <Label>Provider</Label>
            {spec ? (
              // Chosen: just this bank, one compact row.
              <div className="flex items-center gap-3 rounded-lg border border-brand-primary ring-1 ring-brand-primary px-3 py-2">
                <span className="h-3.5 w-3.5 rounded-full border-2 border-brand-primary bg-brand-primary shrink-0" />
                <span className="text-sm font-semibold text-foreground shrink-0">{spec.short_name}</span>
                <span className="text-[11px] text-muted-foreground truncate" title={spec.description}>
                  {spec.description}
                </span>
                {!existing && (
                  <Button type="button" variant="ghost" size="sm" onClick={() => setProvider("")}
                          className="ml-auto h-7 px-2 text-xs shrink-0">
                    Change
                  </Button>
                )}
              </div>
            ) : (
              requested ? (
                // A bank we connect on request.
                <div className="rounded-lg border border-border p-4 space-y-3">
                  <div className="flex items-center gap-2">
                    <Building2 className="h-4 w-4 text-brand-primary dark:text-brand-secondary" />
                    <span className="text-sm font-semibold text-foreground">{requested.name}</span>
                    <Button type="button" variant="ghost" size="sm" onClick={() => setRequested(null)}
                            className="ml-auto h-7 px-2 text-xs">Change</Button>
                  </div>
                  {requestSent ? (
                    <p className="flex items-center gap-2 text-sm text-foreground">
                      <CheckCircle2 className="h-4 w-4 text-brand-primary dark:text-brand-secondary" />
                      Request sent. Our team will contact you to connect {requested.short_name || requested.name}.
                    </p>
                  ) : (
                    <>
                      <p className="text-sm text-muted-foreground">
                        We connect {requested.short_name || requested.name} for you with your bank: repayments posted
                        automatically and loan payouts from your account. Send a request and our team will get in touch.
                      </p>
                      <textarea rows={2} value={requestNote} onChange={(e) => setRequestNote(e.target.value)}
                        placeholder="Optional: your account type, branch or a contact at the bank"
                        className="flex w-full rounded-md border border-input bg-background px-3 py-2 text-sm resize-y" />
                      <Button type="button" onClick={sendRequest} disabled={requesting}>
                        {requesting ? <Loader2 className="h-4 w-4 mr-2 animate-spin" /> : <Send className="h-4 w-4 mr-2" />}
                        Send request
                      </Button>
                    </>
                  )}
                </div>
              ) : (
              <div className="space-y-2">
                <div className="relative">
                  <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-muted-foreground" />
                  <Input value={query} onChange={(e) => setQuery(e.target.value)} placeholder="Search MTN, Centenary, Stanbic, Equity…"
                         className="pl-9" />
                </div>
                <div role="radiogroup" className="max-h-96 space-y-4 overflow-y-auto pr-1">
                {groups.map((g) => (
                  <section key={g.kind} className="space-y-2">
                    <h3 className="text-[11px] font-semibold tracking-wide text-muted-foreground">{g.label}</h3>
                    <div className="grid gap-2 grid-cols-2 sm:grid-cols-3">
                      {g.items.map((p) => (
                        <button
                          key={p.key} type="button" role="radio" aria-checked={false}
                          onClick={() => pick(p)} title={p.description || p.name}
                          className="text-left rounded-lg border border-border px-3 py-2 transition-colors hover:border-brand-primary/60"
                        >
                          <div className="flex items-center gap-2">
                            <span className="h-3 w-3 rounded-full border-2 border-muted-foreground/40 shrink-0" />
                            <span className="text-sm font-semibold text-foreground truncate">{p.short_name}</span>
                          </div>
                          <p className="text-[10px] text-muted-foreground mt-0.5 truncate">{bankSummary(p)}</p>
                        </button>
                      ))}
                    </div>
                  </section>
                ))}
                {groups.length === 0 && (
                  <p className="py-4 text-center text-sm text-muted-foreground">
                    Nothing matches. Pick a close one and tell us yours in the request.
                  </p>
                )}
                </div>
              </div>
              )
            )}
          </div>

          {spec && (
            <>
              {/* 2. The account (same for every bank) */}
              <div className="grid gap-4 sm:grid-cols-2">
                <div className="space-y-1.5">
                  <Label htmlFor="account_number">{isMobile ? "Account / merchant number *" : "Account number *"}</Label>
                  <Input id="account_number" value={form.account_number} required
                         onChange={(e) => set("account_number", e.target.value)}
                         placeholder={isMobile ? "Your MoMo merchant or business number" : "e.g. 3100012345"} />
                </div>
                <div className="space-y-1.5">
                  <Label htmlFor="account_name">Account name</Label>
                  <Input id="account_name" value={form.account_name}
                         onChange={(e) => set("account_name", e.target.value)} placeholder="As registered with the provider" />
                </div>
              </div>

              {/* 3. This bank's own settings; rarely changed ones under "More settings" */}
              {/* One grid: plain fields, then the short code, then the PEM boxes side by side. */}
              <div className="space-y-3">
                <p className="text-sm font-semibold text-foreground">{spec.short_name} settings</p>
                <div className="grid gap-x-4 gap-y-3 sm:grid-cols-2">
                  {mainFields.filter((f) => f.type !== "pem").map(renderField)}
                  {usesShortCode && <div className="space-y-1.5 min-w-0">
                    <Label htmlFor="short_code">Business short code</Label>
                    <Input id="short_code" value={form.short_code}
                           onChange={(e) => set("short_code", e.target.value)} placeholder="e.g. MINT" />
                    <p className="text-[11px] text-muted-foreground truncate">
                      Clients pay with <span className="font-mono">{(form.short_code || "CODE").toUpperCase()}#&lt;ID or loan number&gt;</span>
                    </p>
                  </div>}
                  {mainFields.filter((f) => f.type === "pem").map(renderField)}
                </div>
              </div>

              <div className="rounded-lg border border-border">
                <button type="button" onClick={() => setShowMore((v) => !v)}
                        className="flex w-full items-center gap-2 px-3 py-2 text-xs font-medium text-muted-foreground hover:text-brand-primary dark:hover:text-brand-secondary">
                  <ChevronDown className={cn("h-3.5 w-3.5 transition-transform", showMore && "rotate-180")} />
                  More settings
                  <span className="font-normal">· label{moreFields.map((f) => `, ${f.label.toLowerCase()}`).join("")}</span>
                </button>
                {showMore && (
                  <div className="grid gap-x-4 gap-y-3 border-t border-border p-3 sm:grid-cols-2">
                    <div className="space-y-1.5">
                      <Label htmlFor="label">Label</Label>
                      <Input id="label" value={form.label} onChange={(e) => set("label", e.target.value)}
                             placeholder={spec.short_name} />
                      <p className="text-[11px] text-muted-foreground truncate">Name staff see for this account</p>
                    </div>
                    {moreFields.map(renderField)}
                  </div>
                )}
              </div>

              {/* 4. What it's used for */}
              <div className="space-y-3">
                <label className="flex items-center justify-between gap-4 rounded-lg border border-border p-3">
                  <span>
                    <span className="text-sm font-medium text-foreground block">
                      {spec.capabilities.includes("collections_request") ? "Take repayments with payment prompts" : "Post repayments automatically"}
                    </span>
                    <span className="text-[11px] text-muted-foreground">
                      {spec.capabilities.includes("collections_request")
                        ? "Adds the prompt to the loan page. Paid prompts post to the loan once the provider confirms them."
                        : "Payments that match a client go to their loan; the rest wait in Reconciliation."}
                    </span>
                  </span>
                  <Switch checked={form.collections_enabled} onCheckedChange={(v) => set("collections_enabled", v)} />
                </label>
                {canPay && (
                  <label className="flex items-center justify-between gap-4 rounded-lg border border-border p-3">
                    <span>
                      <span className="text-sm font-medium text-foreground block">Send loans from this account</span>
                      <span className="text-[11px] text-muted-foreground">Adds this account to Auto Disburse. Approval, maker-checker, the daily cap and the payout code still apply.</span>
                    </span>
                    <Switch checked={form.payouts_enabled} onCheckedChange={(v) => set("payouts_enabled", v)} />
                  </label>
                )}
              </div>
            </>
          )}

          <div className="flex justify-end gap-2">
            <Button type="button" variant="outline" onClick={onCancel} disabled={saving}>Cancel</Button>
            <Button type="submit" disabled={!spec || saving} className="bg-brand-primary hover:bg-brand-primary/90 text-white">
              {saving ? <Loader2 className="h-4 w-4 mr-2 animate-spin" /> : <Check className="h-4 w-4 mr-2" />}
              {existing ? "Save changes" : "Connect"}
            </Button>
          </div>
        </form>
      </CardContent>
    </Card>
  );
}

// On/off + sandbox/live, sitting in the dark green card header.
function HeaderStatus({ conn }) {
  // Equity calls its test environment "sandbox", Absa "ppe" (pre-production).
  const sandbox = ["sandbox", "ppe"].includes(conn.credentials?.environment);
  return (
    <span className="flex items-center gap-3 text-[11px] font-medium text-white/80">
      <span className="flex items-center gap-1.5">
        <span className={cn("h-1.5 w-1.5 rounded-full", conn.is_active ? "bg-brand-secondary" : "bg-white/40")} />
        {conn.is_active ? "Active" : "Switched off"}
      </span>
      <span className="flex items-center gap-1">
        {sandbox ? <FlaskConical className="h-3 w-3" /> : <ShieldCheck className="h-3 w-3" />}
        {sandbox ? "Sandbox" : "Live"}
      </span>
    </span>
  );
}

// What the account is used for — a row in the card body.
function UsedFor({ conn }) {
  const canPay = (conn.capabilities || []).some((c) => c.startsWith("payout_"));
  const Use = ({ on, label }) => (
    <span className={cn("flex items-center gap-1", on ? "text-foreground" : "text-muted-foreground")}>
      {on ? <Check className="h-3 w-3 text-brand-primary dark:text-brand-secondary" /> : <Minus className="h-3 w-3" />}
      {label}
    </span>
  );
  return (
    <div className="flex items-center gap-3 py-2">
      <span className="w-24 shrink-0 text-xs text-muted-foreground">Used for</span>
      <div className="flex flex-wrap items-center gap-x-4 gap-y-1 text-xs">
        <Use on={conn.collections_enabled} label="Repayments" />
        {canPay && <Use on={conn.payouts_enabled} label="Disbursements" />}
      </div>
    </div>
  );
}

// Banks we poll for payments (Absa): when we last read the statement, and any error.
function SyncRow({ conn, syncing, onSync }) {
  const minutes = conn.credentials?.poll_minutes;
  const when = conn.last_synced_at
    ? new Date(conn.last_synced_at).toLocaleString("en-GB", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" })
    : null;
  return (
    <div className="flex items-start gap-3 py-2">
      <span className="w-24 shrink-0 pt-1 text-xs text-muted-foreground">Payments</span>
      <div className="flex-1 min-w-0 pt-1 text-xs">
        <p className="text-foreground">
          Read from the bank statement{minutes ? ` every ${minutes} minutes` : ""}.{" "}
          <span className="text-muted-foreground">{when ? `Last checked ${when}.` : "Not checked yet — click Test first."}</span>
        </p>
        {conn.sync_error && <p className="mt-1 text-red-600 break-words">{conn.sync_error}</p>}
      </div>
      <Button type="button" variant="ghost" size="sm" onClick={onSync} disabled={syncing}
              className="h-7 px-2 shrink-0 text-xs" title="Check for new payments now">
        {syncing ? <Loader2 className="h-3.5 w-3.5 mr-1 animate-spin" /> : <RefreshCw className="h-3.5 w-3.5 mr-1" />}
        Check now
      </Button>
    </div>
  );
}

function ConnectionCard({ conn, provider, onEdit, onChanged, showToast }) {
  const [testing, setTesting] = useState(false);
  const [busy, setBusy] = useState(false);
  const [confirm, setConfirm] = useState(null);   // null | "rotate" | "remove"
  const [showSteps, setShowSteps] = useState(false);
  const [syncing, setSyncing] = useState(false);
  const polled = (conn.capabilities || []).includes("collections_poll");
  const prompts = (conn.capabilities || []).includes("collections_request");
  const KindIcon = kindIcon(provider?.kind);

  const sync = async () => {
    setSyncing(true);
    try {
      const r = await BankingService.syncConnection(conn.id);
      onChanged(r);
      showToast("success", r.detail || "Checked.");
    } catch (e) {
      showToast("error", errorText(e, "Couldn't read the bank statement."));
    } finally {
      setSyncing(false);
    }
  };

  const test = async () => {
    setTesting(true);
    try {
      const r = await BankingService.testConnection(conn.id);
      showToast("success", r.detail || "Connected.");
    } catch (e) {
      showToast("error", errorText(e, "The provider didn't accept the credentials."));
    } finally {
      setTesting(false);
    }
  };

  const rotate = async () => {
    setBusy(true);
    try {
      onChanged(await BankingService.rotateWebhook(conn.id));
      showToast("success", "New password made — update it in the bank's portal now.");
    } catch (e) {
      showToast("error", errorText(e, "Couldn't change the password."));
    } finally {
      setBusy(false);
      setConfirm(null);
    }
  };

  const remove = async () => {
    setBusy(true);
    try {
      const r = await BankingService.deleteConnection(conn.id);
      showToast("success", r?.detail || "Account disconnected.");
      onChanged(null, conn.id);
    } catch (e) {
      showToast("error", errorText(e, "Couldn't disconnect."));
    } finally {
      setBusy(false);
      setConfirm(null);
    }
  };

  return (
    <Card className={cn("overflow-hidden", !conn.is_active && "opacity-70")}>
      {/* One-row dark green header: name, account, status, actions. */}
      <CardHeader className="bg-brand-primary px-5 py-2.5 space-y-0">
        <div className="flex flex-wrap items-center gap-x-4 gap-y-1">
          <KindIcon className="h-4 w-4 shrink-0 text-white" />
          <CardTitle className="text-sm font-semibold text-white">{conn.label || conn.provider_name}</CardTitle>
          <span className="text-[11px] font-mono text-white/60">
            {conn.account_number}{conn.short_code && ` · ${conn.short_code}#…`}
          </span>
          <HeaderStatus conn={conn} />
          <div className="ml-auto flex items-center gap-0.5">
            <Button variant="ghost" size="sm" onClick={test} disabled={testing}
                    className="h-7 px-2 text-xs text-white hover:bg-white/10 hover:text-white">
              {testing ? <Loader2 className="h-3.5 w-3.5 mr-1 animate-spin" /> : <PlugZap className="h-3.5 w-3.5 mr-1" />}
              Test
            </Button>
            <Button variant="ghost" size="sm" onClick={() => onEdit(conn)} aria-label="Edit" title="Edit"
                    className="h-7 w-7 p-0 text-white hover:bg-white/10 hover:text-white">
              <Pencil className="h-3.5 w-3.5" />
            </Button>
            <Button variant="ghost" size="sm" onClick={() => setConfirm("remove")} disabled={busy}
                    aria-label="Disconnect" title="Disconnect"
                    className="h-7 w-7 p-0 text-white hover:bg-white/10 hover:text-red-200">
              <Trash2 className="h-3.5 w-3.5" />
            </Button>
          </div>
        </div>
      </CardHeader>
      <CardContent className="px-5 pt-1 pb-3">
        {/* Values to paste into the bank's portal. */}
        <div className="divide-y divide-border">
          <UsedFor conn={conn} />
          {prompts ? (
            <>
              <div className="flex items-start gap-3 py-2">
                <span className="w-24 shrink-0 pt-1 text-xs text-muted-foreground">Payments</span>
                <p className="flex-1 min-w-0 pt-1 text-xs text-foreground">
                  Sent as payment prompts from the loan page. Results are checked every few minutes as well as on callback.
                </p>
              </div>
              {conn.public_details?.callback_host && (
                <CopyRow label="Callback host" value={conn.public_details.callback_host} />
              )}
            </>
          ) : polled ? (
            <SyncRow conn={conn} syncing={syncing} onSync={sync} />
          ) : (
            <>
              <CopyRow label="Notify URL" value={conn.webhook_url} />
              <CopyRow label="Username" value={conn.webhook_username} />
              <CopyRow
                label="Password" value={conn.webhook_password}
                action={
                  <Button variant="ghost" size="sm" onClick={() => setConfirm("rotate")} disabled={busy}
                          className="h-7 w-7 p-0 shrink-0" aria-label="Make a new password" title="Make a new password">
                    <RefreshCw className="h-3.5 w-3.5 text-muted-foreground" />
                  </Button>
                }
              />
            </>
          )}
          {conn.public_details?.public_key && conn.payouts_enabled && (
            <CopyRow label="Public key" value={conn.public_details.public_key} multiline />
          )}
        </div>

        {provider?.setup_steps?.length > 0 && (
          <div className="border-t border-border pt-2.5">
            <button type="button" onClick={() => setShowSteps((v) => !v)}
                    className="flex items-center gap-1.5 text-xs font-medium text-muted-foreground hover:text-brand-primary dark:hover:text-brand-secondary">
              <ListChecks className="h-3.5 w-3.5" />
              {showSteps ? "Hide setup steps" : "Setup steps"}
            </button>
            {showSteps && (
              <ol className="mt-2 list-decimal pl-5 space-y-1 text-xs text-muted-foreground">
                {provider.setup_steps.map((s, i) => <li key={i}>{s}</li>)}
              </ol>
            )}
          </div>
        )}
      </CardContent>
      <ConfirmDialog
        open={confirm === "remove"} onOpenChange={(v) => !v && setConfirm(null)} loading={busy}
        tone="danger" confirmLabel="Disconnect" onConfirm={remove}
        title={`Disconnect ${conn.provider_name}?`}
        description={`Payments to ${conn.account_number} will stop posting to loans, and you won't be able to send loans from it. `
          + "If it already has payments, it's switched off instead of deleted, so its history stays."}
      />
      <ConfirmDialog
        open={confirm === "rotate"} onOpenChange={(v) => !v && setConfirm(null)} loading={busy}
        confirmLabel="Make new password" onConfirm={rotate}
        title="Make a new notification password?"
        description="The old password stops working straight away. Update it in the bank's portal immediately, or payments won't post until you do."
      />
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
              <th key={c.key} className={cn("px-3 py-2 text-left text-xs font-semibold whitespace-nowrap", c.right && "text-right")}>
                {c.label}
              </th>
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

const when = (v) => (v ? new Date(v).toLocaleString("en-UG", { dateStyle: "medium", timeStyle: "short" }) : "—");

function ResolvePayout({ payout, onDone, showToast, fmt }) {
  const [outcome, setOutcome] = useState(null);   // null | "completed" | "failed"
  const [bankRef, setBankRef] = useState("");
  const [busy, setBusy] = useState(false);

  const submit = async () => {
    setBusy(true);
    try {
      await BankingService.resolvePayout(payout.id, {
        outcome, bank_reference: outcome === "completed" ? bankRef.trim() : "", note: "Checked bank statement",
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
      <Button size="sm" variant="outline" onClick={() => { setBankRef(""); setOutcome("completed"); }}>Paid</Button>
      <Button size="sm" variant="outline" onClick={() => setOutcome("failed")} className="text-red-600">Not paid</Button>
      <ConfirmDialog
        open={outcome === "completed"} onOpenChange={(v) => !v && setOutcome(null)} loading={busy}
        confirmLabel="Mark paid" onConfirm={submit} confirmDisabled={!bankRef.trim()}
        title={`Mark ${payout.reference} as paid?`}
        description={`Only if ${fmt(payout.amount)} to ${payout.destination} is on your bank statement. The loan goes active and its schedule starts today.`}
      >
        <div className="space-y-1.5">
          <Label htmlFor={`bankref-${payout.id}`}>Bank reference from the statement *</Label>
          <Input id={`bankref-${payout.id}`} value={bankRef} onChange={(e) => setBankRef(e.target.value)}
                 className="font-mono" placeholder="e.g. FT26307XXXX" autoFocus />
        </div>
      </ConfirmDialog>
      <ConfirmDialog
        open={outcome === "failed"} onOpenChange={(v) => !v && setOutcome(null)} loading={busy}
        tone="danger" confirmLabel="Mark not paid" onConfirm={submit}
        title={`Mark ${payout.reference} as not paid?`}
        description="Only if the money is NOT on your bank statement. The loan moves to Disbursement failed and can be retried — if the money did leave, a retry pays it twice."
      />
    </div>
  );
}

const BankConfig = () => {
  const { fmt } = useCurrency();
  const [searchParams] = useSearchParams();
  const initialProvider = searchParams.get("provider") || "";
  const [providers, setProviders] = useState([]);
  const [connections, setConnections] = useState([]);
  const [payouts, setPayouts] = useState([]);
  const [loading, setLoading] = useState(true);
  const [editing, setEditing] = useState(null);   // null | "new" | connection
  const [toast, setToast] = useState(null);

  const showToast = (type, message) => {
    setToast({ type, message });
    setTimeout(() => setToast(null), type === "error" ? 9000 : 4000);
  };

  const loadActivity = () => {
    BankingService.getPayouts({ open: 1 }).then(setPayouts).catch(() => setPayouts([]));
  };

  useEffect(() => {
    Promise.all([BankingService.getProviders(), BankingService.getConnections()])
      .then(([p, c]) => {
        setProviders(p); setConnections(c);
        if (initialProvider) setEditing("new");
      })
      .catch((e) => showToast("error", errorText(e, "Couldn't load the integrations.")))
      .finally(() => setLoading(false));
    loadActivity();
  }, []);

  const providerByKey = useMemo(() => Object.fromEntries(providers.map((p) => [p.key, p])), [providers]);

  const onSaved = (saved) => {
    setConnections((cs) => (cs.some((c) => c.id === saved.id) ? cs.map((c) => (c.id === saved.id ? saved : c)) : [saved, ...cs]));
    setEditing(null);
  };

  const onChanged = (updated, removedId) => {
    if (updated) setConnections((cs) => cs.map((c) => (c.id === updated.id ? updated : c)));
    else BankingService.getConnections().then(setConnections);
  };

  const attention = payouts.filter((p) => p.status === "unconfirmed");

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

      <div className="max-w-4xl mx-auto space-y-4">
        <BackToIntegrations section="payments" />
        <div className="flex flex-wrap items-center justify-between gap-3">
          <h1 className="text-xl font-bold text-foreground">Bank & Mobile Money APIs</h1>
          {!editing && (
            <Button size="sm" onClick={() => setEditing("new")} className="bg-brand-primary hover:bg-brand-primary/90 text-white">
              <Plus className="h-4 w-4 mr-1.5" /> Connect an account
            </Button>
          )}
        </div>

        {editing && (
          <ConnectionForm
            providers={providers}
            existing={editing === "new" ? null : editing}
            initial={editing === "new" ? initialProvider : ""}
            onCancel={() => setEditing(null)}
            onSaved={onSaved}
            showToast={showToast}
          />
        )}

        {!editing && connections.length === 0 && (
          <Card className="border border-dashed border-border">
            <CardContent className="flex flex-col items-center py-10 text-center">
              <Building2 className="mb-3 h-7 w-7 text-brand-primary dark:text-brand-secondary" />
              <p className="text-sm text-muted-foreground mb-4">No bank or mobile money account connected yet.</p>
              <Button onClick={() => setEditing("new")} className="bg-brand-primary hover:bg-brand-primary/90 text-white">
                <Plus className="h-4 w-4 mr-2" /> Connect an account
              </Button>
            </CardContent>
          </Card>
        )}

        {!editing && connections.map((c) => (
          <ConnectionCard key={c.id} conn={c} provider={providerByKey[c.provider]}
                          onEdit={(conn) => { setEditing(conn); window.scrollTo({ top: 0, behavior: "smooth" }); }}
                          onChanged={onChanged} showToast={showToast} />
        ))}

        {attention.length > 0 && (
          <Card className="border-amber-300">
            <CardHeader className="pb-3">
              <CardTitle className="text-base flex items-center gap-2">
                <AlertCircle className="h-4 w-4 text-amber-600" />
                Payouts to check against the bank statement
              </CardTitle>
            </CardHeader>
            <CardContent>
              <DataTable
                empty=""
                rows={attention}
                columns={[
                  { key: "reference", label: "Reference", render: (r) => <span className="font-mono">{r.reference}</span> },
                  { key: "loan_ref", label: "Loan", render: (r) => <Link className="text-brand-primary hover:underline" to={`/loan-applications/${r.loan}`}>{r.loan_ref}</Link> },
                  { key: "destination", label: "To" },
                  { key: "amount", label: "Amount", right: true, render: (r) => fmt(r.amount) },
                  { key: "sent_at", label: "Sent", render: (r) => when(r.sent_at) },
                  { key: "act", label: "", right: true, render: (r) => <ResolvePayout payout={r} onDone={loadActivity} showToast={showToast} fmt={fmt} /> },
                ]}
              />
            </CardContent>
          </Card>
        )}

      </div>
    </div>
  );
};

export default BankConfig;
