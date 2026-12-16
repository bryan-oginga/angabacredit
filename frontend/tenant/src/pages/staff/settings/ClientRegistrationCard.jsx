import { useEffect, useState } from "react";
import apiClient from "@/services/api/apiClient";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { ClipboardCheck, Loader2, X } from "lucide-react";
import { cn } from "@/lib/utils";

const STATES = [["required", "Required"], ["optional", "Optional"], ["hidden", "Hidden"]];
const STEP_STATES = [["optional", "Shown"], ["hidden", "Hidden"]];

const fromApi = (d) => ({
  details: Object.fromEntries(d.catalog.map((f) =>
    [f.key, d.fields.includes(f.key) ? "required" : d.hidden.includes(f.key) ? "hidden" : "optional"])),
  accountTypes: d.account_types || [],
  employment: d.employment_catalog.map((e) => e.key).filter((k) => d.employment_types.includes(k)),
});

/* The client registration form: which details staff must fill in, may skip, or never see. */
export default function ClientRegistrationCard() {
  const [info, setInfo] = useState(null);     // what the server offers: catalog, employment_catalog
  const [form, setForm] = useState(null);     // { details: { key: state }, employment: [keys], accountTypes: [names] }
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState(null);
  const [newType, setNewType] = useState("");

  useEffect(() => {
    apiClient.get("settings/required-client-fields/")
      .then((r) => { setInfo(r.data); setForm(fromApi(r.data)); })
      .catch(() => {});
  }, []);
  if (!info || !form) return null;

  const dirty = JSON.stringify(form) !== JSON.stringify(fromApi(info));
  const setDetail = (key, state) => { setMsg(null); setForm((f) => ({ ...f, details: { ...f.details, [key]: state } })); };
  const toggleEmployment = (key) => {
    setMsg(null);
    setForm((f) => ({
      ...f,
      employment: info.employment_catalog.map((e) => e.key)
        .filter((k) => (k === key ? !f.employment.includes(k) : f.employment.includes(k))),
    }));
  };
  const addType = () => {
    const name = newType.trim().replace(/\s+/g, " ");
    if (!name) return;
    setMsg(null); setNewType("");
    setForm((f) => (f.accountTypes.some((t) => t.toLowerCase() === name.toLowerCase())
      ? f : { ...f, accountTypes: [...f.accountTypes, name] }));
  };
  const removeType = (name) => { setMsg(null); setForm((f) => ({ ...f, accountTypes: f.accountTypes.filter((t) => t !== name) })); };
  const keysIn = (state) => Object.keys(form.details).filter((k) => form.details[k] === state);

  const save = async () => {
    if (!form.employment.length) { setMsg({ error: true, text: "Keep at least one employment type." }); return; }
    setBusy(true); setMsg(null);
    try {
      const r = await apiClient.patch("settings/required-client-fields/", {
        fields: keysIn("required"), hidden: keysIn("hidden"), employment_types: form.employment,
        account_types: form.accountTypes,
      });
      setInfo(r.data); setForm(fromApi(r.data));
      setMsg({ text: "Saved." });
    } catch {
      setMsg({ error: true, text: "Couldn't save." });
    } finally { setBusy(false); }
  };

  const groups = [...new Set(info.catalog.map((f) => f.group))];

  return (
    <Card className="border-border shadow-sm">
      <CardHeader className="pb-3">
        <CardTitle className="text-base font-semibold flex items-center gap-2">
          <ClipboardCheck className="h-4 w-4 text-brand-primary dark:text-brand-secondary" /> Client registration
        </CardTitle>
      </CardHeader>
      <CardContent className="space-y-5">
        <p className="text-sm text-muted-foreground">
          Choose what staff fill in when registering a client. Name and phone are always required.
          Clients registered by field agents in the mobile app stay pending until the required details are added on the web.
        </p>
        {groups.map((group) => (
          <div key={group} className="space-y-1">
            <p className="text-xs font-semibold capitalize tracking-wide text-muted-foreground">{group}</p>
            <div className="divide-y divide-border rounded-lg border border-border">
              {info.catalog.filter((f) => f.group === group).map((f) => (
                <div key={f.key} className="flex flex-wrap items-center justify-between gap-2 px-3 py-2">
                  <span className="text-sm">{f.label}</span>
                  <div role="radiogroup" aria-label={f.label} className="inline-flex overflow-hidden rounded-md border border-input">
                    {(f.can_require === false ? STEP_STATES : STATES.filter(([s]) => s !== "hidden" || f.can_hide)).map(([s, l]) => (
                      <button key={s} type="button" role="radio" aria-checked={form.details[f.key] === s} onClick={() => setDetail(f.key, s)}
                        className={cn("px-2.5 py-1 text-xs font-medium",
                          form.details[f.key] === s ? "bg-brand-primary text-white" : "bg-background text-muted-foreground hover:bg-muted")}>
                        {l}
                      </button>
                    ))}
                  </div>
                </div>
              ))}
            </div>
            {group === "Steps" && (
              <p className="text-xs text-muted-foreground">Hide a step to leave it out of registration. Staff can still add these details on the client's profile.</p>
            )}
            {group === "Next of kin" && (
              <p className="text-xs text-muted-foreground">Required applies to each next of kin added. Adding one stays optional.</p>
            )}
          </div>
        ))}
        <div className="space-y-1">
          <p className="text-xs font-semibold capitalize tracking-wide text-muted-foreground">Employment types offered</p>
          <div className="grid gap-2 sm:grid-cols-2">
            {info.employment_catalog.map((e) => (
              <label key={e.key} className="flex items-center gap-2 rounded-lg border border-border px-3 py-2 text-sm cursor-pointer hover:bg-muted/40">
                <input type="checkbox" className="h-4 w-4 accent-brand-primary" checked={form.employment.includes(e.key)} onChange={() => toggleEmployment(e.key)} />
                {e.label}
              </label>
            ))}
          </div>
        </div>
        <div className="space-y-1">
          <p className="text-xs font-semibold capitalize tracking-wide text-muted-foreground">Client types</p>
          <p className="text-xs text-muted-foreground">A label staff pick for each client, such as Individual, Group or Business. Leave empty if you don't use them.</p>
          {form.accountTypes.length > 0 && (
            <div className="divide-y divide-border rounded-lg border border-border">
              {form.accountTypes.map((t) => (
                <div key={t} className="flex items-center justify-between gap-2 px-3 py-2 text-sm">
                  {t}
                  <button type="button" aria-label={`Remove ${t}`} onClick={() => removeType(t)} className="text-muted-foreground hover:text-destructive">
                    <X className="h-4 w-4" />
                  </button>
                </div>
              ))}
            </div>
          )}
          <div className="flex gap-2 pt-1">
            <Input value={newType} maxLength={60} placeholder="New client type" className="h-9" onChange={(e) => setNewType(e.target.value)}
              onKeyDown={(e) => { if (e.key === "Enter") { e.preventDefault(); addType(); } }} />
            <Button type="button" size="sm" variant="outline" className="h-9" onClick={addType} disabled={!newType.trim()}>Add</Button>
          </div>
        </div>
        {msg && <p className={msg.error ? "text-xs text-destructive" : "text-xs text-brand-primary dark:text-brand-secondary"}>{msg.text}</p>}
        <div className="flex justify-end">
          <Button size="sm" onClick={save} disabled={busy || !dirty}>
            {busy && <Loader2 className="mr-1 h-3.5 w-3.5 animate-spin" />}Save
          </Button>
        </div>
      </CardContent>
    </Card>
  );
}
