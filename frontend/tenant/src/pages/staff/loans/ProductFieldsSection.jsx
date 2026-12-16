import { useEffect, useState } from "react";
import LoanService from "@/services/api/LoanService";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { ChevronDown, ClipboardList, Loader2, Plus, Tags, Trash2, Wand2, X } from "lucide-react";
import { SETTLEMENT_MODES } from "./SettlementDialog";
import useCollateralTypes from "@/hooks/useCollateralTypes";

/* What a loan on this product asks for: its collateral and its own fields
   (school, employer, logbook no.…). Templates fill both in one click.

   Without a productId (the Add Loan Product wizard) nothing is saved here:
   every change goes to onDraftChange, and saveProductFieldsDraft() writes it
   once the product exists. */

const FIELD_TYPES = [
  ["text", "Text"], ["textarea", "Long text"], ["number", "Whole number"], ["decimal", "Number with decimals"],
  ["money", "Amount"], ["date", "Date"], ["month", "Month / year"], ["dropdown", "Dropdown"],
  ["checkbox", "Yes / no"], ["phone", "Phone number"], ["link", "Web link"],
];
const EMPTY_FIELD = { label: "", entity: "loan", field_type: "text", options: "", required: false, unique: false,
                      help_text: "", only_this_product: true, item_types: [] };
// Who a product's loans may be paid to (backend loans.services.payee.KINDS).
const PAYEE_KINDS = [["borrower", "The borrower"], ["supplier", "A supplier (school, shop, garage…)"], ["individual", "Another person"]];
const select = "mt-1 w-full rounded-md border border-input bg-background px-2 py-2 text-sm";
// Saved fields carry options as a list; wizard drafts keep the form's one-per-line text.
const optionList = (o) => (typeof o === "string" ? o.split("\n").map((x) => x.trim()).filter(Boolean) : o || []);

export const PRODUCT_FIELDS_DRAFT = {
  rule: { collateral_type: "", collateral_required: false, collateral_cap: false },
  settle: { settlement_interest_mode: "prorata", settlement_fee_mode: "all", daily_interest: false, min_interest_days: "" },
  checkoff: { checkoff: false, affordability_check: "off" },
  payee: { payee_options: ["borrower", "supplier", "individual"] },
  template: "",   // applied template key
  fields: [],     // template fields (fromTemplate) and fields added by hand
};

// JSON PATCH: an empty minimum is null (the create form sends "" in its multipart body).
const settlePayload = (s) => ({ ...s, min_interest_days: s.min_interest_days === "" || s.min_interest_days == null
  ? null : Number(s.min_interest_days) });

const fieldPayload = (f, productId, collateralType, typeIds = []) => ({
  label: f.label.trim(), entity: f.entity, field_type: f.field_type, required: f.required,
  unique: f.unique, help_text: f.help_text,
  options: f.field_type === "dropdown" ? f.options.split("\n").map((o) => o.trim()).filter(Boolean) : [],
  // Keep the field on any other products it's already on.
  products: f.only_this_product ? Array.from(new Set([...(f.products || []), Number(productId)])) : [],
  collateral_type: f.entity === "collateral" && f.only_this_product ? collateralType : "",
  // This product's item types it's for (none = every type); other products' choices are kept.
  categories: [...(f.categories || []).filter((id) => !typeIds.includes(id)), ...(f.item_types || [])],
});

/* "TV, Laptop only" for a field limited to some of this product's item types. */
const typeNote = (f, types) => {
  const names = types.filter((t) => (f.categories || []).includes(t.id)).map((t) => t.name);
  if (names.length) return ` · ${names.join(", ")} only`;
  return (f.for || []).length ? ` · ${f.for.join(", ")} only` : "";
};

/* Write a wizard draft to the product just created (collateral, check-off and
   settlement already went in with the create). Returns what failed. */
export async function saveProductFieldsDraft(productId, draft) {
  const failed = [];
  if (draft.template) {
    try {
      const { fields: attached } = await LoanService.applyProductTemplate(productId, draft.template);
      // Template fields removed in the wizard come off again.
      const kept = new Set(draft.fields.filter((f) => f.fromTemplate).map((f) => `${f.entity}:${f.label}`));
      for (const f of attached.filter((a) => !kept.has(`${a.entity}:${a.label}`))) {
        if ((f.products || []).length > 1) {
          await LoanService.updateCustomField(f.id, { products: f.products.filter((id) => id !== Number(productId)) });
        } else {
          await LoanService.deleteCustomField(f.id);
        }
      }
      // The template overwrites collateral and check-off; the wizard's choices win.
      await LoanService.updateProductCollateralRule(productId, { ...draft.rule, ...draft.checkoff, ...settlePayload(draft.settle) });
    } catch { failed.push("the template"); }
  }
  for (const f of draft.fields.filter((x) => !x.fromTemplate)) {
    try { await LoanService.addCustomField(fieldPayload({ ...f, products: [] }, productId, draft.rule.collateral_type)); }
    catch { failed.push(`field "${f.label}"`); }
  }
  return failed;
}

export default function ProductFieldsSection({ productId, productName, draft, onDraftChange }) {
  const isDraft = !productId;
  const collateralTypes = useCollateralTypes();
  const [product, setProduct] = useState(null);
  const [rule, setRule] = useState(draft?.rule ?? PRODUCT_FIELDS_DRAFT.rule);
  const [settle, setSettle] = useState(draft?.settle ?? PRODUCT_FIELDS_DRAFT.settle);
  const [checkoff, setCheckoff] = useState(draft?.checkoff ?? PRODUCT_FIELDS_DRAFT.checkoff);
  const [payee, setPayee] = useState(draft?.payee ?? PRODUCT_FIELDS_DRAFT.payee);
  const [fields, setFields] = useState(draft?.fields ?? []);
  const [applied, setApplied] = useState(draft?.template ?? "");
  const [templates, setTemplates] = useState([]);
  const [template, setTemplate] = useState("");
  const [form, setForm] = useState(null);
  const [busy, setBusy] = useState(null);
  const [message, setMessage] = useState(null);
  const [types, setTypes] = useState([]);       // item types (TV, Laptop…) — saved products only
  const [newType, setNewType] = useState("");
  const [showFields, setShowFields] = useState(false);
  const typeIds = types.map((t) => t.id);

  const load = async () => {
    const [p, loanFields, collFields, cats] = await Promise.all([
      LoanService.getLoanProduct(productId),
      LoanService.listCustomFields({ entity: "loan", product: productId }),
      LoanService.listCustomFields({ entity: "collateral", product: productId }),
      LoanService.listProductCategories(productId),
    ]);
    setProduct(p);
    setTypes(cats);
    setRule({ collateral_type: p.collateral_type || "", collateral_required: !!p.collateral_required, collateral_cap: !!p.collateral_cap });
    setCheckoff({ checkoff: !!p.checkoff, affordability_check: p.affordability_check || "off" });
    setPayee({ payee_options: p.payee_options?.length ? p.payee_options : PRODUCT_FIELDS_DRAFT.payee.payee_options });
    setSettle({ settlement_interest_mode: p.settlement_interest_mode || "prorata",
                settlement_fee_mode: p.settlement_fee_mode || "all",
                daily_interest: !!p.daily_interest, min_interest_days: p.min_interest_days ?? "" });
    setFields([...loanFields, ...collFields]);
  };
  useEffect(() => {
    if (!isDraft) load().catch(() => setMessage({ error: true, text: "Could not load this product's fields." }));
    LoanService.listProductTemplates().then(setTemplates).catch(() => setTemplates([]));
  }, [productId]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    if (isDraft) onDraftChange?.({ rule, settle, checkoff, payee, template: applied, fields });
  }, [rule, settle, checkoff, payee, applied, fields]); // eslint-disable-line react-hooks/exhaustive-deps

  const saveRule = async (next) => {
    setRule(next);
    if (isDraft) return;
    setBusy("rule"); setMessage(null);
    try { await LoanService.updateProductCollateralRule(productId, next); setMessage({ text: "Collateral rule saved." }); }
    catch { setMessage({ error: true, text: "Could not save the collateral rule." }); }
    finally { setBusy(null); }
  };

  const saveCheckoff = async (next) => {
    setCheckoff(next);
    if (isDraft) return;
    setBusy("checkoff"); setMessage(null);
    try { await LoanService.updateProductCollateralRule(productId, next); setMessage({ text: "Check-off settings saved." }); }
    catch { setMessage({ error: true, text: "Could not save the check-off settings." }); }
    finally { setBusy(null); }
  };

  const togglePayee = async (kind, on) => {
    const chosen = new Set(payee.payee_options);
    if (on) chosen.add(kind); else chosen.delete(kind);
    if (!chosen.size) { setMessage({ error: true, text: "Leave at least one: who would the money go to?" }); return; }
    const next = { payee_options: PAYEE_KINDS.map(([k]) => k).filter((k) => chosen.has(k)) };
    setPayee(next);
    if (isDraft) return;
    setBusy("payee"); setMessage(null);
    try { await LoanService.updateProductCollateralRule(productId, next); setMessage({ text: "Payment options saved." }); }
    catch { setMessage({ error: true, text: "Could not save the payment options." }); }
    finally { setBusy(null); }
  };

  const saveSettle = async (next) => {
    setSettle(next);
    if (isDraft) return;
    setBusy("settle"); setMessage(null);
    try { await LoanService.updateProductCollateralRule(productId, settlePayload(next)); setMessage({ text: "Early settlement defaults saved." }); }
    catch (err) {
      const data = err?.response?.data || {};
      const why = [data.daily_interest, data.min_interest_days].flat().filter(Boolean)[0];
      setMessage({ error: true, text: why || "Could not save the early settlement defaults." });
    }
    finally { setBusy(null); }
  };

  const applyTemplate = async () => {
    if (!template) return;
    if (isDraft) {
      const t = templates.find((x) => x.key === template);
      setRule((r) => ({ collateral_type: t.collateral_type, collateral_required: t.collateral_required, collateral_cap: !!t.collateral_type && !!r.collateral_cap }));
      setCheckoff((c) => ({ checkoff: t.checkoff ?? c.checkoff, affordability_check: t.affordability_check ?? c.affordability_check }));
      setFields((fs) => [
        ...fs.filter((f) => !f.fromTemplate),
        ...t.fields.map((f, i) => ({ ...EMPTY_FIELD, ...f, id: `tpl-${t.key}-${i}`, products: [0], fromTemplate: true })),
      ]);
      setApplied(t.key);
      setMessage({ text: "Template applied — remove any field you don't need." });
      return;
    }
    setBusy("template"); setMessage(null);
    try {
      await LoanService.applyProductTemplate(productId, template);
      await load();
      setMessage({ text: "Template applied — edit or remove any field below." });
    } catch { setMessage({ error: true, text: "Could not apply the template." }); }
    finally { setBusy(null); }
  };

  const saveField = async () => {
    if (isDraft) {
      // Kept in the form's own shape (options as text) so Edit and the final save read it back as-is.
      const f = { ...form, id: form.id || `draft-${Date.now()}`, products: form.only_this_product ? [0] : [] };
      setFields((fs) => (form.id ? fs.map((x) => (x.id === form.id ? f : x)) : [...fs, f]));
      setForm(null);
      return;
    }
    setBusy("field"); setMessage(null);
    const payload = fieldPayload(form, productId, rule.collateral_type, typeIds);
    try {
      if (form.id) await LoanService.updateCustomField(form.id, payload);
      else await LoanService.addCustomField(payload);
      setForm(null); await load();
    } catch (err) {
      const d = err?.response?.data;
      setMessage({ error: true, text: d && typeof d === "object" ? Object.values(d).flat().join(" ") : "Could not save the field." });
    } finally { setBusy(null); }
  };

  const removeField = async (f) => {
    if (isDraft) { setFields((fs) => fs.filter((x) => x.id !== f.id)); return; }
    const shared = !(f.products || []).length || (f.products || []).length > 1;
    const text = shared
      ? `"${f.label}" is used by other products too. Remove it everywhere? Values already saved on loans are kept.`
      : `Remove "${f.label}"? Values already saved on loans are kept.`;
    if (!window.confirm(text)) return;
    if (shared && (f.products || []).length > 1) {
      await LoanService.updateCustomField(f.id, { products: f.products.filter((id) => id !== Number(productId)) });
    } else {
      await LoanService.deleteCustomField(f.id);
    }
    load();
  };

  // ── Item types ──
  const typeError = (err, fallback) => {
    const d = err?.response?.data;
    return d && typeof d === "object" ? Object.values(d).flat().join(" ") : fallback;
  };
  const addType = async (data) => {
    setBusy("type"); setMessage(null);
    try {
      setTypes(await LoanService.addProductCategory(productId, data));
      setNewType("");
      if (data.defaults) {
        await load();
        setMessage({ text: rule.collateral_type === "electronics"
          ? "Added TV, Laptop, Tablet and Phone with their fields."
          : "Added TV, Laptop, Tablet and Phone. Apply the Electronics template for their item fields (screen size, RAM…), or add your own." });
      }
    } catch (err) { setMessage({ error: true, text: typeError(err, "Could not add the item type.") }); }
    finally { setBusy(null); }
  };
  const renameType = async (t) => {
    const name = window.prompt("Rename item type", t.name);
    if (!name || name.trim() === t.name) return;
    try { setTypes(await LoanService.updateProductCategory(t.id, { name: name.trim() })); }
    catch (err) { setMessage({ error: true, text: typeError(err, "Could not rename it.") }); }
  };
  const showType = async (t) => {
    try { setTypes(await LoanService.updateProductCategory(t.id, { is_active: true })); }
    catch (err) { setMessage({ error: true, text: typeError(err, "Could not show it again.") }); }
  };
  const removeType = async (t) => {
    if (!window.confirm(`Remove ${t.name}? Fields made only for ${t.name} go with it.`)) return;
    try {
      const r = await LoanService.deleteProductCategory(t.id);
      await load();
      setMessage(r.hidden ? { text: r.detail } : null);
    } catch (err) { setMessage({ error: true, text: typeError(err, "Could not remove it.") }); }
  };

  const tpl = templates.find((t) => t.key === template);
  const draftTypes = isDraft ? (templates.find((t) => t.key === applied)?.categories || []) : [];

  return (
    <div className="rounded-2xl border border-border bg-card p-5 space-y-5">
      <div>
        <h3 className="text-base font-bold flex items-center gap-2"><ClipboardList className="h-4 w-4 text-brand-primary" /> Loan details & collateral</h3>
        <p className="text-xs text-muted-foreground mt-0.5">Extra details staff record when applying.</p>
      </div>

      <div className="rounded-lg border border-dashed border-brand-primary/40 bg-brand-primary/5 p-3 flex flex-wrap items-end gap-2">
        <label className="text-xs font-medium flex-1 min-w-[200px]">Template <span className="font-normal text-muted-foreground">(optional)</span>
          <select className={select} value={template} onChange={(e) => setTemplate(e.target.value)}>
            <option value="">Choose…</option>
            {templates.map((t) => <option key={t.key} value={t.key}>{t.label}</option>)}
          </select>
        </label>
        <Button size="sm" className="gap-1.5" onClick={applyTemplate} disabled={!template || !!busy}>
          {busy === "template" ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Wand2 className="h-3.5 w-3.5" />} Apply
        </Button>
        {tpl && (
          <p className="w-full text-[11px] text-muted-foreground truncate"
             title={[...(tpl.collateral_fields || []).map((f) => f.label), ...tpl.fields.map((f) => f.label)].join(", ")}>
            Adds: {[...(tpl.collateral_fields || []).map((f) => f.label), ...tpl.fields.map((f) => f.label)].join(", ")}
          </p>
        )}
      </div>

      <div>
        <div className="flex items-center justify-between mb-1">
          <p className="text-xs font-bold capitalize tracking-wide text-muted-foreground flex items-center gap-1.5">
            <Tags className="h-3.5 w-3.5 text-brand-primary" /> Item types
          </p>
          {/* The electronics starter set only fits products for electronics (or with no collateral yet):
              on a vehicle or land product it made every application ask for "TV / Laptop…". */}
          {!isDraft && !types.length && (!rule?.collateral_type || rule.collateral_type === "electronics") && (
            <Button type="button" size="sm" variant="outline" className="h-7 gap-1 text-[11px]" disabled={!!busy}
              onClick={() => addType({ defaults: true })}>
              {busy === "type" ? <Loader2 className="h-3 w-3 animate-spin" /> : <Plus className="h-3 w-3" />} TV, Laptop, Tablet, Phone
            </Button>
          )}
        </div>
        <p className="text-[11px] text-muted-foreground mb-2">
          One product, many items: the applicant picks the type, and each type can ask for its own fields.
        </p>
        {isDraft ? (
          draftTypes.length ? (
            <div className="flex flex-wrap gap-1.5">
              {draftTypes.map((n) => <span key={n} className="rounded-full border px-2.5 py-1 text-xs font-medium">{n}</span>)}
              <span className="text-[11px] text-muted-foreground self-center">— add or rename types after saving.</span>
            </div>
          ) : (
            <p className="text-xs text-muted-foreground italic">Save the product first, then add types (or apply the Electronics template).</p>
          )
        ) : (
          <>
            {types.length > 0 && (
              <div className="flex flex-wrap gap-1.5 mb-2">
                {types.map((t) => (
                  <span key={t.id} className={`inline-flex items-center gap-1 rounded-full border px-2.5 py-1 text-xs font-medium ${t.is_active ? "" : "opacity-50 line-through"}`}>
                    <button type="button" className="hover:underline" title="Rename" onClick={() => renameType(t)}>{t.name}</button>
                    {t.loans > 0 && <span className="text-[10px] text-muted-foreground">({t.loans})</span>}
                    {t.is_active ? (
                      <button type="button" title="Remove" className="text-muted-foreground hover:text-destructive" onClick={() => removeType(t)}>
                        <X className="h-3 w-3" />
                      </button>
                    ) : (
                      <button type="button" className="text-[10px] text-brand-primary no-underline" onClick={() => showType(t)}>show</button>
                    )}
                  </span>
                ))}
              </div>
            )}
            {/* Not a <form>: this section can sit inside the product edit form. */}
            <div className="flex gap-2">
              <Input className="h-8 text-sm max-w-xs" value={newType} onChange={(e) => setNewType(e.target.value)}
                onKeyDown={(e) => { if (e.key === "Enter") { e.preventDefault(); if (newType.trim()) addType({ name: newType.trim() }); } }}
                placeholder={types.length ? "Add a type, e.g. Woofer" : "e.g. TV"} />
              <Button type="button" size="sm" variant="outline" className="h-8 gap-1 text-xs" disabled={!newType.trim() || !!busy}
                onClick={() => addType({ name: newType.trim() })}>
                <Plus className="h-3 w-3" /> Add type
              </Button>
            </div>
          </>
        )}
      </div>

      <div className="grid gap-3 sm:grid-cols-2">
        <label className="text-xs font-medium">Collateral
          <select className={select} value={rule.collateral_type} disabled={busy === "rule"}
            onChange={(e) => saveRule({ ...rule, collateral_type: e.target.value, collateral_required: e.target.value ? rule.collateral_required : false, collateral_cap: e.target.value ? !!rule.collateral_cap : false })}>
            <option value="">None</option>
            {collateralTypes.types.filter((t) => t.is_active || t.key === rule.collateral_type)
              .map((t) => <option key={t.key} value={t.key}>{t.label}</option>)}
            {rule.collateral_type && !collateralTypes.types.some((t) => t.key === rule.collateral_type) && (
              <option value={rule.collateral_type}>{rule.collateral_type}</option>
            )}
          </select>
        </label>
        <label className="flex items-center gap-2 text-xs font-medium sm:mt-6">
          <input type="checkbox" className="h-4 w-4 accent-brand-primary" disabled={!rule.collateral_type || busy === "rule"}
            checked={rule.collateral_required} onChange={(e) => saveRule({ ...rule, collateral_required: e.target.checked })} />
          Required when applying
        </label>
        <label className="flex items-center gap-2 text-xs font-medium sm:col-span-2">
          <input type="checkbox" className="h-4 w-4 accent-brand-primary" disabled={!rule.collateral_type || busy === "rule"}
            checked={!!rule.collateral_cap} onChange={(e) => saveRule({ ...rule, collateral_cap: e.target.checked })} />
          Don't approve more than the collateral allows (its value × the type's lending %, or its full value if none is set)
        </label>
      </div>

      <div className="space-y-2">
        <p className="text-xs font-bold capitalize tracking-wide text-muted-foreground">Pay the loan money to</p>
        <div className="flex flex-wrap gap-x-5 gap-y-2">
          {PAYEE_KINDS.map(([k, label]) => (
            <label key={k} className="flex items-center gap-2 text-xs font-medium">
              <input type="checkbox" className="h-4 w-4 accent-brand-primary" disabled={busy === "payee"}
                checked={payee.payee_options.includes(k)} onChange={(e) => togglePayee(k, e.target.checked)} />
              {label}
            </label>
          ))}
        </div>
        <p className="text-[11px] text-muted-foreground">
          The loan form offers only these. For a supplier or another person, staff enter their name and how they're paid
          (MTN, Airtel, bank, cash or other).
        </p>
      </div>

      <div className="grid gap-3 sm:grid-cols-2">
        <p className="sm:col-span-2 text-xs font-bold capitalize tracking-wide text-muted-foreground">Payslip loans</p>
        <label className="text-xs font-medium">One-third rule
          <select className={select} value={checkoff.affordability_check} disabled={busy === "checkoff"}
            onChange={(e) => saveCheckoff({ ...checkoff, affordability_check: e.target.value })}>
            <option value="off">Off</option>
            <option value="warn">Warn and flag for review</option>
            <option value="block">Block (an approver can override)</option>
          </select>
        </label>
        <label className="flex items-center gap-2 text-xs font-medium sm:mt-6">
          <input type="checkbox" className="h-4 w-4 accent-brand-primary" disabled={busy === "checkoff"} checked={checkoff.checkoff}
            onChange={(e) => saveCheckoff({ ...checkoff, checkoff: e.target.checked })} />
          Repaid by the employer (check-off)
        </label>
      </div>

      <div className="grid gap-3 sm:grid-cols-2">
        <p className="sm:col-span-2 text-xs font-bold capitalize tracking-wide text-muted-foreground">
          Early settlement
        </p>
        <label className="text-xs font-medium">Interest
          <select className={select} value={settle.settlement_interest_mode} disabled={busy === "settle"}
            onChange={(e) => saveSettle({ ...settle, settlement_interest_mode: e.target.value })}>
            {SETTLEMENT_MODES.map(([k, v]) => <option key={k} value={k}>{v}</option>)}
          </select>
        </label>
        <label className="text-xs font-medium">Fees
          <select className={select} value={settle.settlement_fee_mode} disabled={busy === "settle"}
            onChange={(e) => saveSettle({ ...settle, settlement_fee_mode: e.target.value })}>
            {SETTLEMENT_MODES.map(([k, v]) => <option key={k} value={k}>{v}</option>)}
          </select>
        </label>
        <label className="sm:col-span-2 flex items-start gap-2 text-xs font-medium">
          <input type="checkbox" className="mt-0.5 h-4 w-4 accent-brand-primary" disabled={busy === "settle"}
            checked={!!settle.daily_interest}
            onChange={(e) => saveSettle({ ...settle, daily_interest: e.target.checked,
                                          min_interest_days: e.target.checked ? settle.min_interest_days : "" })} />
          <span>
            Interest by the day (one-payment loans)
            <span className="block font-normal text-muted-foreground">
              The client pays interest only for the days they keep the money. Paying early settles the loan
              automatically; from the due date the full interest is owed.
            </span>
          </span>
        </label>
        {settle.daily_interest && (
          <label className="text-xs font-medium">Minimum days of interest
            <input type="number" min="1" className={select} placeholder="None" disabled={busy === "settle"}
              value={settle.min_interest_days ?? ""}
              onChange={(e) => setSettle({ ...settle, min_interest_days: e.target.value })}
              onBlur={() => saveSettle(settle)} />
          </label>
        )}
      </div>

      <div>
        <div className="flex items-center justify-between mb-2">
          <button type="button" onClick={() => setShowFields((v) => !v)} aria-expanded={showFields}
            className="flex items-center gap-1 text-xs font-bold capitalize tracking-wide text-muted-foreground hover:text-brand-primary">
            <ChevronDown className={`h-3.5 w-3.5 transition-transform ${showFields ? "" : "-rotate-90"}`} />
            Fields{fields.length > 0 && ` (${fields.length})`}
          </button>
          {!form && <Button size="sm" variant="outline" className="h-7 gap-1 text-[11px]" onClick={() => setForm({ ...EMPTY_FIELD })}><Plus className="h-3 w-3" /> Add field</Button>}
        </div>
        {!showFields ? null : fields.length === 0 ? (
          <p className="text-xs text-muted-foreground italic">No extra fields — most loans need none.</p>
        ) : (
          <ul className="divide-y divide-border rounded-lg border">
            {fields.map((f) => (
              <li key={f.id} className="flex items-center gap-3 px-3 py-2">
                <div className="flex-1 min-w-0">
                  <p className="text-sm font-medium">{f.label}
                    {f.required && <span className="ml-1.5 text-[10px] font-bold capitalize text-destructive">required</span>}
                    {f.unique && <span className="ml-1.5 text-[10px] font-bold capitalize text-amber-600">unique</span>}
                  </p>
                  <p className="text-[11px] text-muted-foreground">
                    {f.entity === "collateral" ? "Collateral" : "Loan"} · {FIELD_TYPES.find(([k]) => k === f.field_type)?.[1]}
                    {f.field_type === "dropdown" && ` (${optionList(f.options).join(", ")})`}
                    {!(f.products || []).length && " · every product"}
                    {typeNote(f, types)}
                  </p>
                </div>
                {!f.fromTemplate && (
                  <button type="button" className="text-xs text-brand-primary hover:underline"
                    onClick={() => setForm({ ...EMPTY_FIELD, ...f, options: optionList(f.options).join("\n"), only_this_product: !!(f.products || []).length,
                                             item_types: isDraft ? (f.item_types || []) : (f.categories || []).filter((id) => typeIds.includes(id)) })}>
                    Edit
                  </button>
                )}
                <button type="button" className="text-muted-foreground hover:text-destructive" title="Remove" onClick={() => removeField(f)}>
                  <Trash2 className="h-3.5 w-3.5" />
                </button>
              </li>
            ))}
          </ul>
        )}
      </div>

      {form && (
        <div className="rounded-lg border border-brand-primary/30 bg-brand-primary/5 p-4 space-y-3">
          <div className="grid gap-3 sm:grid-cols-3">
            <label className="text-xs font-medium sm:col-span-2">Label
              <Input className="mt-1" value={form.label} onChange={(e) => setForm({ ...form, label: e.target.value })} placeholder="e.g. Admission no." />
            </label>
            <label className="text-xs font-medium">On
              <select className={select} value={form.entity} disabled={!!form.id} onChange={(e) => setForm({ ...form, entity: e.target.value })}>
                <option value="loan">The loan</option>
                <option value="collateral" disabled={!rule.collateral_type}>The collateral</option>
              </select>
            </label>
            <label className="text-xs font-medium">Type
              <select className={select} value={form.field_type} onChange={(e) => setForm({ ...form, field_type: e.target.value })}>
                {FIELD_TYPES.map(([k, v]) => <option key={k} value={k}>{v}</option>)}
              </select>
            </label>
            <label className="text-xs font-medium sm:col-span-2">Help text
              <Input className="mt-1" value={form.help_text} onChange={(e) => setForm({ ...form, help_text: e.target.value })} />
            </label>
            {form.field_type === "dropdown" && (
              <label className="text-xs font-medium sm:col-span-3">Choices (one per line)
                <textarea className="mt-1 w-full rounded-md border border-input bg-background px-2 py-1.5 text-sm" rows={3}
                  value={form.options} onChange={(e) => setForm({ ...form, options: e.target.value })} />
              </label>
            )}
            <label className="flex items-center gap-2 text-xs"><input type="checkbox" className="h-4 w-4 accent-brand-primary" checked={form.required} onChange={(e) => setForm({ ...form, required: e.target.checked })} /> Required</label>
            <label className="flex items-center gap-2 text-xs"><input type="checkbox" className="h-4 w-4 accent-brand-primary" checked={form.unique} onChange={(e) => setForm({ ...form, unique: e.target.checked })} /> No two open loans with the same value</label>
            <label className="flex items-center gap-2 text-xs"><input type="checkbox" className="h-4 w-4 accent-brand-primary" checked={form.only_this_product} onChange={(e) => setForm({ ...form, only_this_product: e.target.checked })} /> Only on {product?.name || productName || "this product"}</label>
            {!isDraft && types.some((t) => t.is_active) && (
              <div className="sm:col-span-3">
                <p className="text-xs font-medium">For item types <span className="font-normal text-muted-foreground">(none ticked = every type)</span></p>
                <div className="mt-1 flex flex-wrap gap-3">
                  {types.filter((t) => t.is_active || form.item_types.includes(t.id)).map((t) => (
                    <label key={t.id} className="flex items-center gap-1.5 text-xs">
                      <input type="checkbox" className="h-4 w-4 accent-brand-primary" checked={form.item_types.includes(t.id)}
                        onChange={(e) => setForm({ ...form, item_types: e.target.checked
                          ? [...form.item_types, t.id] : form.item_types.filter((id) => id !== t.id) })} />
                      {t.name}
                    </label>
                  ))}
                </div>
              </div>
            )}
          </div>
          <div className="flex justify-end gap-2">
            <Button variant="ghost" size="sm" onClick={() => setForm(null)} disabled={busy === "field"}>Cancel</Button>
            <Button size="sm" onClick={saveField} disabled={busy === "field" || !form.label.trim()}>
              {busy === "field" && <Loader2 className="mr-1 h-3.5 w-3.5 animate-spin" />}Save field
            </Button>
          </div>
        </div>
      )}

      {message && <p className={`text-xs ${message.error ? "text-destructive" : "text-emerald-600"}`}>{message.text}</p>}
    </div>
  );
}
