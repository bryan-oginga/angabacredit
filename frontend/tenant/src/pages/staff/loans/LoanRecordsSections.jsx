import { useEffect, useRef, useState } from "react";
import LoanService from "@/services/api/LoanService";
import CustomFieldInput, { formatCustomValue } from "@/components/loans/CustomFieldInput";
import useCollateralTypes, { fieldsForType } from "@/hooks/useCollateralTypes";
import { useLocalization } from "@/contexts/localization/LocalizationContext";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { DatePicker } from "@/components/ui/date-picker";
import {
  Dialog, DialogContent, DialogHeader, DialogTitle, DialogDescription, DialogFooter,
} from "@/components/ui/dialog";
import PinPickerDialog from "@/components/location/PinPickerDialog";
import { BuyBackDialog, CollateralActionBar, CollateralOutcome, RepossessDialog, SellDialog } from "./CollateralActions";
import ConfirmDialog from "@/components/common/ConfirmDialog";
import { hasPin, PinPreview } from "@/components/location/pins";
import {
  AlertTriangle, Briefcase, MapPin, CloudUpload, Building2, Car, ClipboardList, DatabaseZap, FileText, Home, Loader2, Mail,
  MessageSquare, MessageSquarePlus, Paperclip, Pencil, Phone, Plus, Send, ShieldCheck, Trash2,
} from "lucide-react";
import { DocumentThumb, isPhoto, PhotoPicker, uploadCollateralPhotos } from "@/components/collateral/CollateralPhotos";
import { AmountInput } from "@/components/ui/amount-input";

/* Collateral, notes and (for migrated loans) where the loan came from — the
   loan-level records a lender moving off Loandisk expects to find. */

function Card({ title, icon: Icon, action, children }) {
  return (
    <div className="rounded-2xl bg-card border border-border overflow-hidden shadow-sm">
      <div className="flex flex-wrap items-center justify-between gap-2 px-4 py-3 border-b border-border bg-muted/70">
        <div className="flex items-center gap-2">
          <Icon className="h-3.5 w-3.5 text-brand-primary/50" />
          <p className="text-[11px] font-bold uppercase tracking-[0.12em] text-muted-foreground">{title}</p>
        </div>
        {action}
      </div>
      {children}
    </div>
  );
}

function Empty({ text }) {
  return <p className="px-4 py-6 text-center text-xs text-muted-foreground">{text}</p>;
}

const CUSTODY = [
  ["held", "Held by us"], ["with_borrower", "With the borrower"],
  ["released", "Released to the borrower"], ["repossessed", "Repossessed (held for sale)"], ["sold", "Sold"],
];
const label = (list, v) => (list.find(([k]) => k === v) || [v, v])[1];

const EMPTY_COLLATERAL = {
  type: "vehicle", category: "", name: "", value_new: "", valuation: "", forced_sale_value: "", custody: "held", custody_since: "", condition: "",
  registration_number: "", logbook_number: "", chassis_number: "", serial_number: "", make_model: "", model_number: "", colour: "",
  year_of_manufacture: "", mileage: "", engine_number: "", location: "", insurance_expiry: "",
  tracker_expiry: "", description: "",
};

// Each type's built-in fields come from Settings → Collateral types (useCollateralTypes).
const FIELD_LABELS = {
  registration_number: "Registration no.", logbook_number: "Logbook no.", chassis_number: "Chassis no.",
  make_model: "Make / model", model_number: "Model no.",
  colour: "Colour", year_of_manufacture: "Year", mileage: "Mileage (km)", engine_number: "Engine no.",
  serial_number: "Serial no. / IMEI / title no.", location: "Location", insurance_expiry: "Insurance expires",
  tracker_expiry: "Tracker expires",
};
const DATE_FIELDS = new Set(["insurance_expiry", "tracker_expiry", "custody_since"]);

function CollateralDialog({ open, onClose, onSave, initial, customFields = [], productSpec, loanCategory }) {
  const [form, setForm] = useState(EMPTY_COLLATERAL);
  const [custom, setCustom] = useState({});
  const [photos, setPhotos] = useState([]);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState(null);
  useEffect(() => {
    if (open) {
      const base = { ...EMPTY_COLLATERAL };
      Object.keys(base).forEach((k) => { if (initial?.[k] != null) base[k] = initial[k]; });
      setPhotos([]); setForm(base); setCustom({ ...(initial?.custom_fields || {}) }); setError(null);
    }
  }, [open, initial]);

  const set = (k) => (e) => setForm((f) => ({ ...f, [k]: e.target.value }));
  const typesData = useCollateralTypes();
  const spec = fieldsForType(typesData.data, form.type);
  // Built-in fields of the type, then serial no. (every type has it; land calls it Title no.).
  const fields = [...spec.builtIn.map((f) => f.field), "serial_number"];
  const fieldLabel = (k) => (k === "serial_number" ? spec.serialLabel : spec.builtIn.find((f) => f.field === k)?.label || FIELD_LABELS[k]);
  const types = typesData.types.filter((t) => t.is_active || t.key === form.type);

  // The product's item types (TV, Laptop…), on its own collateral type; they decide which extra fields show.
  const categories = (form.type === productSpec?.collateral_type && productSpec?.categories) || [];
  const categoryId = Number(form.category || loanCategory);
  const fitsItem = (f) => {
    const limited = (f.categories || []).filter((id) => categories.some((t) => t.id === id));
    return !limited.length || limited.includes(categoryId);
  };

  const save = async () => {
    if (!form.name.trim()) { setError("Give the collateral a name, e.g. Toyota Probox KDA 123T."); return; }
    setSaving(true); setError(null);
    const payload = Object.fromEntries(Object.entries(form).map(([k, v]) => [k, v === "" ? null : v]));
    ["name", "description", "condition", ...Object.keys(FIELD_LABELS).filter((k) => !DATE_FIELDS.has(k)
      && !["year_of_manufacture", "mileage"].includes(k))].forEach((k) => { if (payload[k] == null) payload[k] = ""; });
    if (customFields.length) payload.custom_fields = custom;
    try { await onSave(payload, photos); onClose(); }
    catch (err) {
      const data = err?.response?.data;
      setError(typeof data === "object" ? Object.values(data).flat().join(" ") : "Could not save.");
    } finally { setSaving(false); }
  };

  return (
    <Dialog open={open} onOpenChange={(v) => !v && !saving && onClose()}>
      <DialogContent className="sm:max-w-2xl max-h-[90vh] overflow-y-auto">
        <DialogHeader>
          <DialogTitle>{initial?.id ? "Edit collateral" : "Add collateral"}</DialogTitle>
          <DialogDescription>The asset securing this loan, what it's worth and who holds the documents.</DialogDescription>
        </DialogHeader>
        <div className="grid gap-3 sm:grid-cols-2">
          <label className="text-xs font-medium">Type
            <select className="mt-1 w-full rounded-md border border-input bg-background px-2 py-2 text-sm" value={form.type} onChange={set("type")}>
              {types.length === 0 && <option value={form.type}>{form.type}</option>}
              {types.map((t) => <option key={t.key} value={t.key}>{t.label}</option>)}
            </select>
          </label>
          {categories.length > 0 && (
            <label className="text-xs font-medium">Item type
              <select className="mt-1 w-full rounded-md border border-input bg-background px-2 py-2 text-sm"
                value={form.category || loanCategory || ""} onChange={set("category")}>
                <option value="">Choose…</option>
                {categories.map((t) => <option key={t.id} value={t.id}>{t.name}</option>)}
              </select>
            </label>
          )}
          <label className="text-xs font-medium">Name<Input className="mt-1" value={form.name} onChange={set("name")} placeholder="Toyota Probox 2015" /></label>
          <label className="text-xs font-medium">Value when new<AmountInput className="mt-1" value={form.value_new ?? ""} onChange={set("value_new")} /></label>
          <label className="text-xs font-medium">Second-hand value<AmountInput className="mt-1" value={form.valuation ?? ""} onChange={set("valuation")} /></label>
          <label className="text-xs font-medium">Forced-sale value
            <AmountInput className="mt-1" value={form.forced_sale_value ?? ""} onChange={set("forced_sale_value")} />
            <span className="mt-0.5 block text-[11px] font-normal text-muted-foreground">
              {(() => {
                const t = types.find((x) => x.key === form.type);
                const pct = Number(t?.forced_sale_pct || 0);
                const lend = Number(t?.lending_pct || 0);
                const v = Number(form.valuation) || 0;
                if (!v) return pct ? `Left blank: ${pct}% of the second-hand value` : "Quick-sale value, often ~30%";
                const parts = [pct ? `Left blank: ${pct}% = ${Math.round(v * pct / 100).toLocaleString()}` : `30% is ${Math.round(v * 0.3).toLocaleString()}`];
                if (lend) parts.push(`lending limit ${lend}% = ${Math.round(v * lend / 100).toLocaleString()}`);
                return parts.join(" · ");
              })()}
            </span>
          </label>
          <label className="text-xs font-medium">Condition<Input className="mt-1" value={form.condition} onChange={set("condition")} placeholder="Good" /></label>
          <label className="text-xs font-medium">Documents / asset
            <select className="mt-1 w-full rounded-md border border-input bg-background px-2 py-2 text-sm" value={form.custody} onChange={set("custody")}>
              {CUSTODY.filter(([k]) => k !== "sold" || initial?.custody === "sold").map(([k, v]) => <option key={k} value={k}>{v}</option>)}
            </select>
            {initial?.custody !== "sold" && (
              <span className="mt-0.5 block text-[11px] font-normal text-muted-foreground">
                Sold: use <strong>Record sale</strong> on the item. It records the price and applies the proceeds to the loan.
              </span>
            )}
          </label>
          <label className="text-xs font-medium">Since<Input className="mt-1" type="date" value={form.custody_since ?? ""} onChange={set("custody_since")} /></label>
          {fields.map((k) => (
            <label key={k} className="text-xs font-medium">{fieldLabel(k)}
              <Input className="mt-1" type={DATE_FIELDS.has(k) ? "date" : ["year_of_manufacture", "mileage"].includes(k) ? "number" : "text"}
                value={form[k] ?? ""} onChange={set(k)} />
            </label>
          ))}
          {customFields.filter((f) => (!f.collateral_type || f.collateral_type === form.type) && fitsItem(f)).map((f) => (
            <CustomFieldInput key={f.key} field={f} value={custom[f.key]} onChange={(k, v) => setCustom((c) => ({ ...c, [k]: v }))} />
          ))}
          <label className="text-xs font-medium sm:col-span-2">Description
            <Textarea className="mt-1" rows={2} value={form.description} onChange={set("description")} />
          </label>
          <div className="space-y-1 sm:col-span-2">
            <p className="text-xs font-medium">{initial?.id ? "Add photos" : "Photos"}</p>
            <PhotoPicker files={photos} onChange={setPhotos} />
          </div>
        </div>
        {error && <p className="text-sm text-destructive">{error}</p>}
        <DialogFooter>
          <Button variant="ghost" onClick={onClose} disabled={saving}>Cancel</Button>
          <Button onClick={save} disabled={saving}>{saving && <Loader2 className="mr-1.5 h-4 w-4 animate-spin" />}Save</Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

export function CollateralCard({ loanId, loanCategory, productId, canEdit, fmt, fmtDate, canSell = false, canWriteOff = false, isAdmin = false, onChanged,
  defaultActions = false, productUsesCollateral = false }) {
  const [items, setItems] = useState(null);
  const [customFields, setCustomFields] = useState([]);
  const [productSpec, setProductSpec] = useState(null);
  useEffect(() => {
    if (!productId) return;
    LoanService.listCustomFields({ entity: "collateral", product: productId }).then(setCustomFields).catch(() => {});
    LoanService.getProductForm(productId).then(setProductSpec).catch(() => {});
  }, [productId]);
  const [editing, setEditing] = useState(null); // null | {} | item
  const [pinning, setPinning] = useState(null); // collateral item whose map pin is being set
  const [selling, setSelling] = useState(null);
  const [buying, setBuying] = useState(null);
  const [actionError, setActionError] = useState(null);
  const refresh = () => { load(); onChanged?.(); };
  const [repossessing, setRepossessing] = useState(null);
  const [removing, setRemoving] = useState(null);
  const [removeBusy, setRemoveBusy] = useState(false);
  // The loan's files, grouped under the collateral item each one belongs to.
  const [docs, setDocs] = useState([]);
  const [uploading, setUploading] = useState(null); // collateral id
  const [uploadError, setUploadError] = useState(null);
  const fileRef = useRef(null);
  const target = useRef(null);
  const loadDocs = () => LoanService.listDocuments("loan", loanId).then(setDocs).catch(() => setDocs([]));
  const load = () => LoanService.listLoanCollateral(loanId).then(setItems).catch(() => setItems([]));
  useEffect(() => { load(); loadDocs(); }, [loanId]); // eslint-disable-line react-hooks/exhaustive-deps

  const pickFiles = (item) => { target.current = item; fileRef.current?.click(); };
  const attach = async (files) => {
    const item = target.current;
    if (!item || !files.length) return;
    const category = { vehicle: "logbook", land: "title_deed" }[item.type] || "photo";
    setUploading(item.id); setUploadError(null);
    try {
      for (const f of files) {
        await LoanService.uploadDocument("loan", loanId, f,
          { title: f.name.replace(/\.[^.]+$/, ""), category, collateral: item.id });
      }
    } catch (err) {
      const d = err?.response?.data;
      setUploadError(Array.isArray(d) ? d.join(" ") : d?.detail || "Upload failed.");
    } finally { setUploading(null); loadDocs(); }
  };

  const save = async (data, photos = []) => {
    const item = editing?.id ? await LoanService.updateLoanCollateral(loanId, editing.id, data)
      : await LoanService.addLoanCollateral(loanId, data);
    load();
    if (!photos.length) return;
    // The item is saved: failed photos are reported on the card, so it isn't saved twice.
    const failed = await uploadCollateralPhotos(loanId, item.id, photos);
    setUploadError(failed ? `${data.name || "The item"} was saved, but ${failed} photo${failed > 1 ? "s" : ""} didn't upload.` : null);
    loadDocs();
  };
  const remove = (item) => setRemoving(item);
  const doRemove = async () => {
    setRemoveBusy(true);
    try { await LoanService.deleteLoanCollateral(loanId, removing.id); setRemoving(null); load(); }
    catch (e) { setActionError(e?.response?.data?.detail || "Couldn't remove the item."); setRemoving(null); }
    finally { setRemoveBusy(false); }
  };

  return (
    <Card
      title="Collateral" icon={Car}
      action={canEdit && (
        <Button variant="outline" size="sm" className="h-7 gap-1 text-[11px]" onClick={() => setEditing(productSpec?.collateral_type ? { type: productSpec.collateral_type } : {})}>
          <Plus className="h-3 w-3" /> Add
        </Button>
      )}
    >
      <input ref={fileRef} type="file" multiple className="hidden"
        onChange={(e) => { attach(Array.from(e.target.files || [])); e.target.value = ""; }} />
      {uploadError && <p className="px-4 pt-2 text-xs text-destructive">{uploadError}</p>}
      {actionError && <p className="px-4 pt-2 text-xs text-destructive">{actionError}</p>}
      {items === null ? <Empty text="Loading…" /> : items.length === 0 ? <Empty text="No collateral recorded for this loan." /> : (
        <div className="divide-y divide-border">
          {items.map((c) => {
            // Labelled details, in the order a loan officer checks them; empty ones are left out.
            const specs = [
              ["Value when new", c.value_new != null && fmt(c.value_new)],
              [c.figures?.forced_sale_is_estimate ? `Forced-sale value (${Number(c.figures.forced_sale_pct)}%)` : "Forced-sale value",
                c.figures?.forced_sale_estimate != null && fmt(c.figures.forced_sale_estimate)],
              [`Lending limit (${Number(c.figures?.lending_pct)}%)`, c.figures?.lending_limit != null && fmt(c.figures.lending_limit)],
              ["Registration", c.registration_number],
              ["Logbook no.", c.logbook_number],
              ["Make / model", [c.make_model, c.model_number].filter(Boolean).join(" ")],
              ["Year", c.year_of_manufacture],
              ["Colour", c.colour],
              ["Mileage", c.mileage != null && `${Number(c.mileage).toLocaleString()} km`],
              ["Chassis no.", c.chassis_number],
              ["Engine no.", c.engine_number],
              ["Serial / title no.", c.serial_number],
              ["Location", c.location],
              ["Condition", c.condition],
              ["Insurance to", c.insurance_expiry && fmtDate(c.insurance_expiry)],
              ["Tracker to", c.tracker_expiry && fmtDate(c.tracker_expiry)],
              ...Object.entries(c.custom_fields || {}).map(([k, v]) => {
                const f = customFields.find((x) => x.key === k);
                return [f?.label || k, formatCustomValue(f, v)];
              }),
            ].filter(([, v]) => v);
            const attached = docs.filter((d) => d.collateral === c.id);
            const photos = attached.filter(isPhoto);
            const files = attached.filter((d) => !isPhoto(d));
            return (
              <div key={c.id} className="px-4 py-4 space-y-3">
                {/* name + type, actions on the right */}
                <div className="flex items-start gap-3">
                  <div className="min-w-0 flex-1">
                    <p className="text-sm font-semibold text-foreground truncate">{c.name}</p>
                    <p className="text-[11px] font-medium uppercase tracking-wide text-muted-foreground">{c.type_label || c.type}{c.category_name && ` · ${c.category_name}`}</p>
                  </div>
                  {canEdit && (
                    <div className="flex items-center gap-0.5 shrink-0">
                      <button type="button" className="flex h-7 w-7 items-center justify-center rounded-md text-muted-foreground hover:bg-muted hover:text-brand-primary disabled:opacity-50"
                        title="Attach logbook, title deed or photos" disabled={uploading !== null} onClick={() => pickFiles(c)}>
                        {uploading === c.id ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Paperclip className="h-3.5 w-3.5" />}
                      </button>
                      <button type="button" className="flex h-7 w-7 items-center justify-center rounded-md text-muted-foreground hover:bg-muted hover:text-brand-primary"
                        title="Where it's kept (map pin)" onClick={() => setPinning(c)}><MapPin className="h-3.5 w-3.5" /></button>
                      <button type="button" className="flex h-7 w-7 items-center justify-center rounded-md text-muted-foreground hover:bg-muted hover:text-brand-primary"
                        title="Edit" onClick={() => setEditing(c)}><Pencil className="h-3.5 w-3.5" /></button>
                      <button type="button" className="flex h-7 w-7 items-center justify-center rounded-md text-muted-foreground hover:bg-muted hover:text-destructive"
                        title="Remove" onClick={() => remove(c)}><Trash2 className="h-3.5 w-3.5" /></button>
                    </div>
                  )}
                </div>

                {/* value and custody — the two things that matter most */}
                <div className="flex items-end justify-between gap-3 rounded-lg bg-muted/50 px-3 py-2.5">
                  <div>
                    <p className="text-[10px] font-semibold uppercase tracking-wide text-muted-foreground">Second-hand value</p>
                    <p className="text-base font-bold text-brand-primary tabular-nums">
                      {c.valuation != null ? fmt(c.valuation) : <span className="text-xs font-normal italic text-muted-foreground">Not set</span>}
                    </p>
                  </div>
                  <div className="text-right">
                    <p className="inline-flex items-center gap-1 text-xs font-semibold text-foreground">
                      <ShieldCheck className="h-3.5 w-3.5 text-brand-primary" />{label(CUSTODY, c.custody)}
                    </p>
                    {c.custody_since && <p className="text-[11px] text-muted-foreground">since {fmtDate(c.custody_since)}</p>}
                  </div>
                </div>

                {specs.length > 0 && (
                  <dl className="grid grid-cols-2 gap-x-4 gap-y-2">
                    {specs.map(([k, v]) => (
                      <div key={k} className="min-w-0">
                        <dt className="text-[10px] font-semibold uppercase tracking-wide text-muted-foreground">{k}</dt>
                        <dd className="text-xs font-medium text-foreground truncate" title={String(v)}>{v}</dd>
                      </div>
                    ))}
                  </dl>
                )}

                {c.description && <p className="text-xs leading-relaxed text-muted-foreground">{c.description}</p>}

                {hasPin(c.latitude, c.longitude) && <PinPreview lat={c.latitude} lng={c.longitude} height={140} />}

                <CollateralOutcome item={c} isAdmin={isAdmin} canEdit={canEdit} fmt={fmt} fmtDate={fmtDate} onChanged={refresh} />

                {canEdit && !["sold", "released"].includes(c.custody) && productUsesCollateral
                  && (defaultActions || c.custody === "repossessed") && (
                  <CollateralActionBar item={c} canSell={canSell}
                    onRepossess={() => setRepossessing(c)} onSell={() => setSelling(c)} onBuyBack={() => setBuying(c)} />
                )}

                {photos.length > 0 && (
                  <div className="flex flex-wrap gap-2">
                    {photos.map((d) => <DocumentThumb key={d.id} doc={d} />)}
                  </div>
                )}

                {files.length > 0 && (
                  <div className="flex flex-wrap gap-1.5">
                    {files.map((d) => (
                      <button key={d.id} type="button" onClick={() => LoanService.openDocument(d)}
                        className="inline-flex max-w-[14rem] items-center gap-1 rounded-md border border-border px-2 py-0.5 text-[11px] text-brand-primary hover:underline">
                        <FileText className="h-3 w-3 shrink-0" /><span className="truncate">{d.title || d.original_name}</span>
                      </button>
                    ))}
                  </div>
                )}
              </div>
            );
          })}
        </div>
      )}
      <CollateralDialog open={editing !== null} initial={editing} onClose={() => setEditing(null)} onSave={save}
        customFields={customFields} productSpec={productSpec} loanCategory={loanCategory} />
      {repossessing && <RepossessDialog open loanId={loanId} item={repossessing} fmt={fmt}
        onClose={() => setRepossessing(null)} onDone={refresh} />}
      {selling && <SellDialog open loanId={loanId} item={selling} canWriteOff={canWriteOff} isAdmin={isAdmin} fmt={fmt}
        onClose={() => setSelling(null)} onDone={refresh} />}
      {removing && (
        <ConfirmDialog open onOpenChange={(v) => !v && setRemoving(null)} loading={removeBusy} onConfirm={doRemove}
          tone="danger" confirmLabel="Remove" title={`Remove ${removing.name}?`}
          description="It comes off this loan's collateral list. Its documents stay on the loan." />
      )}
      {buying && <BuyBackDialog open loanId={loanId} item={buying} isAdmin={isAdmin} fmt={fmt}
        onClose={() => setBuying(null)} onDone={refresh} />}
      <PinPickerDialog
        open={pinning !== null} onClose={() => setPinning(null)}
        title={`Where ${pinning?.name || "the item"} is kept`}
        initial={pinning ? { latitude: pinning.latitude, longitude: pinning.longitude } : null}
        onSave={async (lat, lng) => { await LoanService.updateLoanCollateral(loanId, pinning.id, { latitude: lat, longitude: lng }); load(); }}
      />
    </Card>
  );
}

/* Penalties charged on this loan, with a waiver for staff allowed to give one:
   one penalty or all of them, always with a reason (kept in the loan's audit log). */
export function PenaltiesCard({ loanId, canWaive, canCharge, fmt, fmtDate, onChanged }) {
  const [data, setData] = useState(null);
  const [charging, setCharging] = useState(null);   // null | { kind, amount, reason, date }
  const [waiving, setWaiving] = useState(null); // null | { rows: [id] | null, amount }
  const [reason, setReason] = useState("");
  const [stopFuture, setStopFuture] = useState(false);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState(null);
  const load = () => LoanService.getLoanPenalties(loanId).then(setData).catch(() => setData({ rows: [] }));
  useEffect(() => { load(); }, [loanId]); // eslint-disable-line react-hooks/exhaustive-deps

  const open = (rows, amount) => { setWaiving({ rows, amount }); setReason(""); setStopFuture(false); setError(null); };
  const submit = async () => {
    if (!reason.trim()) { setError("Give a reason for the waiver."); return; }
    setSaving(true); setError(null);
    try {
      await LoanService.waivePenalties(loanId, { rows: waiving.rows, reason, stopFuture });
      setWaiving(null); load(); onChanged?.();
    } catch (err) {
      setError(err?.response?.data?.detail || "Could not waive.");
    } finally { setSaving(false); }
  };

  const openCharge = () => {
    setCharging({ kind: "penalty", amount: "", reason: "", date: new Date().toISOString().slice(0, 10) });
    setError(null);
  };
  const submitCharge = async () => {
    if (!Number(charging.amount)) { setError("Enter the amount."); return; }
    if (!charging.reason.trim()) { setError("Give a reason; it is kept in the loan's history."); return; }
    setSaving(true); setError(null);
    try {
      await LoanService.chargeLoan(loanId, charging);
      setCharging(null); load(); onChanged?.();
    } catch (err) {
      setError(err?.response?.data?.detail || "Could not add the charge.");
    } finally { setSaving(false); }
  };

  const rows = data?.rows || [];
  const totalUnpaid = Number(data?.total_unpaid || 0);
  if (data && rows.length === 0 && !data.penalties_stopped && !canCharge) return null;

  return (
    <Card title="Penalties" icon={AlertTriangle}
      action={(
        <div className="flex gap-2">
          {canCharge && (
            <Button variant="outline" size="sm" className="h-7 text-[11px]" onClick={openCharge}>
              Add penalty / fee
            </Button>
          )}
          {canWaive && totalUnpaid > 0 && (
            <Button variant="outline" size="sm" className="h-7 text-[11px]" onClick={() => open(null, totalUnpaid)}>
              Waive all ({fmt(totalUnpaid)})
            </Button>
          )}
        </div>
      )}>
      {data === null ? <Empty text="Loading…" /> : (
        <div>
          {data.penalties_stopped && (
            <p className="px-4 py-2 text-xs text-muted-foreground border-b border-border">Daily late-payment penalties are off for this loan.</p>
          )}
          {rows.length === 0 ? (
            !data.penalties_stopped && <p className="px-4 py-3 text-xs text-muted-foreground">No penalties on this loan.</p>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-sm">
                <thead>
                  <tr className="bg-brand-primary text-white">
                    {["Date", "Penalty", "Charged", "Paid", "Owing", ""].map((h, i) => (
                      <th key={i} className={`px-4 py-2 text-[10px] font-bold uppercase tracking-wide whitespace-nowrap ${i >= 2 ? "text-right" : "text-left"}`}>{h}</th>
                    ))}
                  </tr>
                </thead>
                <tbody className="divide-y divide-border">
                  {rows.map((r) => (
                    <tr key={r.id} className="hover:bg-muted/40">
                      <td className="px-4 py-2.5 text-xs text-muted-foreground whitespace-nowrap">{fmtDate(r.due_date)}</td>
                      <td className="px-4 py-2.5 font-medium max-w-[20rem] truncate" title={r.description}>{r.description}</td>
                      <td className="px-4 py-2.5 text-right tabular-nums whitespace-nowrap">{fmt(r.penalty)}</td>
                      <td className="px-4 py-2.5 text-right tabular-nums whitespace-nowrap text-muted-foreground">{Number(r.paid) > 0 ? fmt(r.paid) : "—"}</td>
                      <td className="px-4 py-2.5 text-right tabular-nums whitespace-nowrap font-semibold">
                        {Number(r.unpaid) > 0 ? fmt(r.unpaid) : <span className="text-[11px] font-semibold text-muted-foreground">Settled</span>}
                      </td>
                      <td className="px-2 py-2.5 text-right">
                        {canWaive && Number(r.unpaid) > 0 && (
                          <Button variant="ghost" size="sm" className="h-7 px-2 text-[11px] text-brand-primary" onClick={() => open([r.id], Number(r.unpaid))}>Waive</Button>
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      )}

      <Dialog open={waiving !== null} onOpenChange={(v) => !v && !saving && setWaiving(null)}>
        <DialogContent className="sm:max-w-md">
          <DialogHeader>
            <DialogTitle>Waive {waiving?.rows ? "penalty" : "all penalties"}</DialogTitle>
            <DialogDescription>
              {fmt(waiving?.amount || 0)} comes off what the client owes. Any part already paid stays paid.
            </DialogDescription>
          </DialogHeader>
          <label className="text-xs font-medium">Reason
            <Textarea className="mt-1" rows={3} value={reason} onChange={(e) => setReason(e.target.value)}
              placeholder="e.g. Client paid in full after agreeing on a call" />
          </label>
          <label className="flex items-start gap-2 text-sm">
            <input type="checkbox" className="mt-0.5 h-4 w-4 accent-brand-primary" checked={stopFuture}
              onChange={(e) => setStopFuture(e.target.checked)} />
            <span>Stop charging penalties on this loan from now on</span>
          </label>
          {error && <p className="text-sm text-destructive">{error}</p>}
          <DialogFooter>
            <Button variant="ghost" onClick={() => setWaiving(null)} disabled={saving}>Cancel</Button>
            <Button onClick={submit} disabled={saving}>{saving && <Loader2 className="mr-1.5 h-4 w-4 animate-spin" />}Waive</Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>

      <Dialog open={charging !== null} onOpenChange={(v) => !v && !saving && setCharging(null)}>
        <DialogContent className="sm:max-w-md">
          <DialogHeader>
            <DialogTitle>Add a penalty or fee</DialogTitle>
            <DialogDescription>
              Added to what the client owes. When it is paid it shows as Penalty Income or Fee Income.
            </DialogDescription>
          </DialogHeader>
          {charging && (
            <div className="space-y-3">
              <div className="grid grid-cols-2 gap-2">
                {[["penalty", "Penalty"], ["fee", "Fee"]].map(([k, l]) => (
                  <button key={k} type="button" onClick={() => setCharging({ ...charging, kind: k })}
                    className={`rounded-lg border px-3 py-2 text-sm font-medium ${charging.kind === k
                      ? "border-brand-primary bg-brand-primary text-white" : "border-border text-foreground hover:border-brand-primary/50"}`}>
                    {l}
                  </button>
                ))}
              </div>
              <div className="grid grid-cols-2 gap-3">
                <label className="text-xs font-medium">Amount
                  <AmountInput className="mt-1" min="1" value={charging.amount}
                    onChange={(e) => setCharging({ ...charging, amount: e.target.value })} />
                </label>
                <label className="text-xs font-medium">Date
                  <Input className="mt-1" type="date" value={charging.date}
                    onChange={(e) => setCharging({ ...charging, date: e.target.value })} />
                </label>
              </div>
              <label className="block text-xs font-medium">Reason
                <Textarea className="mt-1" rows={2} value={charging.reason}
                  onChange={(e) => setCharging({ ...charging, reason: e.target.value })}
                  placeholder={charging.kind === "penalty" ? "e.g. Installment paid 10 days late" : "e.g. Logbook search fee"} />
              </label>
              {error && <p className="text-sm text-destructive">{error}</p>}
            </div>
          )}
          <DialogFooter>
            <Button variant="ghost" onClick={() => setCharging(null)} disabled={saving}>Cancel</Button>
            <Button onClick={submitCharge} disabled={saving}>{saving && <Loader2 className="mr-1.5 h-4 w-4 animate-spin" />}Add</Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </Card>
  );
}

/* The product's own fields on this loan (school, employer, …) — view and edit. */
export function LoanDetailsCard({ loan, canEdit, onSaved }) {
  const defs = loan?.custom_field_definitions || [];
  const [editing, setEditing] = useState(false);
  const [values, setValues] = useState({});
  const [errors, setErrors] = useState({});
  const [saving, setSaving] = useState(false);
  if (!defs.length && !loan?.product_category) return null;

  const start =() => { setValues({ ...(loan.custom_fields || {}) }); setErrors({}); setEditing(true); };
  const save = async () => {
    setSaving(true); setErrors({});
    try {
      const changed = Object.fromEntries(defs.map((f) => [f.key, values[f.key] ?? ""]));
      await LoanService.updateLoanCustomFields(loan.id, changed);
      setEditing(false); onSaved?.();
    } catch (err) {
      setErrors(err?.response?.data?.custom_fields || { _: "Could not save." });
    } finally { setSaving(false); }
  };

  return (
    <Card title={loan.loan_product?.name ? `${loan.loan_product.name} details` : "Product details"} icon={ClipboardList}
      action={canEdit && !editing && <Button variant="outline" size="sm" className="h-7 text-[11px]" onClick={start}>Edit</Button>}>
      {editing ? (
        <div className="p-4 space-y-3">
          <div className="grid gap-3 sm:grid-cols-2">
            {defs.map((f) => (
              <CustomFieldInput key={f.key} field={f} value={values[f.key]} error={errors[f.key]}
                onChange={(k, v) => setValues((x) => ({ ...x, [k]: v }))} />
            ))}
          </div>
          {errors._ && <p className="text-xs text-destructive">{errors._}</p>}
          <div className="flex justify-end gap-2">
            <Button variant="ghost" size="sm" onClick={() => setEditing(false)} disabled={saving}>Cancel</Button>
            <Button size="sm" onClick={save} disabled={saving}>{saving && <Loader2 className="mr-1 h-3.5 w-3.5 animate-spin" />}Save</Button>
          </div>
        </div>
      ) : (
        <div className="grid sm:grid-cols-2">
          {loan.product_category && (
            <div className="px-4 py-2.5 border-b border-border">
              <p className="text-[10px] font-bold uppercase tracking-widest text-muted-foreground">Item type</p>
              <p className="text-sm font-semibold mt-0.5">{loan.product_category.name}</p>
            </div>
          )}
          {defs.map((f) => (
            <div key={f.key} className="px-4 py-2.5 border-b border-border">
              <p className="text-[10px] font-bold uppercase tracking-widest text-muted-foreground">{f.label}</p>
              <p className="text-sm font-semibold mt-0.5">
                {formatCustomValue(f, loan.custom_fields?.[f.key]) || <span className="text-muted-foreground/50 font-normal italic text-xs">—</span>}
              </p>
            </div>
          ))}
        </div>
      )}
    </Card>
  );
}

const CONTACT = [
  ["", "—"], ["call", "Phone call"], ["sms", "SMS"], ["email", "Email"], ["home_visit", "Home visit"],
  ["work_visit", "Work visit"], ["office", "At the office"], ["other", "Other"],
];

const CONTACT_ICONS = {
  call: Phone, sms: MessageSquare, email: Mail, home_visit: Home, work_visit: Briefcase, office: Building2,
};

function Field({ label, children }) {
  return (
    <div className="space-y-1">
      <p className="text-[11px] font-medium text-muted-foreground">{label}</p>
      {children}
    </div>
  );
}

/* A loan's notes (loanId) or all of a client's notes (memberId). */
export function NotesCard({ loanId, memberId, canEdit, fmt, fmtDate, split = false }) {
  const [notes, setNotes] = useState(null);
  const [form, setForm] = useState({ text: "", contact_method: "", promise_date: "", promise_amount: "" });
  const { currencySymbol: currency = "KSh" } = useLocalization();
  const [saving, setSaving] = useState(false);
  const load = () => (memberId ? LoanService.listMemberNotes(memberId) : LoanService.listLoanNotes(loanId))
    .then(setNotes).catch(() => setNotes([]));
  useEffect(() => { load(); }, [loanId, memberId]); // eslint-disable-line react-hooks/exhaustive-deps

  const add = async () => {
    if (!form.text.trim()) return;
    setSaving(true);
    try {
      const data = {
        text: form.text.trim(), contact_method: form.contact_method,
        promise_date: form.promise_date || null, promise_amount: form.promise_amount || null,
      };
      await (memberId ? LoanService.addMemberNote(memberId, data) : LoanService.addLoanNote(loanId, data));
      setForm({ text: "", contact_method: "", promise_date: "", promise_amount: "" });
      load();
    } finally { setSaving(false); }
  };

  const formBody = (
    <div className="px-4 py-3 space-y-3">
      <Textarea rows={split ? 3 : 2} className="resize-none text-sm" placeholder="Called the client, visited, promise to pay…" value={form.text}
        onChange={(e) => setForm((f) => ({ ...f, text: e.target.value }))} />
      <div className="grid grid-cols-2 gap-x-3 gap-y-2.5">
        <Field label="Contact">
          <Select value={form.contact_method || "none"}
            onValueChange={(v) => setForm((f) => ({ ...f, contact_method: v === "none" ? "" : v }))}>
            <SelectTrigger className="h-9 text-sm"><SelectValue /></SelectTrigger>
            <SelectContent>
              {CONTACT.map(([k, v]) => {
                const Icon = CONTACT_ICONS[k] || MessageSquare;
                return (
                  <SelectItem key={k || "none"} value={k || "none"}>
                    <span className="flex items-center gap-2">
                      {k && <Icon className="h-3.5 w-3.5 text-brand-primary" />}{k ? v : "Not recorded"}
                    </span>
                  </SelectItem>
                );
              })}
            </SelectContent>
          </Select>
        </Field>
        <Field label="Promised by">
          <DatePicker value={form.promise_date} placeholder="No promise"
            onChange={(v) => setForm((f) => ({ ...f, promise_date: v }))} />
        </Field>
        <Field label="Promised amount">
          <div className="relative">
            <span className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-xs font-semibold text-muted-foreground">{currency}</span>
            <AmountInput min="0" placeholder="0.00" className="h-9 pl-11 text-sm" value={form.promise_amount}
              onChange={(e) => setForm((f) => ({ ...f, promise_amount: e.target.value }))} />
          </div>
        </Field>
        <div className="flex items-end">
          <Button className="h-9 w-full gap-1.5" onClick={add} disabled={saving || !form.text.trim()}>
            {saving ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Send className="h-3.5 w-3.5" />}Add note
          </Button>
        </div>
      </div>
    </div>
  );

  const listBody = notes === null ? <Empty text="Loading…" /> : notes.length === 0 ? (
    <div className="flex flex-col items-center gap-2 px-4 py-8 text-center">
      <MessageSquare className="h-4 w-4 text-muted-foreground" />
      <p className="text-xs text-muted-foreground">No notes yet.</p>
    </div>
  ) : (
    <div className="divide-y divide-border max-h-96 overflow-y-auto">
      {notes.map((n) => (
        <div key={n.id} className="px-4 py-3 space-y-1">
          <p className="text-[11px] text-muted-foreground">
            {fmtDate(n.created_at)} · {n.author || "—"}
            {n.contact_method && <> · {label(CONTACT, n.contact_method)}</>}
            {memberId && n.loan_ref && <> · Loan {n.loan_ref}</>}
            {n.imported_from && <span className="ml-1.5 rounded bg-muted px-1 py-0.5 text-[9px] font-bold uppercase">{n.imported_from}</span>}
          </p>
          <p className="text-sm whitespace-pre-line">{n.text}</p>
          {(n.promise_date || n.promise_amount) && (
            <p className="text-xs text-amber-700">
              Promise to pay {n.promise_amount ? fmt(n.promise_amount) : ""} {n.promise_date && <>by {fmtDate(n.promise_date)}</>}
            </p>
          )}
        </div>
      ))}
    </div>
  );

  // split: the add-note form and the notes list as two separate cards (member page grid).
  if (split) {
    return (
      <>
        {canEdit && <Card title="Add note" icon={MessageSquarePlus}>{formBody}</Card>}
        <Card title="Notes" icon={MessageSquare}
          action={notes?.length > 0 && <span className="text-[11px] font-semibold text-muted-foreground">{notes.length}</span>}>
          {listBody}
        </Card>
      </>
    );
  }

  return (
    <Card title="Notes" icon={MessageSquare}>
      {canEdit && <div className="border-b border-border">{formBody}</div>}
      {listBody}
    </Card>
  );
}

const DOC_CATEGORIES = [
  ["other", "Other"], ["id", "ID / passport"], ["agreement", "Loan agreement"], ["logbook", "Logbook"],
  ["title_deed", "Title deed"], ["payslip", "Payslip"], ["statement", "Bank / mobile money statement"], ["photo", "Photo"],
];

/* Files on a loan (loanId) or on a client — all their loans' files too (memberId). */
export function DocumentsCard({ loanId, memberId, canEdit, fmtDate }) {
  const kind = memberId ? "member" : "loan";
  const id = memberId || loanId;
  const [docs, setDocs] = useState(null);
  const [category, setCategory] = useState("other");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const inputRef = useRef(null);
  const load = () => LoanService.listDocuments(kind, id).then(setDocs).catch(() => setDocs([]));
  useEffect(() => { load(); }, [kind, id]); // eslint-disable-line react-hooks/exhaustive-deps

  const upload = async (files) => {
    setBusy(true); setError(null);
    try {
      for (const f of files) await LoanService.uploadDocument(kind, id, f, { title: f.name.replace(/\.[^.]+$/, ""), category });
    } catch (err) {
      const d = err?.response?.data;
      setError(Array.isArray(d) ? d.join(" ") : d?.detail || "Upload failed.");
    } finally { setBusy(false); load(); }
  };
  const [deleting, setDeleting] = useState(null);
  const [deleteBusy, setDeleteBusy] = useState(false);
  const remove = (doc) => setDeleting(doc);
  const doDelete = async () => {
    setDeleteBusy(true);
    try { await LoanService.deleteDocument(deleting); setDeleting(null); load(); }
    catch { setError("Couldn't delete the document."); setDeleting(null); }
    finally { setDeleteBusy(false); }
  };

  return (
    <Card title="Documents" icon={FileText}
      action={docs?.length > 0 && <span className="text-[11px] font-semibold text-muted-foreground">{docs.length}</span>}>
      {canEdit && (
        <div className="flex items-center gap-2 px-4 py-3 border-b border-border">
          <Select value={category} onValueChange={setCategory}>
            <SelectTrigger className="h-9 flex-1 text-sm"><SelectValue /></SelectTrigger>
            <SelectContent>
              {DOC_CATEGORIES.map(([k, v]) => <SelectItem key={k} value={k}>{v}</SelectItem>)}
            </SelectContent>
          </Select>
          <input ref={inputRef} type="file" multiple className="hidden"
            onChange={(e) => { upload(Array.from(e.target.files || [])); e.target.value = ""; }} />
          <Button className="h-9 shrink-0 gap-1.5" disabled={busy} onClick={() => inputRef.current?.click()}>
            {busy ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <CloudUpload className="h-3.5 w-3.5" />}
            {busy ? "Uploading…" : "Upload"}
          </Button>
        </div>
      )}
      {error && <p className="px-4 pt-2 text-xs text-destructive">{error}</p>}
      {docs === null ? <Empty text="Loading…" /> : docs.length === 0 ? <Empty text="No documents yet." /> : (
        <div className="divide-y divide-border">
          {docs.map((d) => (
            <div key={d.id} className="px-4 py-2.5 flex items-center gap-3">
              <FileText className="h-4 w-4 text-muted-foreground shrink-0" />
              <button type="button" className="flex-1 min-w-0 text-left" onClick={() => LoanService.openDocument(d)}>
                <p className="text-sm font-medium truncate text-brand-primary hover:underline">{d.title || d.original_name}</p>
                <p className="text-[11px] text-muted-foreground truncate">
                  {label(DOC_CATEGORIES, d.category)}
                  {memberId && d.loan_ref && <> · Loan {d.loan_ref}</>}
                  {d.collateral_name && <> · {d.collateral_name}</>}
                  {" · "}{fmtDate(d.uploaded_at)}{d.uploaded_by && <> · {d.uploaded_by}</>}
                </p>
              </button>
              {canEdit && (
                <button type="button" className="text-muted-foreground hover:text-destructive" title="Delete" onClick={() => remove(d)}>
                  <Trash2 className="h-3.5 w-3.5" />
                </button>
              )}
            </div>
          ))}
        </div>
      )}
      {deleting && (
        <ConfirmDialog open onOpenChange={(v) => !v && setDeleting(null)} loading={deleteBusy} onConfirm={doDelete}
          tone="danger" confirmLabel="Delete" title={`Delete ${deleting.title || deleting.original_name}?`}
          description="The file is removed from this record for good." />
      )}
    </Card>
  );
}

const DISCREPANCY_LABELS = {
  fees: "Fees", interest: "Interest", penalty: "Penalty", total_due: "Total due", principal: "Principal",
  loans_list_total_due: "Total due on the loans list",
};

/* Notes the import kept on the loan, in plain words. Header-vs-schedule differences are grouped below. */
const importNote = (k, v, fmt) => {
  if (k === "agreed_balance") {
    return `Opening balance ${fmt(v.agreed)} as signed off${v.signed_off_by ? ` by ${v.signed_off_by}` : ""} (Loandisk showed ${fmt(v.loandisk)}).`;
  }
  if (k === "maturity_corrected") return `Maturity corrected to ${v.agreed} (Loandisk: ${v.loandisk || "—"}).`;
  if (k === "restructured_balance_carried") return `Restructured in Loandisk: ${fmt(v)} rolled into a new loan.`;
  if (k === "overpaid") return `Paid ${fmt(v)} more than the loan in Loandisk.`;
  return null;
};

export function SourceRecordDialog({ open, onClose, kind, id, title }) {
  const [data, setData] = useState(null);
  useEffect(() => {
    if (!open) return;
    setData(null);
    LoanService.getSourceRecords(kind, id).then(setData).catch(() => setData({ records: [], activity: [] }));
  }, [open, kind, id]);

  const tables = (r) => {
    const d = r.data || {};
    const nested = Object.values(d).some((v) => v && typeof v === "object");
    return nested ? Object.entries(d).filter(([, v]) => v && typeof v === "object" && Object.keys(v).length)
      : [[r.source_file || r.entity, d]];
  };

  return (
    <Dialog open={open} onOpenChange={(v) => !v && onClose()}>
      <DialogContent className="sm:max-w-4xl max-h-[90vh] overflow-y-auto">
        <DialogHeader>
          <DialogTitle>{title}</DialogTitle>
          <DialogDescription>Exactly as exported from the old system — every column, unchanged.</DialogDescription>
        </DialogHeader>
        {data === null ? <p className="text-sm text-muted-foreground">Loading…</p> : (
          <div className="space-y-4">
            {data.records.length === 0 && <p className="text-sm text-muted-foreground">No original record — this wasn't imported.</p>}
            {data.records.filter((r) => ["loan", "borrower"].includes(r.entity)).map((r) => (
              <div key={r.external_ref} className="space-y-3">
                {tables(r).map(([name, values]) => (
                  <div key={name} className="rounded-lg border">
                    <p className="px-3 py-1.5 text-[11px] font-bold uppercase tracking-wide text-muted-foreground bg-muted/60">{name.replace(/_/g, " ")}</p>
                    <div className="grid sm:grid-cols-2 text-xs">
                      {Object.entries(values).filter(([, v]) => v !== "" && v != null).map(([k, v]) => (
                        <div key={k} className="flex gap-2 border-t px-3 py-1.5">
                          <span className="w-44 shrink-0 text-muted-foreground">{k}</span>
                          <span className="font-medium break-all">{String(v)}</span>
                        </div>
                      ))}
                    </div>
                  </div>
                ))}
              </div>
            ))}
            {data.records.some((r) => r.entity === "repayment") && (
              <div className="rounded-lg border overflow-x-auto">
                <p className="px-3 py-1.5 text-[11px] font-bold uppercase tracking-wide text-muted-foreground bg-muted/60">Repayments with their split</p>
                <table className="w-full text-xs">
                  <thead><tr className="text-muted-foreground">{["Date", "Paid", "Principal", "Interest", "Fees", "Penalty", "Description"].map((h) => <th key={h} className="px-3 py-1.5 text-left">{h}</th>)}</tr></thead>
                  <tbody>
                    {data.records.filter((r) => r.entity === "repayment").map((r) => {
                      const s = r.data.schedule || {};
                      return (
                        <tr key={r.external_ref} className="border-t">
                          {[s.Date, s.Paid, s.Principal, s.Interest, s.Fees, s.Penalty, s.Description].map((v, i) => <td key={i} className="px-3 py-1.5">{v}</td>)}
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            )}
            {data.activity.length > 0 && (
              <div className="rounded-lg border">
                <p className="px-3 py-1.5 text-[11px] font-bold uppercase tracking-wide text-muted-foreground bg-muted/60">Activity log in the old system</p>
                <div className="divide-y text-xs max-h-64 overflow-y-auto">
                  {data.activity.map((a, i) => (
                    <div key={i} className="px-3 py-1.5 flex gap-3">
                      <span className="w-36 shrink-0 text-muted-foreground">{new Date(a.occurred_at).toLocaleString()}</span>
                      <span className="w-28 shrink-0">{a.staff}</span>
                      <span>{a.message}</span>
                    </div>
                  ))}
                </div>
              </div>
            )}
          </div>
        )}
        <DialogFooter><Button variant="ghost" onClick={onClose}>Close</Button></DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

export function ImportedFromCard({ loan, fmt, fmtDate, canChangeProduct = false, onChanged }) {
  const [open, setOpen] = useState(false);
  const [productOpen, setProductOpen] = useState(false);
  if (!loan?.imported_from) return null;
  const source = loan.imported_from === "loandisk" ? "Loandisk" : loan.imported_from;
  const all = Object.entries(loan.import_discrepancies || {});
  const notes = all.map(([k, v]) => importNote(k, v, fmt)).filter(Boolean);
  const diffs = all.filter(([k, v]) => !importNote(k, v, fmt) && v && typeof v === "object" && !Array.isArray(v)
    && ("header" in v || "loan" in v || "list" in v));
  return (
    <Card title={`Imported from ${source}`} icon={DatabaseZap}
      action={
        <div className="flex gap-1.5">
          {canChangeProduct && loan.product_changeable && (
            <Button variant="outline" size="sm" className="h-7 text-[11px]" onClick={() => setProductOpen(true)}>Change product</Button>
          )}
          <Button variant="outline" size="sm" className="h-7 text-[11px]" onClick={() => setOpen(true)}>Original record</Button>
        </div>
      }>
      <div className="px-4 py-3 space-y-1.5 text-xs">
        <p><span className="text-muted-foreground">Status in {source}:</span> <b>{loan.source_status || "—"}</b></p>
        <p><span className="text-muted-foreground">Imported on:</span> {fmtDate(loan.imported_on)}</p>
        {loan.external_ref && <p><span className="text-muted-foreground">{source} id:</span> {loan.external_ref}</p>}
        {loan.written_off_on && (
          <p><span className="text-muted-foreground">Written off:</span> {fmt(loan.written_off_amount)} on {fmtDate(loan.written_off_on)}</p>
        )}
        {notes.map((n) => <p key={n} className="text-foreground">{n}</p>)}
        {diffs.length > 0 && (
          <div className="mt-2 rounded-md border border-amber-300/60 bg-amber-50 px-3 py-2 text-amber-800 dark:bg-amber-500/10 dark:text-amber-300">
            <p className="flex items-center gap-1.5 font-semibold"><AlertTriangle className="h-3.5 w-3.5" /> {source}'s loan summary disagreed with its own schedule</p>
            <ul className="mt-1 space-y-0.5">
              {diffs.map(([k, v]) => (
                <li key={k}>{DISCREPANCY_LABELS[k] || k}: summary {fmt(v.header ?? v.loan ?? v.list)}, schedule {fmt(v.schedule ?? v.header)} — the schedule was used.</li>
              ))}
            </ul>
          </div>
        )}
      </div>
      <SourceRecordDialog open={open} onClose={() => setOpen(false)} kind="loan" id={loan.id}
        title={`Original ${source} record — ${loan.application_ref}`} />
      {productOpen && (
        <ChangeProductDialog loan={loan} fmt={fmt} onClose={() => setProductOpen(false)}
          onDone={() => { setProductOpen(false); onChanged?.(); }} />
      )}
    </Card>
  );
}

/* Migrated opening-balance loans only: the product is a label on these (the balance is frozen). */
function ChangeProductDialog({ loan, fmt, onClose, onDone }) {
  const [products, setProducts] = useState(null);
  const [choice, setChoice] = useState(String(loan.loan_product?.id ?? ""));
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  useEffect(() => {
    LoanService.listLoanProducts().then((p) => setProducts(Array.isArray(p) ? p : [])).catch(() => setProducts([]));
  }, []);
  const save = async () => {
    setBusy(true); setError("");
    try {
      await LoanService.changeLoanProduct(loan.id, Number(choice), note);
      onDone();
    } catch (e) {
      setError(e?.response?.data?.detail || "Couldn't change the product.");
    } finally { setBusy(false); }
  };
  return (
    <Dialog open onOpenChange={(o) => { if (!o && !busy) onClose(); }}>
      <DialogContent className="max-w-md">
        <DialogHeader>
          <DialogTitle>Change product</DialogTitle>
          <DialogDescription>
            For migrated loans only. The balance stays {fmt(loan.outstanding_balance)}; nothing is recalculated.
          </DialogDescription>
        </DialogHeader>
        <div className="space-y-3">
          {products === null ? (
            <p className="flex items-center gap-2 text-xs text-muted-foreground"><Loader2 className="h-3 w-3 animate-spin" /> Loading products…</p>
          ) : (
            <Select value={choice} onValueChange={setChoice}>
              <SelectTrigger className="h-9"><SelectValue placeholder="Choose a product" /></SelectTrigger>
              <SelectContent>
                {products.map((p) => <SelectItem key={p.id} value={String(p.id)}>{p.name}</SelectItem>)}
              </SelectContent>
            </Select>
          )}
          <Textarea value={note} onChange={(e) => setNote(e.target.value)} rows={2}
            placeholder="Why (optional), e.g. laptop pledged" />
          {error && <p className="text-xs text-red-600">{error}</p>}
        </div>
        <DialogFooter>
          <Button variant="outline" onClick={onClose} disabled={busy}>Cancel</Button>
          <Button onClick={save} disabled={busy || !choice || choice === String(loan.loan_product?.id)}
            className="bg-brand-primary text-white hover:bg-brand-primary/90">
            {busy ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : "Save"}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
