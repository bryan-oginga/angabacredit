import { useCallback, useEffect, useState } from "react";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import { Checkbox } from "@/components/ui/checkbox";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import {
  Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle,
} from "@/components/ui/dialog";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import {
  AlertTriangle, BookOpen, Check, Copy, KeyRound, Loader2, Lock, Plus, RefreshCw, ScrollText, Send, Webhook,
} from "lucide-react";
import { Link } from "react-router-dom";
import Markdown from "react-markdown";
import remarkGfm from "remark-gfm";
import apiDocs from "@/content/partner-api.md?raw";
import { cn } from "@/lib/utils";
import PartnerApiService from "@/services/api/PartnerApiService";
import BackToIntegrations from "./BackToIntegrations";
import { useConfirm } from "@/components/common/ConfirmDialog";

const errorText = (err) => {
  const data = err?.response?.data;
  if (!data) return "Something went wrong. Please try again.";
  if (typeof data === "string") return data;
  if (data.detail) return data.detail;
  return Object.entries(data).map(([k, v]) => `${k}: ${Array.isArray(v) ? v.join(" ") : v}`).join(" | ");
};

// The developer guide (src/content/partner-api.md), with this workspace's code filled in.
const DOC_COMPONENTS = {
  h1: (p) => <h2 className="text-xl font-bold text-foreground mt-2 mb-3" {...p} />,
  h2: (p) => <h3 className="text-lg font-semibold text-brand-primary dark:text-brand-secondary mt-8 mb-3 border-b border-border pb-1" {...p} />,
  h3: (p) => <h4 className="text-base font-semibold text-foreground mt-6 mb-2" {...p} />,
  p: (p) => <p className="text-sm leading-relaxed text-foreground/90 my-2" {...p} />,
  ul: (p) => <ul className="list-disc pl-5 my-2 space-y-1 text-sm text-foreground/90" {...p} />,
  ol: (p) => <ol className="list-decimal pl-5 my-2 space-y-1 text-sm text-foreground/90" {...p} />,
  a: (p) => <a className="text-brand-primary dark:text-brand-secondary underline underline-offset-2" {...p} />,
  table: (p) => <div className="my-3 overflow-x-auto rounded-md border border-border"><table className="w-full text-sm" {...p} /></div>,
  thead: (p) => <thead className="bg-brand-primary text-white" {...p} />,
  th: (p) => <th className="px-3 py-2 text-left font-semibold" {...p} />,
  td: (p) => <td className="px-3 py-2 border-t border-border align-top" {...p} />,
  pre: (p) => <pre className="my-3 overflow-x-auto rounded-md bg-muted p-3 text-xs leading-relaxed [&_code]:bg-transparent [&_code]:p-0" {...p} />,
  code: (p) => <code className="rounded bg-muted px-1.5 py-0.5 text-xs font-mono" {...p} />,
};

const DocsTab = ({ tenant }) => (
  <Card>
    <CardContent className="pt-6 pb-8 max-w-4xl">
      <Markdown remarkPlugins={[remarkGfm]} components={DOC_COMPONENTS}>
        {tenant ? apiDocs.replaceAll("yourcode", tenant) : apiDocs}
      </Markdown>
    </CardContent>
  </Card>
);

const fmt = (iso) => (iso ? new Date(iso).toLocaleString() : "—");

const StatusPill = ({ value }) => {
  const styles = {
    active: "bg-emerald-100 text-emerald-700",
    succeeded: "bg-emerald-100 text-emerald-700",
    pending: "bg-amber-100 text-amber-700",
    paused: "bg-muted text-muted-foreground",
    revoked: "bg-red-100 text-red-700",
    expired: "bg-red-100 text-red-700",
    failed: "bg-red-100 text-red-700",
  };
  return (
    <span className={cn("inline-flex rounded-full px-2 py-0.5 text-[11px] font-semibold capitalize",
      styles[value] || "bg-muted text-muted-foreground")}>
      {value}
    </span>
  );
};

const HeadRow = ({ cols }) => (
  <TableHeader>
    <TableRow className="bg-brand-primary hover:bg-brand-primary">
      {cols.map((c) => (
        <TableHead key={c} className="px-4 text-white">{c}</TableHead>
      ))}
    </TableRow>
  </TableHeader>
);

const CopyField = ({ value }) => {
  const [copied, setCopied] = useState(false);
  const copy = async () => {
    try { await navigator.clipboard.writeText(value); setCopied(true); setTimeout(() => setCopied(false), 2000); }
    catch { /* clipboard blocked — the value is selectable */ }
  };
  return (
    <div className="flex items-center gap-2">
      <code className="flex-1 break-all rounded-md border bg-muted px-3 py-2 text-xs select-all">{value}</code>
      <Button type="button" size="sm" variant="outline" onClick={copy}>
        {copied ? <Check className="h-4 w-4" /> : <Copy className="h-4 w-4" />}
      </Button>
    </div>
  );
};

/* Shown once after creating a key or webhook — the secret is never shown again. */
const SecretDialog = ({ secret, onClose }) => (
  <Dialog open={Boolean(secret)} onOpenChange={(o) => !o && onClose()}>
    <DialogContent className="sm:max-w-lg">
      <DialogHeader>
        <DialogTitle>{secret?.title}</DialogTitle>
        <DialogDescription>{secret?.description}</DialogDescription>
      </DialogHeader>
      {secret && <CopyField value={secret.value} />}
      <Alert className="border-amber-300 bg-amber-50 text-amber-900">
        <AlertTriangle className="h-4 w-4 text-amber-600" />
        <AlertDescription className="text-xs">
          Copy it now and store it somewhere safe. Angaba Credit keeps only a fingerprint, so it can't be shown again.
        </AlertDescription>
      </Alert>
      <DialogFooter>
        <Button onClick={onClose}>I've saved it</Button>
      </DialogFooter>
    </DialogContent>
  </Dialog>
);

const CheckList = ({ options, value, onChange }) => (
  <div className="grid gap-2 sm:grid-cols-2">
    {options.map((o) => (
      <label key={o.key} className="flex items-start gap-2 text-sm cursor-pointer">
        <Checkbox
          checked={value.includes(o.key)}
          onCheckedChange={(on) => onChange(on ? [...value, o.key] : value.filter((v) => v !== o.key))}
        />
        <span>
          <span className="font-mono text-xs">{o.key}</span>
          <span className="block text-xs text-muted-foreground">{o.label}</span>
        </span>
      </label>
    ))}
  </div>
);

// ─── API keys ────────────────────────────────────────────────────────────────

const NewKeyDialog = ({ open, onOpenChange, scopes, onCreated }) => {
  const [form, setForm] = useState({ name: "", scopes: [], ips: "", rate: "120", expires: "" });
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    if (open) { setForm({ name: "", scopes: [], ips: "", rate: "120", expires: "" }); setError(""); }
  }, [open]);

  const submit = async (e) => {
    e.preventDefault();
    setSaving(true); setError("");
    try {
      const created = await PartnerApiService.createKey({
        name: form.name.trim(),
        scopes: form.scopes,
        allowed_ips: form.ips.split(/[\s,]+/).filter(Boolean),
        rate_limit_per_minute: Number(form.rate) || 120,
        expires_at: form.expires ? new Date(`${form.expires}T23:59:59`).toISOString() : null,
      });
      onCreated(created);
    } catch (err) {
      setError(errorText(err));
    } finally {
      setSaving(false);
    }
  };

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="sm:max-w-xl">
        <form onSubmit={submit} className="space-y-4">
          <DialogHeader>
            <DialogTitle>Create API key</DialogTitle>
            <DialogDescription>
              Give each system its own key, with only the access it needs. You can revoke a key at any time.
            </DialogDescription>
          </DialogHeader>
          <div className="space-y-1.5">
            <Label>Name</Label>
            <Input required placeholder="e.g. Mobile app" value={form.name}
              onChange={(e) => setForm({ ...form, name: e.target.value })} />
          </div>
          <div className="space-y-1.5">
            <Label>What this key can do</Label>
            <CheckList options={scopes} value={form.scopes} onChange={(v) => setForm({ ...form, scopes: v })} />
          </div>
          <div className="space-y-1.5">
            <Label>Allowed IP addresses <span className="text-muted-foreground">(optional)</span></Label>
            <Textarea rows={2} placeholder="Leave empty to allow any IP. One per line, e.g. 41.90.12.34"
              value={form.ips} onChange={(e) => setForm({ ...form, ips: e.target.value })} />
          </div>
          <div className="grid gap-4 sm:grid-cols-2">
            <div className="space-y-1.5">
              <Label>Requests per minute</Label>
              <Input type="number" min={1} max={1000} value={form.rate}
                onChange={(e) => setForm({ ...form, rate: e.target.value })} />
            </div>
            <div className="space-y-1.5">
              <Label>Expires on <span className="text-muted-foreground">(optional)</span></Label>
              <Input type="date" value={form.expires} onChange={(e) => setForm({ ...form, expires: e.target.value })} />
            </div>
          </div>
          {error && <p className="text-sm text-red-600">{error}</p>}
          <DialogFooter>
            <Button type="button" variant="outline" onClick={() => onOpenChange(false)}>Cancel</Button>
            <Button type="submit" disabled={saving || !form.name.trim() || form.scopes.length === 0}>
              {saving && <Loader2 className="mr-2 h-4 w-4 animate-spin" />}Create key
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
};

const KeysTab = ({ scopes, onSecret }) => {
  const [keys, setKeys] = useState(null);
  const [creating, setCreating] = useState(false);
  const [error, setError] = useState("");
  const [confirm, confirmDialog] = useConfirm();

  const load = useCallback(() => {
    PartnerApiService.listKeys().then(setKeys).catch((err) => setError(errorText(err)));
  }, []);
  useEffect(load, [load]);

  const revoke = async (key) => {
    const ok = await confirm({
      title: `Revoke "${key.name}"?`,
      description: "Any system using this key stops working immediately.",
      confirmLabel: "Revoke key",
      tone: "danger",
    });
    if (!ok) return;
    try { await PartnerApiService.revokeKey(key.id); load(); } catch (err) { setError(errorText(err)); }
  };

  return (
    <Card>
      <CardHeader className="flex flex-row items-center justify-between space-y-0">
        <CardTitle className="text-base">API keys</CardTitle>
        <Button size="sm" onClick={() => setCreating(true)}><Plus className="mr-1 h-4 w-4" />Create key</Button>
      </CardHeader>
      <CardContent className="p-0 overflow-x-auto">
        {error && <p className="px-4 pb-3 text-sm text-red-600">{error}</p>}
        <Table>
          <HeadRow cols={["Name", "Key", "Access", "Limits", "Last used", "Status", ""]} />
          <TableBody>
            {keys === null && (
              <TableRow><TableCell colSpan={7} className="px-4 py-6 text-center text-muted-foreground">Loading…</TableCell></TableRow>
            )}
            {keys?.length === 0 && (
              <TableRow><TableCell colSpan={7} className="px-4 py-6 text-center text-muted-foreground">
                No API keys yet. Create one for each system that needs to connect.
              </TableCell></TableRow>
            )}
            {keys?.map((k) => (
              <TableRow key={k.id}>
                <TableCell className="px-4 font-medium">
                  {k.name}
                  <span className="block text-xs text-muted-foreground">by {k.created_by_name || "—"}, {fmt(k.created_at)}</span>
                </TableCell>
                <TableCell className="px-4 font-mono text-xs">lp_live_{k.prefix}_…</TableCell>
                <TableCell className="px-4">
                  <div className="flex flex-wrap gap-1">
                    {k.scopes.map((s) => <span key={s} className="rounded bg-muted px-1.5 py-0.5 font-mono text-[10px]">{s}</span>)}
                  </div>
                </TableCell>
                <TableCell className="px-4 text-xs">
                  {k.rate_limit_per_minute}/min
                  <span className="block text-muted-foreground">
                    {k.allowed_ips.length ? `${k.allowed_ips.length} IP(s)` : "Any IP"}
                    {k.expires_at ? ` · expires ${new Date(k.expires_at).toLocaleDateString()}` : ""}
                  </span>
                </TableCell>
                <TableCell className="px-4 text-xs">
                  {fmt(k.last_used_at)}
                  {k.last_used_ip && <span className="block text-muted-foreground">{k.last_used_ip}</span>}
                </TableCell>
                <TableCell className="px-4"><StatusPill value={k.status} /></TableCell>
                <TableCell className="px-4 text-right">
                  {k.status === "active" && (
                    <Button size="sm" variant="outline" className="text-red-600" onClick={() => revoke(k)}>Revoke</Button>
                  )}
                </TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </CardContent>
      {confirmDialog}
      <NewKeyDialog
        open={creating} onOpenChange={setCreating} scopes={scopes}
        onCreated={(created) => {
          setCreating(false); load();
          onSecret({
            title: `API key for ${created.name}`,
            description: "Send it as the header Authorization: Api-Key <key>, along with your X-Tenant header.",
            value: created.key,
          });
        }}
      />
    </Card>
  );
};

// ─── Webhooks ────────────────────────────────────────────────────────────────

const NewWebhookDialog = ({ open, onOpenChange, events, onCreated }) => {
  const [form, setForm] = useState({ url: "", description: "", events: [] });
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    if (open) { setForm({ url: "", description: "", events: [] }); setError(""); }
  }, [open]);

  const submit = async (e) => {
    e.preventDefault();
    setSaving(true); setError("");
    try {
      onCreated(await PartnerApiService.createWebhook(form));
    } catch (err) {
      setError(errorText(err));
    } finally {
      setSaving(false);
    }
  };

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="sm:max-w-xl">
        <form onSubmit={submit} className="space-y-4">
          <DialogHeader>
            <DialogTitle>Add webhook</DialogTitle>
            <DialogDescription>
              Angaba Credit will POST a signed JSON message to this URL when the events you pick happen.
            </DialogDescription>
          </DialogHeader>
          <div className="space-y-1.5">
            <Label>URL</Label>
            <Input required type="url" placeholder="https://your-system.co.ke/lendpoint-webhook" value={form.url}
              onChange={(e) => setForm({ ...form, url: e.target.value })} />
          </div>
          <div className="space-y-1.5">
            <Label>Description <span className="text-muted-foreground">(optional)</span></Label>
            <Input value={form.description} onChange={(e) => setForm({ ...form, description: e.target.value })} />
          </div>
          <div className="space-y-1.5">
            <Label>Events</Label>
            <CheckList options={events} value={form.events} onChange={(v) => setForm({ ...form, events: v })} />
          </div>
          {error && <p className="text-sm text-red-600">{error}</p>}
          <DialogFooter>
            <Button type="button" variant="outline" onClick={() => onOpenChange(false)}>Cancel</Button>
            <Button type="submit" disabled={saving || !form.url || form.events.length === 0}>
              {saving && <Loader2 className="mr-2 h-4 w-4 animate-spin" />}Add webhook
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
};

const DeliveriesDialog = ({ endpoint, onClose }) => {
  const [rows, setRows] = useState(null);

  const load = useCallback(() => {
    if (!endpoint) return;
    PartnerApiService.listDeliveries(endpoint.id).then((d) => setRows(d.results ?? d)).catch(() => setRows([]));
  }, [endpoint]);
  useEffect(() => { setRows(null); load(); }, [load]);

  const redeliver = async (d) => { await PartnerApiService.redeliver(endpoint.id, d.id); load(); };

  return (
    <Dialog open={Boolean(endpoint)} onOpenChange={(o) => !o && onClose()}>
      <DialogContent className="sm:max-w-3xl">
        <DialogHeader>
          <DialogTitle>Recent deliveries</DialogTitle>
          <DialogDescription className="break-all">{endpoint?.url}</DialogDescription>
        </DialogHeader>
        <div className="max-h-[60vh] overflow-auto">
          <Table>
            <HeadRow cols={["Event", "Status", "Attempts", "Response", "Sent", ""]} />
            <TableBody>
              {rows === null && <TableRow><TableCell colSpan={6} className="px-4 py-6 text-center">Loading…</TableCell></TableRow>}
              {rows?.length === 0 && (
                <TableRow><TableCell colSpan={6} className="px-4 py-6 text-center text-muted-foreground">Nothing sent yet.</TableCell></TableRow>
              )}
              {rows?.map((d) => (
                <TableRow key={d.id}>
                  <TableCell className="px-4 font-mono text-xs">{d.event}</TableCell>
                  <TableCell className="px-4"><StatusPill value={d.status} /></TableCell>
                  <TableCell className="px-4 text-xs">{d.attempts}</TableCell>
                  <TableCell className="px-4 text-xs max-w-[220px] truncate" title={d.error || d.response_body}>
                    {d.response_code ?? "—"} {d.error}
                  </TableCell>
                  <TableCell className="px-4 text-xs">{fmt(d.delivered_at || d.created_at)}</TableCell>
                  <TableCell className="px-4 text-right">
                    {d.status === "failed" && <Button size="sm" variant="outline" onClick={() => redeliver(d)}>Resend</Button>}
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </div>
        <DialogFooter>
          <Button variant="outline" onClick={load}><RefreshCw className="mr-1 h-4 w-4" />Refresh</Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
};

const WebhooksTab = ({ events, onSecret }) => {
  const [hooks, setHooks] = useState(null);
  const [creating, setCreating] = useState(false);
  const [viewing, setViewing] = useState(null);
  const [notice, setNotice] = useState("");
  const [confirm, confirmDialog] = useConfirm();

  const load = useCallback(() => {
    PartnerApiService.listWebhooks().then(setHooks).catch((err) => setNotice(errorText(err)));
  }, []);
  useEffect(load, [load]);

  const act = async (fn, message) => {
    try { await fn(); setNotice(message); load(); } catch (err) { setNotice(errorText(err)); }
  };

  return (
    <Card>
      <CardHeader className="flex flex-row items-center justify-between space-y-0">
        <CardTitle className="text-base">Webhooks</CardTitle>
        <Button size="sm" onClick={() => setCreating(true)}><Plus className="mr-1 h-4 w-4" />Add webhook</Button>
      </CardHeader>
      <CardContent className="p-0 overflow-x-auto">
        {notice && <p className="px-4 pb-3 text-sm text-muted-foreground">{notice}</p>}
        <Table>
          <HeadRow cols={["URL", "Events", "Status", ""]} />
          <TableBody>
            {hooks === null && <TableRow><TableCell colSpan={4} className="px-4 py-6 text-center">Loading…</TableCell></TableRow>}
            {hooks?.length === 0 && (
              <TableRow><TableCell colSpan={4} className="px-4 py-6 text-center text-muted-foreground">
                No webhooks yet. Add one to get told about approvals, disbursements and repayments as they happen.
              </TableCell></TableRow>
            )}
            {hooks?.map((h) => (
              <TableRow key={h.id}>
                <TableCell className="px-4 max-w-[280px]">
                  <span className="block break-all text-sm">{h.url}</span>
                  {h.description && <span className="block text-xs text-muted-foreground">{h.description}</span>}
                </TableCell>
                <TableCell className="px-4">
                  <div className="flex flex-wrap gap-1">
                    {h.events.map((e) => <span key={e} className="rounded bg-muted px-1.5 py-0.5 font-mono text-[10px]">{e}</span>)}
                  </div>
                </TableCell>
                <TableCell className="px-4">
                  <StatusPill value={h.is_active ? "active" : "paused"} />
                  {h.disabled_reason && <span className="block text-xs text-red-600 mt-1">{h.disabled_reason}</span>}
                </TableCell>
                <TableCell className="px-4">
                  <div className="flex flex-wrap justify-end gap-1">
                    <Button size="sm" variant="outline" onClick={() => act(() => PartnerApiService.testWebhook(h.id), "Test event sent. Check Deliveries in a few seconds.")}>
                      <Send className="mr-1 h-3.5 w-3.5" />Test
                    </Button>
                    <Button size="sm" variant="outline" onClick={() => setViewing(h)}>Deliveries</Button>
                    <Button size="sm" variant="outline" onClick={() => act(() => PartnerApiService.updateWebhook(h.id, { is_active: !h.is_active }), h.is_active ? "Webhook paused." : "Webhook resumed.")}>
                      {h.is_active ? "Pause" : "Resume"}
                    </Button>
                    <Button size="sm" variant="outline" onClick={async () => {
                      const ok = await confirm({
                        title: "Issue a new signing secret?",
                        description: "The old secret stops working straight away.",
                        confirmLabel: "Issue new secret",
                      });
                      if (!ok) return;
                      try {
                        const r = await PartnerApiService.rotateSecret(h.id);
                        onSecret({ title: "New signing secret", description: h.url, value: r.secret });
                      } catch (err) { setNotice(errorText(err)); }
                    }}>New secret</Button>
                    <Button size="sm" variant="outline" className="text-red-600" onClick={async () => {
                      const ok = await confirm({
                        title: "Delete this webhook?",
                        description: h.url,
                        confirmLabel: "Delete webhook",
                        tone: "danger",
                      });
                      if (ok) act(() => PartnerApiService.deleteWebhook(h.id), "Webhook deleted.");
                    }}>Delete</Button>
                  </div>
                </TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </CardContent>
      {confirmDialog}
      <NewWebhookDialog
        open={creating} onOpenChange={setCreating} events={events}
        onCreated={(created) => {
          setCreating(false); load();
          onSecret({
            title: "Webhook signing secret",
            description: "Use it to check the X-Angaba Credit-Signature header on every message, so you know it came from Angaba Credit.",
            value: created.secret,
          });
        }}
      />
      <DeliveriesDialog endpoint={viewing} onClose={() => setViewing(null)} />
    </Card>
  );
};

// ─── Request log ─────────────────────────────────────────────────────────────

const LogsTab = () => {
  const [data, setData] = useState(null);
  const [page, setPage] = useState(1);
  const [errorsOnly, setErrorsOnly] = useState(false);

  useEffect(() => {
    setData(null);
    PartnerApiService.listLogs({ page, ...(errorsOnly ? { errors: 1 } : {}) })
      .then(setData).catch(() => setData({ results: [], count: 0 }));
  }, [page, errorsOnly]);

  const rows = data?.results ?? [];
  return (
    <Card>
      <CardHeader className="flex flex-row items-center justify-between space-y-0">
        <CardTitle className="text-base">Request log</CardTitle>
        <label className="flex items-center gap-2 text-sm cursor-pointer">
          <Checkbox checked={errorsOnly} onCheckedChange={(v) => { setPage(1); setErrorsOnly(Boolean(v)); }} />
          Errors only
        </label>
      </CardHeader>
      <CardContent className="p-0 overflow-x-auto">
        <Table>
          <HeadRow cols={["Time", "Key", "Request", "Result", "IP", "Took"]} />
          <TableBody>
            {data === null && <TableRow><TableCell colSpan={6} className="px-4 py-6 text-center">Loading…</TableCell></TableRow>}
            {data && rows.length === 0 && (
              <TableRow><TableCell colSpan={6} className="px-4 py-6 text-center text-muted-foreground">No API calls yet.</TableCell></TableRow>
            )}
            {rows.map((r) => (
              <TableRow key={r.id}>
                <TableCell className="px-4 text-xs whitespace-nowrap">{fmt(r.created_at)}</TableCell>
                <TableCell className="px-4 text-xs">{r.key_name || <span className="font-mono">{r.key_prefix || "—"}</span>}</TableCell>
                <TableCell className="px-4 font-mono text-xs">{r.method} {r.path}</TableCell>
                <TableCell className="px-4">
                  <span className={cn("font-mono text-xs font-semibold", r.status_code >= 400 ? "text-red-600" : "text-emerald-700")}>
                    {r.status_code}
                  </span>
                </TableCell>
                <TableCell className="px-4 text-xs">{r.ip_address || "—"}</TableCell>
                <TableCell className="px-4 text-xs">{r.duration_ms} ms</TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
        {data && (data.next || data.previous) && (
          <div className="flex items-center justify-end gap-2 p-3">
            <Button size="sm" variant="outline" disabled={!data.previous} onClick={() => setPage(page - 1)}>Previous</Button>
            <Button size="sm" variant="outline" disabled={!data.next} onClick={() => setPage(page + 1)}>Next</Button>
          </div>
        )}
      </CardContent>
    </Card>
  );
};

// ─── Page ────────────────────────────────────────────────────────────────────

const PartnerApiPage = () => {
  const [catalog, setCatalog] = useState(null);
  const [blocked, setBlocked] = useState("");
  const [secret, setSecret] = useState(null);

  useEffect(() => {
    PartnerApiService.getCatalog()
      .then(setCatalog)
      .catch((err) => {
        const text = errorText(err);
        // The plan gate (requires_feature) names the raw feature key — show plan wording instead.
        setBlocked(err?.response?.status === 403 && /current plan/i.test(text) ? "plan" : text);
      });
  }, []);

  return (
    <div className="min-h-screen bg-background">
      <div className="max-w-7xl mx-auto p-6 space-y-6">
        <BackToIntegrations section="developers" />
        <div className="flex items-center gap-3">
          <KeyRound className="h-6 w-6 text-brand-primary dark:text-brand-secondary" />
          <div>
            <h1 className="text-2xl font-bold text-foreground tracking-tight">API & Webhooks</h1>
            <p className="text-sm text-muted-foreground mt-0.5">
              Connect your own app or website to Angaba Credit: register clients, submit loan applications and post repayments.
            </p>
          </div>
        </div>

        {blocked && (
          <Alert className="border-brand-primary/25 bg-brand-primary/5">
            <Lock className="h-4 w-4 text-brand-primary dark:text-brand-secondary" />
            <AlertTitle className="text-brand-primary dark:text-brand-secondary text-sm font-semibold">
              {blocked === "plan" ? "API access is a Professional and Enterprise feature" : "API access isn't available"}
            </AlertTitle>
            <AlertDescription className="text-xs text-brand-primary/80 dark:text-brand-secondary/80">
              {blocked === "plan" ? (
                <>
                  It isn't included in Starter or during a free trial.{" "}
                  <Link to="/billing" className="font-semibold underline underline-offset-2">View plans</Link>
                </>
              ) : blocked}
            </AlertDescription>
          </Alert>
        )}

        {catalog && (
          <>
            <Card className="border-brand-primary/20 bg-brand-primary/5">
              <CardContent className="pt-4 pb-4 space-y-2 text-sm">
                <p>
                  Base URL <code className="rounded bg-muted px-1.5 py-0.5 text-xs">https://api.angabalokolumcredit.com/api/v1/partner/</code>
                  {" "}· send <code className="rounded bg-muted px-1.5 py-0.5 text-xs">X-Tenant: {catalog.tenant}</code>
                  {" "}and <code className="rounded bg-muted px-1.5 py-0.5 text-xs">Authorization: Api-Key &lt;key&gt;</code> on every call.
                </p>
                <p className="text-xs text-muted-foreground">
                  Keys can register clients, submit applications and record repayments. Approving and disbursing loans stays
                  with your staff in Angaba Credit. A key stops working if you revoke it or if the admin who created it leaves.
                </p>
              </CardContent>
            </Card>

            <Tabs defaultValue="keys" className="space-y-4">
              <TabsList>
                <TabsTrigger value="keys"><KeyRound className="mr-1.5 h-3.5 w-3.5" />API keys</TabsTrigger>
                <TabsTrigger value="webhooks"><Webhook className="mr-1.5 h-3.5 w-3.5" />Webhooks</TabsTrigger>
                <TabsTrigger value="logs"><ScrollText className="mr-1.5 h-3.5 w-3.5" />Request log</TabsTrigger>
                <TabsTrigger value="docs"><BookOpen className="mr-1.5 h-3.5 w-3.5" />Documentation</TabsTrigger>
              </TabsList>
              <TabsContent value="keys"><KeysTab scopes={catalog.scopes} onSecret={setSecret} /></TabsContent>
              <TabsContent value="webhooks"><WebhooksTab events={catalog.events} onSecret={setSecret} /></TabsContent>
              <TabsContent value="logs"><LogsTab /></TabsContent>
              <TabsContent value="docs"><DocsTab tenant={catalog.tenant} /></TabsContent>
            </Tabs>
          </>
        )}
      </div>
      <SecretDialog secret={secret} onClose={() => setSecret(null)} />
    </div>
  );
};

export default PartnerApiPage;
