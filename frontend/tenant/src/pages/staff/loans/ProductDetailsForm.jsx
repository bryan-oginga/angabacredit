import { useLocalization } from "@/contexts/localization/LocalizationContext";
import { useEffect, useState } from "react";
import LoanService from "@/services/api/LoanService";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import CustomFieldInput from "@/components/loans/CustomFieldInput";
import { Button } from "@/components/ui/button";
import { PhotoPicker } from "@/components/collateral/CollateralPhotos";
import { Car, ClipboardList, Landmark, Package, Plus, Tags, Trash2 } from "lucide-react";

/* The product's own application fields (school, employer…) and, for secured
   products, the collateral (vehicle: registration, logbook, chassis…). */

const COLLATERAL_TITLES = {
  vehicle: "Vehicle (logbook)", land: "Land (title deed)", electronics: "Item", household: "Household item",
  business: "Business asset", other: "Collateral",
};
const NAME_EXAMPLES = { vehicle: "e.g. Toyota Probox", land: "e.g. Plot in Ruiru", electronics: "e.g. HP EliteBook 840", household: "e.g. Sofa set" };
const NUMBER_FIELDS = new Set(["value_new", "valuation", "forced_sale_value", "year_of_manufacture", "mileage"]);
const DATE_FIELDS = new Set(["insurance_expiry", "tracker_expiry"]);

const newItem = () => ({ key: `item-${Date.now()}`, custom_fields: {}, photos: [] });
/* items: what secures the loan. The first takes the loan's item type (product_category); the others have their own. */
export const EMPTY_DETAILS = {
  product_category: "", custom_fields: {}, payee: { kind: "borrower" },
  items: [{ key: "item-1", custom_fields: {}, photos: [] }],
};
const MAX_ITEMS = 20;
const FORM_ONLY = new Set(["key", "photos", "custom_fields", "category"]);

/* A field shows when it's for every item type, or for the one chosen. */
export const fitsType = (f, typeId) => !(f.categories || []).length || f.categories.includes(Number(typeId));
const loanFieldsFor = (spec, value) => (spec?.loan_fields || []).filter((f) => fitsType(f, value.product_category));
const itemType = (value, item) => (item === value.items[0] ? value.product_category : item.category);
const itemFields = (spec, value, item) => (spec?.collateral?.custom_fields || []).filter((f) => fitsType(f, itemType(value, item)));

// Who the money can go to; the product limits these (spec.payee_options, LoanProduct.payee_options).
const PAYEE_KINDS = [["borrower", "The borrower"], ["supplier", "A supplier"], ["individual", "Another person"]];
const PAYEE_CHANNELS = [["mtn", "MTN Mobile Money"], ["airtel", "Airtel Money"], ["bank", "Bank transfer"], ["cash", "Cash"], ["other", "Other"]];
const MOBILE = new Set(["mtn", "airtel"]);
const payeeKinds = (spec) => (spec?.payee_options?.length ? spec.payee_options : PAYEE_KINDS.map(([k]) => k));
/* The kind in use: the one chosen, or the product's first if it doesn't allow that one. */
export const payeeKind = (spec, payee) => {
  const allowed = payeeKinds(spec);
  const kind = payee?.kind || (payee?.enabled ? "supplier" : "borrower");
  return allowed.includes(kind) ? kind : allowed[0];
};
const blank = (v) => v === undefined || v === null || String(v).trim() === "";

/* The items that go with the application: all but an untouched first one where collateral is optional. */
export function sentItems(spec, value) {
  if (!spec?.collateral_type) return [];
  return value.items.filter((c, i) => i > 0 || spec.collateral_required || c.photos.length > 0
    || Object.entries(c).some(([k, v]) => !FORM_ONLY.has(k) && !blank(v))
    || Object.values(c.custom_fields).some((v) => v !== false && !blank(v)));
}

/* Client-side check of required fields; the server checks everything again. */
export function missingDetails(spec, value) {
  if (!spec) return [];
  const missing = [];
  const types = spec.categories || [];
  if (types.length && !value.product_category) missing.push("Item type");
  if (payeeKind(spec, value.payee) !== "borrower") {
    if (blank(value.payee?.name)) missing.push("Name of who is paid");
    if (blank(value.payee?.channel)) missing.push("How they are paid");
  }
  for (const f of loanFieldsFor(spec, value)) {
    if (f.required && f.field_type !== "checkbox" && blank(value.custom_fields?.[f.key])) missing.push(f.label);
  }
  for (const c of sentItems(spec, value)) {
    const n = value.items.indexOf(c);
    const add = (label) => missing.push(value.items.length > 1 ? `${label} (item ${n + 1})` : label);
    if (n > 0 && types.length && !c.category) add("Item type");
    for (const f of [...spec.collateral.common, ...spec.collateral.fields]) if (f.required && blank(c[f.field])) add(f.label);
    for (const f of itemFields(spec, value, c)) {
      if (f.required && f.field_type !== "checkbox" && blank(c.custom_fields[f.key])) add(f.label);
    }
  }
  return missing;
}

/* What to send with the application. Photos follow once it's saved (sentItems is in the same order). */
export function detailsPayload(spec, value) {
  const out = {};
  if (value.product_category) out.product_category = Number(value.product_category);
  // Only the chosen type's fields go (values typed under another type are left behind).
  const loanKeys = new Set(loanFieldsFor(spec, value).map((f) => f.key));
  const custom = Object.fromEntries(Object.entries(value.custom_fields || {})
    .filter(([k, v]) => v !== "" && v != null && (!spec || loanKeys.has(k))));
  if (Object.keys(custom).length) out.custom_fields = custom;
  const kind = payeeKind(spec, value.payee);
  if (kind !== "borrower") {
    const { name = "", channel = "", account = "", reference = "", bank = "" } = value.payee || {};
    out.payee = { kind, name, channel, account, reference, bank };
  }
  const items = sentItems(spec, value);
  if (items.length) {
    out.collateral = items.map((c) => {
      const keys = new Set(itemFields(spec, value, c).map((f) => f.key));
      const type = itemType(value, c);
      return {
        ...Object.fromEntries(Object.entries(c).filter(([k, v]) => !FORM_ONLY.has(k) && v !== "")),
        type: spec.collateral_type,
        ...(type && { category: Number(type) }),
        custom_fields: Object.fromEntries(Object.entries(c.custom_fields).filter(([k]) => keys.has(k))),
      };
    });
  }
  return out;
}

function TypePills({ types, selected, onSelect }) {
  return (
    <div className="flex flex-wrap gap-2">
      {types.map((t) => (
        <button key={t.id} type="button" onClick={() => onSelect(t.id)}
          className={`rounded-full border px-3 py-1.5 text-sm font-medium transition-colors ${Number(selected) === t.id
            ? "border-brand-primary bg-brand-primary text-white"
            : "border-border hover:border-brand-primary"}`}>
          {t.name}
        </button>
      ))}
    </div>
  );
}

export default function ProductDetailsForm({ productId, amount, value, onChange, onSpec, errors = {} }) {
  const { currencySymbol } = useLocalization();
  const [spec, setSpec] = useState(null);

  useEffect(() => {
    setSpec(null);
    if (!productId) return;
    LoanService.getProductForm(productId)
      .then((s) => { setSpec(s); onSpec?.(s); })
      .catch(() => { setSpec({ loan_fields: [], collateral_type: "" }); onSpec?.(null); });
  }, [productId]); // eslint-disable-line react-hooks/exhaustive-deps

  if (!spec) return null;

  const setCustom = (key, v) => onChange({ ...value, custom_fields: { ...value.custom_fields, [key]: v } });
  const items = value.items;
  const patchItem = (key, patch) => onChange({ ...value, items: items.map((c) => (c.key === key ? { ...c, ...patch } : c)) });
  const addItem = () => onChange({ ...value, items: [...items, newItem()] });
  const removeItem = (key) => {
    const left = items.filter((c) => c.key !== key);
    // The next item becomes the first, so its type becomes the loan's.
    const promoted = items[0].key === key && left[0]?.category;
    onChange({ ...value, items: left, ...(promoted && { product_category: left[0].category }) });
  };
  // The server lists errors in the order the items were sent.
  const sent = sentItems(spec, value);
  const errorsFor = (c) => {
    const e = Array.isArray(errors.collateral) ? errors.collateral[sent.indexOf(c)] : null;
    return e && typeof e === "object" ? e : {};
  };
  const totalValue = items.reduce((sum, c) => sum + Number(c.valuation || 0), 0);
  const payee = value.payee || { kind: "borrower" };
  const kind = payeeKind(spec, payee);
  const kinds = PAYEE_KINDS.filter(([k]) => payeeKinds(spec).includes(k));
  const setPayee = (patch) => onChange({ ...value, payee: { ...payee, kind, ...patch } });
  // School-fees loans: fill a supplier from the school fields already typed in.
  const choosePayee = (next) => {
    const cf = value.custom_fields || {};
    setPayee(next === "supplier" ? {
      kind: next, name: payee.name || cf.school_name || "", reference: payee.reference || cf.school_account_ref || cf.admission_number || "",
    } : { kind: next });
  };

  const types = spec.categories || [];
  const capLimit = Math.round(totalValue * Number(spec.lending_pct ?? 100) / 100);
  const loanFields = loanFieldsFor(spec, value);

  return (
    <div className="space-y-4">
      {types.length > 0 && (
        <Card className="border border-border shadow-sm">
          <CardHeader className="rounded-t-xl bg-brand-primary px-6 py-3 mb-5 [&_*]:text-white">
            <CardTitle className="text-sm font-semibold flex items-center gap-2">
              <Tags className="h-4 w-4 text-brand-primary" /> Item type<span className="text-destructive">*</span>
            </CardTitle>
          </CardHeader>
          <CardContent className="space-y-1">
            <TypePills types={types} selected={value.product_category} onSelect={(id) => onChange({ ...value, product_category: id })} />
            {errors.product_category && <p className="text-[11px] text-destructive">{[].concat(errors.product_category)[0]}</p>}
          </CardContent>
        </Card>
      )}

      {loanFields.length > 0 && (
        <Card className="border border-border shadow-sm">
          <CardHeader className="rounded-t-xl bg-brand-primary px-6 py-3 mb-5 [&_*]:text-white">
            <CardTitle className="text-sm font-semibold flex items-center gap-2"><ClipboardList className="h-4 w-4 text-brand-primary" /> Loan details</CardTitle>
          </CardHeader>
          <CardContent className="grid gap-3 sm:grid-cols-2">
            {loanFields.map((f) => (
              <CustomFieldInput key={f.key} field={f} value={value.custom_fields?.[f.key]} onChange={setCustom}
                error={errors.custom_fields?.[f.key]} />
            ))}
          </CardContent>
        </Card>
      )}

      {spec.collateral_type && items.map((c, n) => {
        const err = errorsFor(c);
        const title = COLLATERAL_TITLES[spec.collateral_type] || spec.collateral?.type_label || "Collateral";
        const ItemIcon = spec.collateral_type === "vehicle" ? Car : Package;
        return (
          <Card key={c.key} className="border border-border shadow-sm">
            <CardHeader className="rounded-t-xl bg-brand-primary px-6 py-3 mb-5 [&_*]:text-white">
              <CardTitle className="text-sm font-semibold flex items-center gap-2">
                <ItemIcon className="h-4 w-4 text-brand-primary" /> {title}{items.length > 1 && ` ${n + 1}`}
                {items.length === 1 && (spec.collateral_required
                  ? <span className="text-[10px] font-bold capitalize text-destructive">required</span>
                  : <span className="text-[10px] font-normal text-muted-foreground">optional</span>)}
                {items.length > 1 && (
                  <button type="button" className="ml-auto opacity-80 hover:opacity-100" title="Remove item"
                    aria-label={`Remove item ${n + 1}`} onClick={() => removeItem(c.key)}>
                    <Trash2 className="h-4 w-4" />
                  </button>
                )}
              </CardTitle>
            </CardHeader>
            <CardContent className="grid gap-3 sm:grid-cols-2">
              {n > 0 && types.length > 0 && (
                <div className="space-y-1 sm:col-span-2">
                  <p className="text-xs font-medium">Item type<span className="text-destructive"> *</span></p>
                  <TypePills types={types} selected={c.category} onSelect={(id) => patchItem(c.key, { category: id })} />
                  {err.category && <p className="text-[11px] text-destructive">{err.category}</p>}
                </div>
              )}
              {[...spec.collateral.common, ...spec.collateral.fields].map((f) => (
                <div key={f.field} className="space-y-1">
                  <label htmlFor={`${c.key}-${f.field}`} className="text-xs font-medium">
                    {f.label}{(f.required && (n > 0 || spec.collateral_required)) && <span className="text-destructive"> *</span>}
                  </label>
                  <Input
                    id={`${c.key}-${f.field}`}
                    type={DATE_FIELDS.has(f.field) ? "date" : NUMBER_FIELDS.has(f.field) ? "number" : "text"}
                    value={c[f.field] ?? ""}
                    onChange={(e) => patchItem(c.key, { [f.field]: e.target.value })}
                    placeholder={f.field === "name" ? NAME_EXAMPLES[spec.collateral_type] || "" : ""}
                    className={err[f.field] ? "border-red-500" : ""}
                  />
                  {err[f.field] && <p className="text-[11px] text-destructive">{err[f.field]}</p>}
                </div>
              ))}
              {itemFields(spec, value, c).map((f) => (
                <CustomFieldInput key={f.key} idPrefix={c.key} field={f} value={c.custom_fields[f.key]}
                  onChange={(k, v) => patchItem(c.key, { custom_fields: { ...c.custom_fields, [k]: v } })}
                  error={err[`custom_fields.${f.key}`]} />
              ))}
              <div className="space-y-1 sm:col-span-2">
                <p className="text-xs font-medium">Photos</p>
                <PhotoPicker files={c.photos} onChange={(photos) => patchItem(c.key, { photos })} />
              </div>
            </CardContent>
          </Card>
        );
      })}
      {spec.collateral_type && (
        <div className="flex flex-wrap items-center justify-between gap-3">
          <Button type="button" variant="outline" size="sm" className="gap-1" onClick={addItem} disabled={items.length >= MAX_ITEMS}>
            <Plus className="h-3.5 w-3.5" /> Add another item
          </Button>
          {items.length > 1 && totalValue > 0 && (
            <p className="text-xs font-semibold">{items.length} items, second-hand value {currencySymbol} {totalValue.toLocaleString()}</p>
          )}
          {spec.collateral_cap && totalValue > 0 && (
            <p className={`w-full text-xs ${Number(amount) > capLimit ? "font-semibold text-destructive" : "text-muted-foreground"}`}>
              This collateral allows a loan of up to {currencySymbol} {capLimit.toLocaleString()}.
              {Number(amount) > capLimit && " The amount asked for is more, so it can't be approved until you add collateral or lower it."}
            </p>
          )}
        </div>
      )}
      {!(kinds.length === 1 && kind === "borrower") && <Card className="border border-border shadow-sm">
        <CardHeader className="rounded-t-xl bg-brand-primary px-6 py-3 mb-5 [&_*]:text-white">
          <CardTitle className="text-sm font-semibold flex items-center gap-2"><Landmark className="h-4 w-4 text-brand-primary" /> Pay the money to</CardTitle>
        </CardHeader>
        <CardContent className="space-y-3">
          <div className="flex flex-wrap gap-4 text-sm">
            {kinds.map(([k, label]) => (
              <label key={k} className="flex items-center gap-2">
                <input type="radio" name="payee-kind" checked={kind === k} onChange={() => choosePayee(k)} className="accent-brand-primary" /> {label}
              </label>
            ))}
          </div>
          {kind === "borrower" && errors.payee && <p className="text-xs text-destructive">{errors.payee}</p>}
          {kind !== "borrower" && (
            <div className="grid gap-3 sm:grid-cols-2">
              <label className="text-xs font-medium">{kind === "supplier" ? "Supplier name" : "Full name"}<span className="text-destructive"> *</span>
                <Input className="mt-1" value={payee.name || ""} onChange={(e) => setPayee({ name: e.target.value })}
                  placeholder={kind === "supplier" ? "e.g. Kampala Motors Ltd" : ""} />
              </label>
              <label className="text-xs font-medium">Payment method<span className="text-destructive"> *</span>
                <select className="mt-1 w-full rounded-md border border-input bg-background px-2 py-2 text-sm" value={payee.channel || ""}
                  onChange={(e) => setPayee({ channel: e.target.value })}>
                  <option value="">Choose…</option>
                  {PAYEE_CHANNELS.map(([k, v]) => <option key={k} value={k}>{v}</option>)}
                </select>
              </label>
              {payee.channel && payee.channel !== "cash" && (
                <label className="text-xs font-medium">
                  {MOBILE.has(payee.channel) ? "Mobile money number" : payee.channel === "bank" ? "Account number" : "Account / number"}
                  {(MOBILE.has(payee.channel) || payee.channel === "bank") && <span className="text-destructive"> *</span>}
                  <Input className="mt-1" value={payee.account || ""} onChange={(e) => setPayee({ account: e.target.value })}
                    placeholder={MOBILE.has(payee.channel) ? "e.g. 0772 123456" : ""} inputMode={MOBILE.has(payee.channel) ? "tel" : undefined} />
                </label>
              )}
              <label className="text-xs font-medium">Account reference
                <Input className="mt-1" value={payee.reference || ""} onChange={(e) => setPayee({ reference: e.target.value })} placeholder="e.g. invoice no." />
              </label>
              {payee.channel === "bank" && (
                <label className="text-xs font-medium sm:col-span-2">Bank and branch
                  <Input className="mt-1" value={payee.bank || ""} onChange={(e) => setPayee({ bank: e.target.value })} />
                </label>
              )}
              {errors.payee && <p className="sm:col-span-2 text-xs text-destructive">{errors.payee}</p>}
              <p className="sm:col-span-2 text-[11px] text-muted-foreground">
                You pay them yourselves (mobile money, bank or cash), then record a manual disbursement with the payment reference.
              </p>
            </div>
          )}
        </CardContent>
      </Card>}
    </div>
  );
}
