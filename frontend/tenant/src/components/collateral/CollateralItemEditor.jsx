import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import CustomFieldInput from "@/components/loans/CustomFieldInput";
import MemberService from "@/services/api/MemberService";
import { fieldsForType } from "@/hooks/useCollateralTypes";
import { useCurrency } from "@/hooks/useCurrency";
import { useState } from "react";
import { AlertCircle, Camera, ImageIcon, ImagePlus, Loader2, Printer, X } from "lucide-react";
import { AmountInput } from "@/components/ui/amount-input";

/* One collateral item on a client (members.MemberCollateral): type, the standard
   fields every type has (serial no., values, status), the type's built-in fields
   (vehicle: registration, logbook, chassis…) and the lender's own fields for
   that type, plus photos. Used by Register Client and the client profile. */

export const MAX_PHOTOS = 10;

export const emptyCollateralItem = (type = "other") => ({
  type, name: "", serial_number: "", value_new: "", value_second_hand: "", forced_sale_value: "",
  status: "with_borrower", condition: "", description: "", details: {}, custom_fields: {},
  photos: [], previews: [], existingPhotos: [],
});

/* A saved item (API shape) → editor state. */
export const itemFromApi = (item) => ({
  ...emptyCollateralItem(item.type),
  ...Object.fromEntries(Object.entries(item).map(([k, v]) => [k, v ?? ""])),
  details: item.details || {}, custom_fields: item.custom_fields || {},
  photos: [], previews: [], existingPhotos: item.photos || [],
});

const MONEY = ["value_new", "value_second_hand", "forced_sale_value"];

export function collateralPayload(item) {
  const out = {
    type: item.type, name: (item.name || "").trim(), serial_number: (item.serial_number || "").trim(),
    status: item.status || "with_borrower", condition: item.condition || "", description: item.description || "",
    details: item.details || {}, custom_fields: item.custom_fields || {},
  };
  MONEY.forEach((k) => { out[k] = item[k] === "" || item[k] == null ? null : item[k]; });
  return out;
}

/* Create or update the item, then upload its new photos. Returns the saved item.
   onSaved(saved) runs before the upload, so a caller can keep the new id if the upload fails. */
export async function saveCollateralItem(memberId, item, onSaved) {
  const saved = item.id
    ? await MemberService.updateCollateralItem(item.id, collateralPayload(item))
    : await MemberService.addCollateralItem(memberId, collateralPayload(item));
  onSaved?.(saved);
  if (item.photos?.length) {
    const fd = new FormData();
    fd.append("item", saved.id);
    item.photos.forEach((p) => fd.append("photos", p));
    await MemberService.uploadCollateralPhotos(memberId, fd);
  }
  return saved;
}

/* Has the officer entered anything worth saving? */
export const itemHasContent = (item) =>
  !!(item.name?.trim() || item.photos?.length || item.serial_number?.trim()
     || MONEY.some((k) => item[k] !== "" && item[k] != null)
     || Object.values(item.details || {}).some((v) => v !== "" && v != null)
     || Object.values(item.custom_fields || {}).some((v) => v !== "" && v != null));

export function apiErrorText(err) {
  const d = err?.response?.data;
  if (!d) return "Could not save the collateral.";
  if (typeof d === "string") return d;
  return Object.values(d).flat().map((v) => (typeof v === "object" ? Object.values(v).join(" ") : v)).join(" ");
}

const selectCls = "h-9 w-full rounded-md border border-input bg-background px-3 text-sm focus:outline-none focus:ring-2 focus:ring-brand-primary/30";

function Field({ label, hint, required, children, className = "" }) {
  return (
    <div className={`space-y-1.5 ${className}`}>
      <Label className="text-sm font-medium text-muted-foreground">
        {label} {required && <span className="text-red-500">*</span>}
      </Label>
      {children}
      {hint && <p className="text-xs text-muted-foreground">{hint}</p>}
    </div>
  );
}

function readPreviews(files, done) {
  Promise.all(files.map((f) => new Promise((res) => {
    const r = new FileReader();
    r.onloadend = () => res(r.result);
    r.readAsDataURL(f);
  }))).then(done);
}

export default function CollateralItemEditor({ value, onChange, typesData, onRemove, title, onDeleteExistingPhoto,
  deletingPhotoId, onPrintPhoto, error }) {
  const [broken, setBroken] = useState(() => new Set());
  const { fmt } = useCurrency();
  const item = value;
  const set = (patch) => onChange({ ...item, ...patch });
  const { builtIn, custom, serialLabel } = fieldsForType(typesData, item.type);
  const types = (typesData?.types || []).filter((t) => t.is_active || t.key === item.type);
  const statuses = typesData?.statuses?.length ? typesData.statuses : [
    ["with_borrower", "With the borrower"], ["held", "Held by us"], ["released", "Released to the borrower"],
    ["repossessed", "Repossessed"], ["sold", "Sold"],
  ];
  const photoCount = item.photos.length + (item.existingPhotos?.length || 0);

  const addPhotos = (e) => {
    const files = Array.from(e.target.files || []).slice(0, MAX_PHOTOS - photoCount);
    e.target.value = "";
    if (!files.length) return;
    readPreviews(files, (urls) => onChange({ ...item, photos: [...item.photos, ...files], previews: [...item.previews, ...urls] }));
  };
  const removePhoto = (i) => set({ photos: item.photos.filter((_, x) => x !== i), previews: item.previews.filter((_, x) => x !== i) });

  const secondHand = Number(item.value_second_hand);
  const thirty = secondHand > 0 ? fmt(Math.round(secondHand * 0.3), { minimumFractionDigits: 0, maximumFractionDigits: 0 }) : null;

  return (
    <div className="rounded-xl border border-border p-4 space-y-4 relative">
      {onRemove && (
        <button type="button" onClick={onRemove} title="Remove"
          className="absolute top-3 right-3 text-muted-foreground hover:text-red-500 transition-colors"><X className="h-4 w-4" /></button>
      )}
      {title && <p className="text-xs font-semibold text-muted-foreground capitalize tracking-wide">{title}</p>}

      <div className="grid gap-3 sm:grid-cols-2">
        <Field label="Type">
          <select className={selectCls} value={item.type}
            onChange={(e) => set({ type: e.target.value, details: {}, custom_fields: {} })}>
            {types.map((t) => <option key={t.key} value={t.key}>{t.label}</option>)}
          </select>
        </Field>
        <Field label="Name" required>
          <Input className="h-9" value={item.name} placeholder="e.g. Toyota Vitz"
            onChange={(e) => set({ name: e.target.value })} />
        </Field>
        <Field label={serialLabel}>
          <Input className="h-9" value={item.serial_number} onChange={(e) => set({ serial_number: e.target.value })} />
        </Field>
        <Field label="Status">
          <select className={selectCls} value={item.status} onChange={(e) => set({ status: e.target.value })}>
            {statuses.map(([k, v]) => <option key={k} value={k}>{v}</option>)}
          </select>
        </Field>
      </div>

      <div className="grid gap-3 sm:grid-cols-3">
        <Field label="Value when new">
          <AmountInput className="h-9" min="0" step="0.01" value={item.value_new}
            onChange={(e) => set({ value_new: e.target.value })} />
        </Field>
        <Field label="Second-hand value">
          <AmountInput className="h-9" min="0" step="0.01" value={item.value_second_hand}
            onChange={(e) => set({ value_second_hand: e.target.value })} />
        </Field>
        <Field label="Forced-sale value" hint={thirty ? `30% of second-hand is ${thirty}` : "Quick-sale value, often ~30%"}>
          <AmountInput className="h-9" min="0" step="0.01" value={item.forced_sale_value}
            onChange={(e) => set({ forced_sale_value: e.target.value })} />
        </Field>
      </div>

      {(builtIn.length > 0 || custom.length > 0) && (
        <div className="grid gap-3 sm:grid-cols-2">
          {builtIn.map((f) => (
            <Field key={f.field} label={f.label}>
              <Input className="h-9" type={f.input === "number" ? "number" : f.input === "date" ? "date" : "text"}
                value={item.details?.[f.field] ?? ""}
                onChange={(e) => set({ details: { ...item.details, [f.field]: e.target.value } })} />
            </Field>
          ))}
          {custom.map((f) => (
            <div key={f.id} className={f.field_type === "textarea" ? "sm:col-span-2" : ""}>
              <CustomFieldInput field={{ ...f, required: false }} value={item.custom_fields?.[f.key]}
                onChange={(k, v) => set({ custom_fields: { ...item.custom_fields, [k]: v } })} />
            </div>
          ))}
        </div>
      )}

      <div className="grid gap-3 sm:grid-cols-2">
        <Field label="Condition">
          <Input className="h-9" value={item.condition} placeholder="Good" onChange={(e) => set({ condition: e.target.value })} />
        </Field>
        <Field label="Notes">
          <Input className="h-9" value={item.description} onChange={(e) => set({ description: e.target.value })} />
        </Field>
      </div>

      {/* Photos */}
      <div className="space-y-2">
        <p className="text-sm font-medium text-muted-foreground">Photos</p>
        {photoCount > 0 ? (
          <div className="flex flex-wrap gap-2">
            {(item.existingPhotos || []).map((p) => (
              <div key={p.id} className="relative group/photo">
                {broken.has(p.id) ? (
                  <div className="h-20 w-20 rounded-lg border border-dashed border-border bg-muted flex flex-col items-center justify-center text-muted-foreground" title="File could not be found">
                    <ImageIcon className="h-5 w-5" />
                    <span className="text-[9px] mt-0.5 text-center px-1 leading-tight">Unavailable</span>
                  </div>
                ) : (
                  <a href={p.photo} target="_blank" rel="noopener noreferrer" title="View full size">
                    <img src={p.photo} alt={p.caption || item.name} className="h-20 w-20 object-cover rounded-lg border border-border hover:opacity-90"
                      onError={() => setBroken((b) => new Set(b).add(p.id))} />
                  </a>
                )}
                {onPrintPhoto && !broken.has(p.id) && (
                  <button type="button" onClick={() => onPrintPhoto(p.photo, p.caption || item.name)} title="Print"
                    className="absolute -top-1.5 -left-1.5 h-5 w-5 rounded-full bg-white border border-border text-muted-foreground flex items-center justify-center opacity-0 group-hover/photo:opacity-100 transition-opacity shadow-sm hover:text-brand-primary">
                    <Printer className="h-3 w-3" />
                  </button>
                )}
                {onDeleteExistingPhoto && (
                  <button type="button" onClick={() => onDeleteExistingPhoto(p.id)} disabled={deletingPhotoId === p.id}
                    className="absolute -top-1.5 -right-1.5 h-5 w-5 rounded-full bg-red-500 text-white flex items-center justify-center opacity-0 group-hover/photo:opacity-100 transition-opacity shadow-sm">
                    {deletingPhotoId === p.id ? <Loader2 className="h-3 w-3 animate-spin" /> : <X className="h-3 w-3" />}
                  </button>
                )}
              </div>
            ))}
            {item.previews.map((src, i) => (
              <div key={`new-${i}`} className="relative group/photo">
                <img src={src} alt={`collateral-${i}`} className="h-20 w-20 object-cover rounded-lg border border-border" />
                <button type="button" onClick={() => removePhoto(i)}
                  className="absolute -top-1.5 -right-1.5 h-5 w-5 rounded-full bg-red-500 text-white flex items-center justify-center opacity-0 group-hover/photo:opacity-100 transition-opacity shadow-sm">
                  <X className="h-3 w-3" />
                </button>
              </div>
            ))}
            {photoCount < MAX_PHOTOS && (
              <label className="h-20 w-20 border-2 border-dashed border-border rounded-lg flex flex-col items-center justify-center cursor-pointer hover:border-brand-primary/40 transition-colors">
                <ImagePlus className="h-5 w-5 text-muted-foreground" /><span className="text-[10px] text-muted-foreground mt-0.5">Add more</span>
                <input type="file" className="hidden" accept="image/*" multiple onChange={addPhotos} />
              </label>
            )}
          </div>
        ) : (
          <label className="flex flex-col items-center justify-center h-24 border-2 border-dashed border-border rounded-xl cursor-pointer hover:border-brand-primary/40 transition-colors">
            <Camera className="h-6 w-6 text-muted-foreground mb-1" />
            <span className="text-xs font-medium text-muted-foreground">Click to upload photos</span>
            <span className="text-[11px] text-muted-foreground mt-0.5">JPG, PNG · up to {MAX_PHOTOS} photos</span>
            <input type="file" className="hidden" accept="image/*" multiple onChange={addPhotos} />
          </label>
        )}
      </div>

      {error && <p className="flex items-center gap-1 text-xs text-red-500"><AlertCircle className="h-3 w-3 shrink-0" /> {error}</p>}
    </div>
  );
}
