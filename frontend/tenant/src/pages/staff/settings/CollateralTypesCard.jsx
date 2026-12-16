import { useEffect, useState } from "react";
import LoanService from "@/services/api/LoanService";
import { reloadCollateralTypes } from "@/hooks/useCollateralTypes";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { ChevronDown, ChevronRight, Eye, EyeOff, Loader2, Lock, Pencil, Plus, Trash2 } from "lucide-react";

/* Settings → Collateral types: the built-in types and the lender's own, and
   for each one the fields staff fill in (built-in fields are fixed; the rest
   are loans.CustomField rows with entity=collateral, collateral_type=key).
   Every type also has the standard fields: name, serial no., value when new,
   second-hand value, forced-sale value and status. */

const FIELD_TYPES = [
  ["text", "Text"], ["textarea", "Long text"], ["number", "Whole number"], ["decimal", "Number with decimals"],
  ["money", "Amount"], ["date", "Date"], ["month", "Month / year"], ["dropdown", "Dropdown"],
  ["checkbox", "Yes / no"], ["phone", "Phone number"], ["link", "Web link"],
];
const STANDARD = ["Name", "Serial no.", "Value when new", "Second-hand value", "Forced-sale value", "Status"];
const EMPTY_FIELD = { label: "", field_type: "text", options: "", required: false, unique: false, help_text: "" };
const select = "mt-1 w-full rounded-md border border-input bg-background px-2 py-2 text-sm";

const errText = (e) => {
  const d = e?.response?.data;
  if (!d) return "Something went wrong.";
  return typeof d === "string" ? d : Object.values(d).flat().join(" ");
};

let cached = null;

export default function CollateralTypesCard() {
  const [data, setData] = useState(cached);
  const [open, setOpen] = useState(null);          // type key expanded
  const [newType, setNewType] = useState("");
  const [renaming, setRenaming] = useState(null);  // {id, label}
  const [form, setForm] = useState(null);          // field being added / edited (with type key)
  const [busy, setBusy] = useState(null);
  const [msg, setMsg] = useState(null);

  const load = () => LoanService.listCollateralTypes({ all: true })
    .then((d) => { cached = d; setData(d); })
    .catch(() => { if (!cached) setData(false); });
  useEffect(() => { load(); }, []);

  if (data === false) return <p className="text-xs text-destructive">Couldn't load collateral types.</p>;
  if (!data) return <p className="text-xs text-muted-foreground flex items-center gap-1.5"><Loader2 className="h-3.5 w-3.5 animate-spin" /> Loading…</p>;

  const run = async (key, fn) => {
    setBusy(key); setMsg(null);
    try { await fn(); await load(); reloadCollateralTypes(); return true; }
    catch (e) { setMsg(errText(e)); return false; }
    finally { setBusy(null); }
  };

  const addType = () => run("add-type", async () => {
    const t = await LoanService.addCollateralType(newType.trim());
    setNewType(""); setOpen(t.key);
  });

  const fieldsOf = (t) => {
    const ids = new Set(t.custom_field_ids);
    return data.custom_fields.filter((f) => ids.has(f.id));
  };

  const saveField = () => run("field", async () => {
    const payload = {
      label: form.label.trim(), entity: "collateral", field_type: form.field_type, required: form.required,
      unique: form.unique, help_text: form.help_text,
      options: form.field_type === "dropdown" ? form.options.split("\n").map((o) => o.trim()).filter(Boolean) : [],
    };
    if (form.id) await LoanService.updateCustomField(form.id, payload);
    else await LoanService.addCustomField({ ...payload, collateral_type: form.typeKey, products: [] });
    setForm(null);
  });

  const removeField = (f) => {
    const where = f.collateral_type ? "" : " It's on every collateral type.";
    if (!window.confirm(`Remove "${f.label}"?${where} Values already saved stay on the records.`)) return;
    run(`del-${f.id}`, () => LoanService.deleteCustomField(f.id));
  };

  return (
    // Sits inside the settings <form>: Enter in these inputs must not submit it.
    <div className="space-y-4" onKeyDown={(e) => { if (e.key === "Enter" && e.target.tagName === "INPUT") e.preventDefault(); }}>
      <p className="text-xs text-muted-foreground">
        The kinds of collateral you take, and what staff fill in for each. Every type has
        {" "}<span className="font-medium text-foreground">{STANDARD.join(", ")}</span>; add your own fields on top.
        These show on Register Client, the client's profile and loan collateral.
      </p>

      <ul className="divide-y divide-border rounded-lg border">
        {data.types.map((t) => {
          const isOpen = open === t.key;
          const custom = fieldsOf(t);
          return (
            <li key={t.id} className={t.is_active ? "" : "bg-muted/40"}>
              <div className="flex items-center gap-2 px-3 py-2">
                <button type="button" className="flex flex-1 min-w-0 items-center gap-2 text-left" onClick={() => setOpen(isOpen ? null : t.key)}>
                  {isOpen ? <ChevronDown className="h-4 w-4 text-muted-foreground" /> : <ChevronRight className="h-4 w-4 text-muted-foreground" />}
                  {renaming?.id === t.id ? null : (
                    <span className={`text-sm font-medium truncate ${t.is_active ? "" : "text-muted-foreground line-through"}`}>{t.label}</span>
                  )}
                  {renaming?.id !== t.id && (
                    <span className="text-[11px] text-muted-foreground shrink-0">
                      {t.is_builtin ? "Built-in" : "Custom"} · {t.fields.length + custom.length} field{t.fields.length + custom.length === 1 ? "" : "s"}
                    </span>
                  )}
                </button>
                {renaming?.id === t.id && (
                  <div className="flex flex-1 items-center gap-1.5">
                    <Input className="h-8" value={renaming.label} autoFocus onChange={(e) => setRenaming({ ...renaming, label: e.target.value })} />
                    <Button type="button" size="sm" className="h-8" disabled={busy === `rename-${t.id}` || !renaming.label.trim()}
                      onClick={async () => { if (await run(`rename-${t.id}`, () => LoanService.updateCollateralType(t.id, { label: renaming.label }))) setRenaming(null); }}>
                      Save
                    </Button>
                    <Button type="button" size="sm" variant="ghost" className="h-8" onClick={() => setRenaming(null)}>Cancel</Button>
                  </div>
                )}
                {renaming?.id !== t.id && (
                  <div className="flex items-center gap-0.5 shrink-0">
                    <button type="button" title="Rename" className="flex h-7 w-7 items-center justify-center rounded-md text-muted-foreground hover:bg-muted hover:text-brand-primary"
                      onClick={() => setRenaming({ id: t.id, label: t.label })}><Pencil className="h-3.5 w-3.5" /></button>
                    {t.key !== "other" && (
                      <button type="button" title={t.is_active ? "Hide (can't be picked for new collateral)" : "Show again"}
                        className="flex h-7 w-7 items-center justify-center rounded-md text-muted-foreground hover:bg-muted hover:text-brand-primary"
                        disabled={busy === `toggle-${t.id}`}
                        onClick={() => run(`toggle-${t.id}`, () => LoanService.updateCollateralType(t.id, { is_active: !t.is_active }))}>
                        {busy === `toggle-${t.id}` ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : t.is_active ? <Eye className="h-3.5 w-3.5" /> : <EyeOff className="h-3.5 w-3.5" />}
                      </button>
                    )}
                    {!t.is_builtin && (
                      <button type="button" title="Delete" className="flex h-7 w-7 items-center justify-center rounded-md text-muted-foreground hover:bg-muted hover:text-destructive"
                        onClick={() => { if (window.confirm(`Delete the "${t.label}" type and its fields?`)) run(`del-type-${t.id}`, () => LoanService.deleteCollateralType(t.id)); }}>
                        <Trash2 className="h-3.5 w-3.5" />
                      </button>
                    )}
                  </div>
                )}
              </div>

              {isOpen && (
                <div className="px-3 pb-3 pl-9 space-y-2">
                  <TypePercentages type={t} busy={busy === `pct-${t.id}`}
                    onSave={(patch) => run(`pct-${t.id}`, () => LoanService.updateCollateralType(t.id, patch))} />
                  <ul className="space-y-1">
                    <li className="flex items-center gap-2 text-xs text-muted-foreground">
                      <Lock className="h-3 w-3 shrink-0" />
                      <span>{[...STANDARD.filter((s) => s !== "Serial no."), t.serial_label].join(" · ")}</span>
                    </li>
                    {t.fields.map((f) => (
                      <li key={f.field} className="flex items-center gap-2 text-xs text-muted-foreground">
                        <Lock className="h-3 w-3 shrink-0" />
                        <span>{f.label}</span>
                        {f.required && <span className="text-[10px] font-bold capitalize text-destructive">required on loans</span>}
                      </li>
                    ))}
                    {custom.map((f) => (
                      <li key={f.id} className="flex items-center gap-2 text-sm">
                        <span className="flex-1 min-w-0 truncate">
                          {f.label}
                          <span className="ml-1.5 text-[11px] text-muted-foreground">
                            {FIELD_TYPES.find(([k]) => k === f.field_type)?.[1]}
                            {f.field_type === "dropdown" && ` (${(f.options || []).join(", ")})`}
                            {!f.collateral_type && " · every type"}
                            {(f.products || []).length > 0 && " · some products only"}
                          </span>
                          {f.required && <span className="ml-1.5 text-[10px] font-bold capitalize text-destructive">required on loans</span>}
                          {f.unique && <span className="ml-1.5 text-[10px] font-bold capitalize text-amber-600">unique</span>}
                        </span>
                        <button type="button" className="text-xs text-brand-primary hover:underline"
                          onClick={() => setForm({ ...EMPTY_FIELD, ...f, options: (f.options || []).join("\n"), typeKey: t.key })}>Edit</button>
                        <button type="button" className="text-muted-foreground hover:text-destructive" title="Remove" onClick={() => removeField(f)}>
                          {busy === `del-${f.id}` ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Trash2 className="h-3.5 w-3.5" />}
                        </button>
                      </li>
                    ))}
                  </ul>

                  {form?.typeKey === t.key ? (
                    <div className="rounded-lg border border-brand-primary/30 bg-brand-primary/5 p-3 space-y-3">
                      <div className="grid gap-3 sm:grid-cols-2">
                        <label className="text-xs font-medium">Label
                          <Input className="mt-1" value={form.label} autoFocus placeholder="e.g. Value when new"
                            onChange={(e) => setForm({ ...form, label: e.target.value })} />
                        </label>
                        <label className="text-xs font-medium">Type
                          <select className={select} value={form.field_type} onChange={(e) => setForm({ ...form, field_type: e.target.value })}>
                            {FIELD_TYPES.map(([k, v]) => <option key={k} value={k}>{v}</option>)}
                          </select>
                        </label>
                        {form.field_type === "dropdown" && (
                          <label className="text-xs font-medium sm:col-span-2">Choices (one per line)
                            <textarea className="mt-1 w-full rounded-md border border-input bg-background px-2 py-1.5 text-sm" rows={3}
                              value={form.options} onChange={(e) => setForm({ ...form, options: e.target.value })} />
                          </label>
                        )}
                        <label className="text-xs font-medium sm:col-span-2">Help text
                          <Input className="mt-1" value={form.help_text} onChange={(e) => setForm({ ...form, help_text: e.target.value })} />
                        </label>
                        <label className="flex items-center gap-2 text-xs"><input type="checkbox" className="h-4 w-4 accent-brand-primary" checked={form.required}
                          onChange={(e) => setForm({ ...form, required: e.target.checked })} /> Required when applying for a loan</label>
                        <label className="flex items-center gap-2 text-xs"><input type="checkbox" className="h-4 w-4 accent-brand-primary" checked={form.unique}
                          onChange={(e) => setForm({ ...form, unique: e.target.checked })} /> No two open loans with the same value</label>
                      </div>
                      <div className="flex justify-end gap-2">
                        <Button type="button" variant="ghost" size="sm" onClick={() => setForm(null)} disabled={busy === "field"}>Cancel</Button>
                        <Button type="button" size="sm" onClick={saveField} disabled={busy === "field" || !form.label.trim()}>
                          {busy === "field" && <Loader2 className="mr-1 h-3.5 w-3.5 animate-spin" />}Save field
                        </Button>
                      </div>
                    </div>
                  ) : (
                    <Button type="button" size="sm" variant="outline" className="h-7 gap-1 text-[11px]"
                      onClick={() => setForm({ ...EMPTY_FIELD, typeKey: t.key })}>
                      <Plus className="h-3 w-3" /> Add field to {t.label}
                    </Button>
                  )}
                </div>
              )}
            </li>
          );
        })}
      </ul>

      <div className="flex items-end gap-2">
        <label className="text-xs font-medium flex-1">New collateral type
          <Input className="mt-1" value={newType} placeholder="e.g. Livestock, Motorbike, Shares"
            onChange={(e) => setNewType(e.target.value)}
            onKeyDown={(e) => { if (e.key === "Enter" && newType.trim()) { e.preventDefault(); addType(); } }} />
        </label>
        <Button type="button" className="gap-1.5" disabled={!newType.trim() || busy === "add-type"} onClick={addType}>
          {busy === "add-type" ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Plus className="h-3.5 w-3.5" />} Add type
        </Button>
      </div>

      {msg && <p className="text-xs text-destructive">{msg}</p>}
    </div>
  );
}


/* Forced-sale value and lending limit as a % of the second-hand value, per type. Saved on blur. */
function TypePercentages({ type, busy, onSave }) {
  const [vals, setVals] = useState({
    forced_sale_pct: type.forced_sale_pct != null ? String(Number(type.forced_sale_pct)) : "",
    lending_pct: type.lending_pct != null ? String(Number(type.lending_pct)) : "",
  });
  const save = (key) => {
    const was = type[key] != null ? String(Number(type[key])) : "";
    if (vals[key].trim() !== was) onSave({ [key]: vals[key].trim() || null });
  };
  const box = (key, label, hint) => (
    <label className="text-xs font-medium">
      {label}
      <div className="mt-1 flex items-center gap-1.5">
        <Input className="h-8 w-20" type="number" min="0" max="100" step="0.5" value={vals[key]}
          onChange={(e) => setVals({ ...vals, [key]: e.target.value })} onBlur={() => save(key)} />
        <span className="text-muted-foreground">%</span>
      </div>
      <span className="mt-0.5 block text-[11px] font-normal text-muted-foreground">{hint}</span>
    </label>
  );
  return (
    <div className="flex flex-wrap items-start gap-4 rounded-lg border border-border px-3 py-2">
      {box("forced_sale_pct", "Forced-sale value", "Of second-hand value, when staff leave it blank")}
      {box("lending_pct", "Lending limit", "Most you lend against the item")}
      {busy && <Loader2 className="h-3.5 w-3.5 animate-spin text-muted-foreground mt-6" />}
    </div>
  );
}
