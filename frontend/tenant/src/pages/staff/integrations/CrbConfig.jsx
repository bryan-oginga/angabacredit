import React, { useEffect, useState } from "react";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Switch } from "@/components/ui/switch";
import { Separator } from "@/components/ui/separator";
import { Alert, AlertDescription } from "@/components/ui/alert";
import {
  FileSearch, Loader2, Check, CheckCircle2, AlertCircle, X, Pencil, PlugZap, Trash2, ListChecks,
  FlaskConical, ShieldCheck, Star, Plug, ArrowRight, ArrowLeft,
} from "lucide-react";
import { Link } from "react-router-dom";
import { cn } from "@/lib/utils";
import CRBService from "@/services/api/CRBService";
import ConfirmDialog from "@/components/common/ConfirmDialog";
import BackToIntegrations from "./BackToIntegrations";

// Credit bureau integrations — the lender connects its own subscription at
// Metropol, TransUnion and/or Creditinfo. Each bureau's setup fields come from
// the backend (crb.providers), like the bank integrations page.

const errorText = (e, fallback) => {
  const d = e?.response?.data;
  if (!d || typeof d === "string") return fallback;
  if (d.detail) return d.detail;
  const [key, val] = Object.entries(d)[0] || [];
  if (!key) return fallback;
  if (val && typeof val === "object" && !Array.isArray(val)) {
    const [k2, v2] = Object.entries(val)[0] || [];
    return `${k2}: ${Array.isArray(v2) ? v2[0] : v2}`;
  }
  return `${key.replace(/_/g, " ")}: ${Array.isArray(val) ? val[0] : val}`;
};

function BureauForm({ spec, existing, onCancel, onSaved, showToast }) {
  const [creds, setCreds] = useState(() => existing?.credentials ||
    Object.fromEntries(spec.fields.map((f) => [f.key, f.default || ""])));
  const [isDefault, setIsDefault] = useState(existing?.is_default ?? false);
  const [saving, setSaving] = useState(false);

  const save = async (e) => {
    e.preventDefault();
    setSaving(true);
    try {
      const payload = { credentials: creds, is_default: isDefault };
      const saved = existing
        ? await CRBService.updateConnection(existing.id, payload)
        : await CRBService.createConnection({ ...payload, provider: spec.key });
      showToast("success", existing ? `${spec.short_name} updated.` : `${spec.short_name} connected. Press Test connection.`);
      onSaved(saved);
    } catch (err) {
      showToast("error", errorText(err, `Couldn't save ${spec.short_name}.`));
    } finally {
      setSaving(false);
    }
  };

  return (
    <form onSubmit={save} className="space-y-4 pt-2">
      <div className="grid gap-3">
        {spec.fields.map((f) => (
          <div key={f.key} className="space-y-1.5">
            <Label htmlFor={`${spec.key}-${f.key}`}>{f.label}{f.required && " *"}</Label>
            {f.type === "choice" ? (
              <select id={`${spec.key}-${f.key}`} value={creds[f.key] || f.default || ""}
                      onChange={(e) => setCreds((c) => ({ ...c, [f.key]: e.target.value }))}
                      className="flex h-9 w-full rounded-md border border-input bg-background px-3 text-sm">
                {f.choices.map((c) => <option key={c.value} value={c.value}>{c.label}</option>)}
              </select>
            ) : (
              <Input id={`${spec.key}-${f.key}`} type={f.type === "secret" ? "password" : "text"} autoComplete="off"
                     value={creds[f.key] || ""}
                     onFocus={() => f.type === "secret" && /^•+$/.test(creds[f.key] || "") &&
                       setCreds((c) => ({ ...c, [f.key]: "" }))}
                     onChange={(e) => setCreds((c) => ({ ...c, [f.key]: e.target.value }))}
                     placeholder={f.type === "secret" && existing ? "Leave blank to keep the saved value" : ""} />
            )}
            {f.help && <p className="text-[11px] text-muted-foreground">{f.help}</p>}
          </div>
        ))}
      </div>
      <label className="flex items-center justify-between gap-4 rounded-lg border border-border p-3">
        <span>
          <span className="text-sm font-medium text-foreground block">Default bureau</span>
          <span className="text-[11px] text-muted-foreground">Picked first on the loan screen's Credit bureau tab.</span>
        </span>
        <Switch checked={isDefault} onCheckedChange={setIsDefault} />
      </label>
      <div className="flex justify-end gap-2">
        <Button type="button" variant="outline" onClick={onCancel} disabled={saving}>Cancel</Button>
        <Button type="submit" disabled={saving} className="bg-brand-primary hover:bg-brand-primary/90 text-white">
          {saving ? <Loader2 className="h-4 w-4 mr-2 animate-spin" /> : <Check className="h-4 w-4 mr-2" />}
          {existing ? "Save changes" : "Connect"}
        </Button>
      </div>
    </form>
  );
}

function BureauCard({ spec, conn, onChanged, showToast }) {
  const [editing, setEditing] = useState(false);
  const [testing, setTesting] = useState(false);
  const [confirm, setConfirm] = useState(false);
  const [busy, setBusy] = useState(false);
  const sandbox = conn?.credentials?.environment === "sandbox";

  const test = async () => {
    setTesting(true);
    try {
      const r = await CRBService.testConnection(conn.id);
      showToast("success", r.detail || "Connected.");
    } catch (e) {
      showToast("error", errorText(e, `${spec.short_name} didn't accept the credentials.`));
    } finally {
      setTesting(false);
    }
  };

  const toggleActive = async (v) => {
    try {
      onChanged(await CRBService.updateConnection(conn.id, { is_active: v }));
    } catch (e) {
      showToast("error", errorText(e, "Couldn't update."));
    }
  };

  const remove = async () => {
    setBusy(true);
    try {
      await CRBService.deleteConnection(conn.id);
      showToast("success", `${spec.short_name} disconnected. Past checks stay on the loan files.`);
      onChanged(null, conn.id);
    } catch (e) {
      showToast("error", errorText(e, "Couldn't disconnect."));
    } finally {
      setBusy(false);
      setConfirm(false);
    }
  };

  return (
    <Card className={cn("flex flex-col border-border transition-all hover:border-brand-primary hover:shadow-lg",
      conn && !conn.is_active && "opacity-70")}>
      <CardHeader className="pb-3">
        <div className="flex items-start justify-between gap-3">
          <div className="flex items-start gap-3 min-w-0">
            <FileSearch className="h-5 w-5 shrink-0 text-brand-primary dark:text-brand-secondary mt-0.5" />
            <div className="min-w-0">
              <CardTitle className="text-base font-semibold flex items-center gap-1.5">
                {spec.name}
                {conn?.is_default && <Star className="h-3.5 w-3.5 text-brand-primary dark:text-brand-secondary fill-current" />}
              </CardTitle>
              <p className="text-xs text-muted-foreground mt-1 leading-snug">{spec.description}</p>
            </div>
          </div>
          {conn && <Switch checked={conn.is_active} onCheckedChange={toggleActive} aria-label="Active" />}
        </div>
        <div className="mt-3 flex flex-wrap items-center gap-x-3 gap-y-1 text-[11px] font-semibold">
          {conn ? (
            <>
              <span className="flex items-center gap-1.5 text-foreground">
                <span className={cn("h-1.5 w-1.5 rounded-full", conn.is_active ? "bg-brand-primary dark:bg-brand-secondary" : "bg-muted-foreground/50")} />
                {conn.is_active ? "Connected" : "Switched off"}
              </span>
              <span className="flex items-center gap-1 text-brand-primary dark:text-brand-secondary">
                {sandbox ? <FlaskConical className="h-3 w-3" /> : <ShieldCheck className="h-3 w-3" />}
                {sandbox ? "Sandbox" : "Live"}
              </span>
            </>
          ) : (
            <span className="flex items-center gap-1.5 text-muted-foreground">
              <span className="h-1.5 w-1.5 rounded-full bg-muted-foreground/40" /> Not connected
            </span>
          )}
        </div>
      </CardHeader>

      <Separator />

      <CardContent className="flex-1 pt-4 space-y-4">
        {editing ? (
          <BureauForm spec={spec} existing={conn} showToast={showToast}
                      onCancel={() => setEditing(false)}
                      onSaved={(saved) => { setEditing(false); onChanged(saved); }} />
        ) : (
          spec.setup_steps?.length > 0 && (
            <div className="space-y-2">
              <p className="text-[11px] font-bold uppercase tracking-widest text-muted-foreground flex items-center gap-1.5">
                <ListChecks className="h-3.5 w-3.5 text-brand-primary dark:text-brand-secondary" />
                Setup checklist
              </p>
              <ol className="space-y-1.5">
                {spec.setup_steps.map((step, i) => (
                  <li key={i} className="flex gap-2 text-xs text-muted-foreground leading-snug">
                    <span className="font-bold text-brand-primary dark:text-brand-secondary">{i + 1}</span>
                    <span>{step}</span>
                  </li>
                ))}
              </ol>
            </div>
          )
        )}
      </CardContent>

      {!editing && (
        <div className="px-6 pb-5">
          {conn ? (
            <div className="flex gap-2">
              <Button variant="outline" size="sm" onClick={test} disabled={testing} className="flex-1">
                {testing ? <Loader2 className="h-3.5 w-3.5 mr-1.5 animate-spin" /> : <PlugZap className="h-3.5 w-3.5 mr-1.5" />}
                Test
              </Button>
              <Button variant="outline" size="sm" onClick={() => setEditing(true)} className="flex-1">
                <Pencil className="h-3.5 w-3.5 mr-1.5" /> Edit
              </Button>
              <Button variant="outline" size="sm" onClick={() => setConfirm(true)} aria-label="Disconnect"
                      className="text-red-600 hover:text-red-700 hover:border-red-300">
                <Trash2 className="h-3.5 w-3.5" />
              </Button>
            </div>
          ) : (
            <Button onClick={() => setEditing(true)} className="w-full bg-brand-primary hover:bg-brand-primary/90 text-white">
              <Plug className="h-4 w-4 mr-2" /> Connect {spec.short_name}
            </Button>
          )}
        </div>
      )}

      <ConfirmDialog
        open={confirm} onOpenChange={setConfirm} loading={busy} tone="danger" confirmLabel="Disconnect"
        onConfirm={remove} title={`Disconnect ${spec.name}?`}
        description="Staff won't be able to pull reports from this bureau. Checks already done stay on each loan file."
      />
    </Card>
  );
}

// Compact tile for the bureau list — click to open that bureau's detail.
function BureauTile({ spec, conn, onOpen }) {
  const sandbox = conn?.credentials?.environment === "sandbox";
  return (
    <Card
      role="button" tabIndex={0} onClick={onOpen}
      onKeyDown={(e) => (e.key === "Enter" || e.key === " ") && (e.preventDefault(), onOpen())}
      className={cn("group cursor-pointer border-border transition-all hover:border-brand-primary hover:shadow-lg",
        conn && !conn.is_active && "opacity-70")}
    >
      <CardHeader className="pb-4">
        <div className="flex items-start justify-between gap-3">
          <div className="flex items-start gap-3 min-w-0">
            <FileSearch className="h-5 w-5 shrink-0 text-brand-primary dark:text-brand-secondary mt-0.5" />
            <div className="min-w-0">
              <CardTitle className="text-base font-semibold flex items-center gap-1.5">
                {spec.name}
                {conn?.is_default && <Star className="h-3.5 w-3.5 text-brand-primary dark:text-brand-secondary fill-current" />}
              </CardTitle>
              <p className="text-xs text-muted-foreground mt-1 leading-snug line-clamp-2">{spec.description}</p>
            </div>
          </div>
          <ArrowRight className="h-4 w-4 shrink-0 mt-1 text-muted-foreground transition-all group-hover:translate-x-0.5 group-hover:text-brand-primary" />
        </div>
        <div className="mt-3 flex flex-wrap items-center gap-x-3 gap-y-1 text-[11px] font-semibold">
          {conn ? (
            <>
              <span className="flex items-center gap-1.5 text-foreground">
                <span className={cn("h-1.5 w-1.5 rounded-full", conn.is_active ? "bg-brand-primary dark:bg-brand-secondary" : "bg-muted-foreground/50")} />
                {conn.is_active ? "Connected" : "Switched off"}
              </span>
              <span className="flex items-center gap-1 text-brand-primary dark:text-brand-secondary">
                {sandbox ? <FlaskConical className="h-3 w-3" /> : <ShieldCheck className="h-3 w-3" />}
                {sandbox ? "Sandbox" : "Live"}
              </span>
            </>
          ) : (
            <span className="flex items-center gap-1.5 text-muted-foreground">
              <span className="h-1.5 w-1.5 rounded-full bg-muted-foreground/40" /> Not connected
            </span>
          )}
        </div>
      </CardHeader>
    </Card>
  );
}

const CrbConfig = ({ embedded = false }) => {
  const [providers, setProviders] = useState([]);
  const [connections, setConnections] = useState([]);
  const [loading, setLoading] = useState(true);
  const [toast, setToast] = useState(null);
  const [selectedKey, setSelectedKey] = useState(null);
  const [locked, setLocked] = useState(false);

  const showToast = (type, message) => {
    setToast({ type, message });
    setTimeout(() => setToast(null), type === "error" ? 9000 : 4000);
  };

  const reload = () => CRBService.getConnections().then(setConnections);

  useEffect(() => {
    Promise.all([CRBService.getProviders(), CRBService.getConnections()])
      .then(([p, c]) => { setProviders(p); setConnections(c); })
      .catch((e) => {
        // Plan doesn't include CRB: show a quiet note, not a red error toast.
        if (e?.response?.status === 403) setLocked(true);
        else showToast("error", errorText(e, "Couldn't load credit bureau integrations."));
      })
      .finally(() => setLoading(false));
  }, []);

  if (loading) {
    return (
      <div className={cn("flex items-center justify-center", embedded ? "h-40" : "h-[60vh]")}>
        <Loader2 className="h-7 w-7 animate-spin text-brand-primary" />
      </div>
    );
  }

  if (locked) {
    return (
      <Card className="border-border shadow-sm">
        <CardContent className="flex flex-col items-center gap-2 py-10 text-center">
          <FileSearch className="h-7 w-7 text-brand-primary dark:text-brand-secondary" />
          <p className="text-sm font-medium text-foreground">CRB checks come with the Professional plan</p>
          <Link to="/billing" className="text-xs font-medium text-brand-primary hover:underline dark:text-brand-secondary">
            See plans
          </Link>
        </CardContent>
      </Card>
    );
  }

  const selected = providers.find((p) => p.key === selectedKey);
  const connFor = (key) => connections.find((c) => c.provider === key);

  const body = selected ? (
    // One bureau's detail — the other bureaus are hidden until "All bureaus".
    <div className="space-y-4">
      <Button variant="ghost" size="sm" onClick={() => setSelectedKey(null)}
              className="-ml-2 text-muted-foreground hover:text-brand-primary">
        <ArrowLeft className="h-4 w-4 mr-1.5" /> All bureaus
      </Button>
      <div className="max-w-2xl">
        <BureauCard key={selected.key} spec={selected} conn={connFor(selected.key)}
                    showToast={showToast} onChanged={() => reload()} />
      </div>
    </div>
  ) : (
    <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3 items-stretch">
      {providers.map((spec) => (
        <BureauTile key={spec.key} spec={spec} conn={connFor(spec.key)} onOpen={() => setSelectedKey(spec.key)} />
      ))}
    </div>
  );

  const toastEl = toast && (
    <div className="fixed top-6 right-6 z-[100]">
      <Alert className={cn("flex items-center gap-3 shadow-xl border-l-4 min-w-[320px] bg-card",
        toast.type === "success" ? "border-l-brand-primary" : "border-l-red-500")}>
        {toast.type === "success" ? <CheckCircle2 className="h-5 w-5 text-brand-primary" /> : <AlertCircle className="h-5 w-5 text-red-600" />}
        <AlertDescription className="flex-1 font-medium">{toast.message}</AlertDescription>
        <Button variant="ghost" size="sm" onClick={() => setToast(null)} className="h-6 w-6 p-0"><X className="h-4 w-4" /></Button>
      </Alert>
    </div>
  );

  if (embedded) {
    return <>{toastEl}{body}</>;
  }

  return (
    <div className="min-h-screen bg-background p-6 md:p-10">
      {toastEl}
      <div className="max-w-7xl mx-auto space-y-6">
        <BackToIntegrations section="credit" />
        <div className="border-b border-border pb-6">
          <h1 className="text-2xl font-bold text-foreground">Credit Bureaus</h1>
          <p className="text-sm text-muted-foreground mt-1">
            Connect your bureau subscription to run CRB checks from the loan screen.
          </p>
        </div>
        {body}
      </div>
    </div>
  );
};

export default CrbConfig;
