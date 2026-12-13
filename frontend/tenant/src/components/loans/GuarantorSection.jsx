import React from "react";
import { CheckCircle, FileText, IdCard } from "lucide-react";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { cn } from "@/lib/utils";
import PhotoPicker from "@/components/common/PhotoPicker";
import { ClientPicker } from "@/components/commissions/ReferralFields";

const PAPERS = ".pdf,.jpg,.jpeg,.png";

const Box = ({ label, required, children }) => (
  <div className="space-y-1.5">
    <Label className="text-sm font-medium text-muted-foreground">
      {label}{required && <span className="text-red-500"> *</span>}
    </Label>
    {children}
  </div>
);

/* Step 3 of a loan application. g: useGuarantor(); applicantId: the borrower, who can't be picked. */
export default function GuarantorSection({ g, applicantId }) {
  const must = (key) => g.required(key) && g.hasPerson;
  const text = (key, label, rule, props = {}) => (
    <Box label={label} required={rule && must(rule)}>
      <Input className="h-10" aria-label={label} value={g.details[key]} onChange={(e) => g.setDetail(key, e.target.value)} {...props} />
    </Box>
  );
  const upload = (key, label, rule, props) => (
    <Box label={label} required={rule && must(rule) && !g.onFile[key] && g.mode !== "client"}>
      <PhotoPicker file={g.files[key]} onRemove={() => g.setFile(key, null)}
        onPick={(e) => e.target.files?.[0] && g.setFile(key, e.target.files[0])} {...props}
        {...(g.onFile[key] && { text: "On file. Upload to replace" })} />
    </Box>
  );
  const modes = [
    ["new", "New person"], ["client", "Existing client"],
    ...(g.registered.length ? [["registered", "Client's registered guarantor"]] : []),
  ];

  return (
    <div className="space-y-5">
      <div role="radiogroup" aria-label="Guarantor" className="flex overflow-hidden rounded-xl border border-border">
        {modes.map(([key, label], i) => (
          <button key={key} type="button" role="radio" aria-checked={g.mode === key} onClick={() => g.setMode(key)}
            className={cn("flex-1 px-3 py-2.5 text-sm font-semibold transition-colors", i > 0 && "border-l border-border",
              g.mode === key ? "bg-brand-primary text-white" : "bg-card text-muted-foreground hover:bg-accent")}>
            {label}
          </button>
        ))}
      </div>

      {g.mode === "registered" && g.registered.map((r) => (
        <button key={r.id} type="button" onClick={() => g.pickRegistered(r)}
          className={cn("flex w-full items-center justify-between rounded-xl border px-4 py-3 text-left",
            g.registeredId === r.id ? "border-brand-primary bg-brand-primary/5" : "border-border hover:bg-accent")}>
          <span>
            <span className="block text-sm font-semibold text-foreground">
              {r.full_name}{r.is_primary && <span className="ml-2 text-xs font-medium text-brand-primary dark:text-brand-secondary">Primary</span>}
            </span>
            <span className="text-xs text-muted-foreground">
              {[r.phone_number, r.relationship, r.id_number && `ID ${r.id_number}`].filter(Boolean).join(" · ")}
            </span>
          </span>
          {g.registeredId === r.id && <CheckCircle className="h-4 w-4 shrink-0 text-brand-primary dark:text-brand-secondary" />}
        </button>
      ))}

      {g.mode === "client" && (
        <div className="space-y-1.5">
          <Label className="text-sm font-medium text-muted-foreground">Client</Label>
          <ClientPicker value={g.client} onChange={g.setClient} excludeId={applicantId} />
          <p className="text-xs text-muted-foreground">
            {g.client?.phone ? `${g.client.phone}. ` : ""}Name, phone, ID and photo come from the client's record.
          </p>
        </div>
      )}

      {g.mode !== "client" && (
        <>
          <div className="grid gap-4 md:grid-cols-3">
            {text("first_name", "First name", "full_name")}
            {text("middle_name", "Middle name")}
            {text("last_name", "Last name", "full_name")}
          </div>
          <div className="grid gap-4 md:grid-cols-2">
            {text("phone_number", "Phone number", "phone_number", { type: "tel", maxLength: 15 })}
            {text("alt_phone", "Second phone number", "alt_phone", { type: "tel", maxLength: 20 })}
            {text("national_id", "National ID", "national_id", { maxLength: 30 })}
            {text("email", "Email", null, { type: "email" })}
          </div>
        </>
      )}

      {(g.mode !== "client" || g.client) && (
        <div className="grid gap-4 md:grid-cols-2">
          {g.mode === "client" && text("alt_phone", "Second phone number", "alt_phone", { type: "tel", maxLength: 20 })}
          {upload("photo", "Photo", "photo")}
          {upload("id_document", "Copy of ID or passport", "id_document", { icon: IdCard, accept: PAPERS, text: "Upload or drop a file" })}
          {upload("secondary_document", "Property or logbook", null, { icon: FileText, accept: PAPERS, text: "Upload or drop a file" })}
          {upload("other_document", "Other document", null, { icon: FileText, accept: PAPERS, text: "Upload or drop a file" })}
        </div>
      )}
    </div>
  );
}

const FILE_LABELS = { photo: "Photo", id_document: "ID", secondary_document: "Property or logbook", other_document: "Other document" };

/* The guarantor on the review step. Row: the page's own label/value row. */
export function GuarantorReview({ g, Row, onAdd }) {
  if (!g.hasPerson) {
    return (
      <p className="text-sm text-muted-foreground">
        No guarantor added.{" "}
        <button type="button" onClick={onAdd} className="font-semibold text-brand-primary hover:underline dark:text-brand-secondary">Add one</button>
      </p>
    );
  }
  const files = Object.entries(g.files).filter(([, f]) => f);
  return (
    <div className="grid grid-cols-2 gap-x-6 gap-y-3 text-sm">
      <Row label="Name" value={g.review.name} />
      <Row label="Phone" value={g.review.phone} />
      {g.review.alt_phone && <Row label="Second phone" value={g.review.alt_phone} />}
      {g.review.national_id && <Row label="National ID" value={g.review.national_id} />}
      {g.review.email && <Row label="Email" value={g.review.email} />}
      {g.mode === "client" && <Row label="Guarantor is" value="An existing client" />}
      {files.length > 0 && <Row label="Uploads" value={files.map(([k]) => FILE_LABELS[k]).join(", ")} />}
    </div>
  );
}
