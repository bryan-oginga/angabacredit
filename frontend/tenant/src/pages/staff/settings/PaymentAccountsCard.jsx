import { useEffect, useState } from "react";
import OrganizationSettingsService from "@/services/api/SettingsService";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Hash, Loader2, Plus, X } from "lucide-react";

/* Payment account numbers: which "account number" formats an M-Pesa, Kopo Kopo
   or bank payment is matched by, and which one reminders tell clients to use.
   Matching: backend loans/services/repayment_allocation + payment_accounts. */

const BUILTINS = [
  { key: "id_number", label: "ID number", example: "CM90010100ABCD · also CM90010100ABCDLN" },
  { key: "phone", label: "Phone number", example: "0772123456 · also 0772123456LN" },
  { key: "loan_ref", label: "Loan number", example: "LN26006" },
  { key: "membership_number", label: "Membership number", example: "PR0012" },
];
const SAMPLES = { id: "CM90010100ABCD", phone: "0772123456", loan: "LN26006", member: "PR0012" };
const PLACEHOLDERS = ["{id}", "{phone}", "{loan}", "{member}"];
const squash = (t) => (t || "").replace(/\s+/g, "");
const example = (t) => squash(t).replace(/\{(\w+)\}/g, (m, k) => SAMPLES[k] || m);

// Same rules as the backend's validate_template, so mistakes show while typing.
const templateError = (t) => {
  t = squash(t);
  if (!t) return null;
  const names = [...t.matchAll(/\{(\w+)\}/g)].map((m) => m[1]);
  if (!names.length) return "Add at least one of {id}, {phone}, {loan} or {member}.";
  const bad = names.find((n) => !SAMPLES[n]);
  if (bad) return `Unknown placeholder {${bad}}.`;
  if (new Set(names).size !== names.length) return "Use each placeholder once.";
  if (/\}\{/.test(t)) return "Put a letter or symbol between two placeholders, e.g. {loan}-{id}.";
  if (/[{}]/.test(t.replace(/\{\w+\}/g, ""))) return "Braces are only for placeholders like {id}.";
  if (t.length > 40) return "Keep it to 40 characters or fewer.";
  return null;
};

export default function PaymentAccountsCard() {
  const [saved, setSaved] = useState(null);       // { formats, custom, display }
  const [formats, setFormats] = useState([]);
  const [custom, setCustom] = useState([]);
  const [display, setDisplay] = useState("id_number");
  const [draft, setDraft] = useState("");
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState(null);

  const apply = (g) => {
    const s = {
      formats: g?.payment_account_formats ?? BUILTINS.map((b) => b.key),
      custom: g?.payment_account_custom ?? [],
      display: g?.payment_account_display || "id_number",
    };
    setSaved(s); setFormats(s.formats); setCustom(s.custom); setDisplay(s.display);
  };

  useEffect(() => {
    OrganizationSettingsService.getSettings().then((r) => apply(r?.governance)).catch(() => setSaved(false));
  }, []);
  if (saved === false) return null;
  if (!saved) {
    return <div className="flex justify-center py-10"><Loader2 className="h-6 w-6 animate-spin text-brand-primary" /></div>;
  }

  const usable = [...BUILTINS.filter((b) => formats.includes(b.key)).map((b) => ({ value: b.key, label: b.label })),
    ...custom.map((t) => ({ value: t, label: `${t} (e.g. ${example(t)})` }))];
  const displayOk = usable.some((u) => u.value === display);
  const draftError = templateError(draft);
  const dirty = JSON.stringify([formats, custom, display]) !== JSON.stringify([saved.formats, saved.custom, saved.display]);

  const toggle = (k) => setFormats((f) => (f.includes(k) ? f.filter((x) => x !== k) : [...f, k]));
  const add = () => {
    const t = squash(draft);
    if (!t || draftError) return;
    if (!custom.some((c) => c.toLowerCase() === t.toLowerCase())) setCustom([...custom, t]);
    setDraft("");
  };
  const remove = (t) => {
    setCustom(custom.filter((c) => c !== t));
    if (display === t) setDisplay("id_number");
  };

  const save = async () => {
    setBusy(true); setMsg(null);
    try {
      const r = await OrganizationSettingsService.updateSettings({
        governance: { payment_account_formats: formats, payment_account_custom: custom, payment_account_display: display },
      });
      apply(r?.governance);
      setMsg({ text: "Saved. New payments are matched this way from now on." });
    } catch (e) {
      const g = e?.response?.data?.governance || e?.response?.data || {};
      const first = Object.values(g).flat()[0];
      setMsg({ error: true, text: typeof first === "string" ? first : "Couldn't save." });
    } finally { setBusy(false); }
  };

  return (
    <Card className="border-border shadow-sm">
      <CardHeader className="pb-3">
        <CardTitle className="text-base font-semibold flex items-center gap-2">
          <Hash className="h-4 w-4 text-brand-primary dark:text-brand-secondary" /> Payment account numbers
        </CardTitle>
      </CardHeader>
      <CardContent className="space-y-5">
        <p className="text-sm text-muted-foreground">
          What clients type as the account number when they pay by mobile money or bank. A payment that fits one of
          these goes straight to the client's loan. Anything else, or one that fits more than one client, waits in
          Reconciliation. If nothing fits, the number they paid from is tried.
        </p>

        <div className="space-y-2">
          <p className="text-xs font-semibold capitalize tracking-wide text-muted-foreground">Built-in</p>
          <div className="grid gap-2 sm:grid-cols-2">
            {BUILTINS.map((b) => (
              <label key={b.key} className="flex items-start gap-2 rounded-lg border border-border px-3 py-2 text-sm cursor-pointer hover:bg-muted/40">
                <input type="checkbox" className="mt-0.5 h-4 w-4 accent-brand-primary" checked={formats.includes(b.key)} onChange={() => toggle(b.key)} />
                <span>
                  <span className="block font-medium text-foreground">{b.label}</span>
                  <span className="block text-xs text-muted-foreground">{b.example}</span>
                </span>
              </label>
            ))}
          </div>
        </div>

        <div className="space-y-2">
          <p className="text-xs font-semibold capitalize tracking-wide text-muted-foreground">Your own formats</p>
          {custom.length > 0 && (
            <div className="divide-y divide-border rounded-lg border border-border">
              {custom.map((t) => (
                <div key={t} className="flex items-center justify-between gap-3 px-3 py-2 text-sm">
                  <span>
                    <span className="font-mono font-semibold text-foreground">{t}</span>
                    <span className="ml-2 text-xs text-muted-foreground">e.g. {example(t)}</span>
                  </span>
                  <button type="button" onClick={() => remove(t)} className="text-muted-foreground hover:text-destructive" aria-label={`Remove ${t}`}>
                    <X className="h-4 w-4" />
                  </button>
                </div>
              ))}
            </div>
          )}
          <div className="flex gap-2">
            <Input value={draft} onChange={(e) => setDraft(e.target.value)} placeholder="e.g. {id}#REPO or LN-{id}"
              className="h-9 font-mono" onKeyDown={(e) => { if (e.key === "Enter") { e.preventDefault(); add(); } }} />
            <Button type="button" size="sm" variant="outline" className="h-9" onClick={add} disabled={!squash(draft) || !!draftError || custom.length >= 10}>
              <Plus className="h-4 w-4" /> Add
            </Button>
          </div>
          <div className="flex flex-wrap items-center gap-1.5 text-xs text-muted-foreground">
            Insert:
            {PLACEHOLDERS.map((p) => (
              <button key={p} type="button" onClick={() => setDraft((d) => d + p)}
                className="rounded border border-border px-1.5 py-0.5 font-mono hover:border-brand-primary/50 hover:text-brand-primary">{p}</button>
            ))}
          </div>
          {squash(draft) && (
            <p className={draftError ? "text-xs text-destructive" : "text-xs text-muted-foreground"}>
              {draftError || <>A client would type <span className="font-mono font-semibold text-foreground">{example(draft)}</span></>}
            </p>
          )}
        </div>

        <div className="space-y-1.5">
          <p className="text-xs font-semibold capitalize tracking-wide text-muted-foreground">Tell clients to pay with</p>
          <select value={display} onChange={(e) => setDisplay(e.target.value)}
            className="h-9 w-full max-w-md rounded-md border border-input bg-background px-2 text-sm">
            {!displayOk && <option value={display}>Choose a format</option>}
            {usable.map((u) => <option key={u.value} value={u.value}>{u.label}</option>)}
          </select>
          <p className="text-xs text-muted-foreground">
            Used as {"{account_number}"} in payment reminders and bulk SMS. A client without that detail is told their ID number.
          </p>
        </div>

        {msg && <p className={msg.error ? "text-xs text-destructive" : "text-xs text-brand-primary dark:text-brand-secondary"}>{msg.text}</p>}
        <div className="flex justify-end">
          <Button size="sm" onClick={save} disabled={busy || !dirty || !displayOk}>
            {busy ? <Loader2 className="h-4 w-4 animate-spin" /> : "Save"}
          </Button>
        </div>
      </CardContent>
    </Card>
  );
}
