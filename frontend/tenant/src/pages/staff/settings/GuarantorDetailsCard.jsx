import { useEffect, useState } from "react";
import apiClient from "@/services/api/apiClient";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Loader2, Users } from "lucide-react";

// Rules, shown on their own above the details (loans/services/guarantor_rules.py).
const RULES = ["guarantor", "no_open_loan"];

/* Guarantor details staff must fill in on a loan application. */
export default function GuarantorDetailsCard() {
  const [info, setInfo] = useState(null);
  const [fields, setFields] = useState([]);
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState(null);

  useEffect(() => {
    apiClient.get("settings/guarantor-details/").then((r) => { setInfo(r.data); setFields(r.data.fields); }).catch(() => {});
  }, []);
  if (!info) return null;

  const dirty = [...fields].sort().join() !== [...info.fields].sort().join();
  const toggle = (key) => { setMsg(null); setFields((f) => (f.includes(key) ? f.filter((k) => k !== key) : [...f, key])); };
  const save = async () => {
    setBusy(true); setMsg(null);
    try {
      const r = await apiClient.patch("settings/guarantor-details/", { fields });
      setInfo(r.data); setFields(r.data.fields);
      setMsg({ text: "Saved." });
    } catch {
      setMsg({ error: true, text: "Couldn't save." });
    } finally { setBusy(false); }
  };
  const option = (f) => (
    <label key={f.key} className="flex cursor-pointer items-center gap-2 rounded-lg border border-border px-3 py-2 text-sm hover:bg-muted/40">
      <input type="checkbox" className="h-4 w-4 accent-brand-primary" checked={fields.includes(f.key)} onChange={() => toggle(f.key)} />
      {f.label}
    </label>
  );

  return (
    <Card className="border-border shadow-sm">
      <CardHeader className="pb-3">
        <CardTitle className="flex items-center gap-2 text-base font-semibold">
          <Users className="h-4 w-4 text-brand-primary dark:text-brand-secondary" /> Guarantors
        </CardTitle>
      </CardHeader>
      <CardContent className="space-y-4">
        {info.catalog.filter((f) => RULES.includes(f.key)).map(option)}
        <div className="space-y-1">
          <p className="text-xs font-semibold capitalize tracking-wide text-muted-foreground">Required for each guarantor</p>
          <div className="grid gap-2 sm:grid-cols-2">{info.catalog.filter((f) => !RULES.includes(f.key)).map(option)}</div>
        </div>
        <p className="text-xs text-muted-foreground">
          Checked when staff add or edit a loan application. A photo or ID already on a client's record counts.
          "No loan of their own" also applies to guarantors added on a client's profile, and matches a typed
          guarantor to a client by ID number or phone.
        </p>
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
