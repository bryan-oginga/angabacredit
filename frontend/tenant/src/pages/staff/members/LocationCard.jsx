import { useState } from "react";
import MemberService from "@/services/api/MemberService";
import { Card, CardContent } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Camera, ChevronDown, Loader2, MapPin, Pencil, Plus } from "lucide-react";
import PinPickerDialog from "@/components/location/PinPickerDialog";
import { hasPin, PinPreview } from "@/components/location/pins";
import { viewDocument } from "@/utils/documentViewer";
import { clientArea } from "@/utils/localization";

const PLACES = [
  { key: "home", label: "Home" },
  { key: "business", label: "Business" },
];

/* Client's home and business map pins, opened in Google Maps for field visits. */
export default function LocationCard({ member, canEdit, onSaved }) {
  const [editing, setEditing] = useState(null);   // null | "home" | "business"
  const [open, setOpen] = useState(false);         // collapsed by default
  const [photoBusy, setPhotoBusy] = useState(false);
  const [photoError, setPhotoError] = useState(null);
  const uploadPhoto = async (e) => {
    const file = e.target.files?.[0];
    e.target.value = "";
    if (!file) return;
    setPhotoBusy(true); setPhotoError(null);
    try {
      const form = new FormData();
      form.append("house_photo", file);
      await MemberService.updateMember(member.id, form);
      onSaved?.();
    } catch {
      setPhotoError("Couldn't upload the photo.");
    } finally { setPhotoBusy(false); }
  };
  const place = PLACES.find((p) => p.key === editing);
  const address = [member.address, member.landmark, clientArea(member)].filter(Boolean).join(", ");

  const save = async (lat, lng) => {
    await MemberService.updateMember(member.id, { [`${editing}_latitude`]: lat, [`${editing}_longitude`]: lng });
    onSaved?.();
  };

  return (
    <Card className="border-border shadow-sm rounded-2xl overflow-hidden">
      <button type="button" onClick={() => setOpen((o) => !o)} aria-expanded={open}
              className={`flex w-full items-center gap-2 px-4 py-3 bg-muted/70 text-left ${open ? "border-b border-border" : ""}`}>
        <MapPin className="h-3.5 w-3.5 text-brand-primary" />
        <p className="text-xs font-bold text-muted-foreground capitalize tracking-wide">Location</p>
        <ChevronDown className={`ml-auto h-4 w-4 text-muted-foreground transition-transform ${open ? "rotate-180" : ""}`} />
      </button>
      {open && (
      <CardContent className="p-4 grid gap-5 md:grid-cols-2">
        {PLACES.map(({ key, label }) => {
          const lat = member[`${key}_latitude`], lng = member[`${key}_longitude`];
          const set = hasPin(lat, lng);
          return (
            <div key={key} className="space-y-2">
              <div className="flex items-center justify-between gap-2">
                <p className="text-sm font-semibold text-foreground">{label}</p>
                {canEdit && (
                  <Button variant="outline" size="sm"
                    className="h-7 gap-1 rounded-lg px-2.5 text-[11px] font-semibold text-brand-primary border-brand-primary/30 hover:bg-brand-primary/10 hover:text-brand-primary"
                    onClick={() => setEditing(key)}>
                    {set ? <><Pencil className="h-3 w-3" />Change pin</> : <><Plus className="h-3 w-3" />Add pin</>}
                  </Button>
                )}
              </div>
              {set ? <PinPreview lat={lat} lng={lng} /> : (
                <p className="text-xs italic text-muted-foreground">
                  No {label.toLowerCase()} pin yet.{key === "home" && address ? ` Address on file: ${address}.` : ""}
                </p>
              )}
            </div>
          );
        })}
        <div className="space-y-2 md:col-span-2">
          <div className="flex items-center justify-between gap-2">
            <p className="text-sm font-semibold text-foreground">House / premises photo</p>
            {canEdit && (
              <label className="inline-flex h-7 cursor-pointer items-center gap-1 rounded-lg border border-brand-primary/30 px-2.5 text-[11px] font-semibold text-brand-primary hover:bg-brand-primary/10">
                {photoBusy ? <Loader2 className="h-3 w-3 animate-spin" /> : <Camera className="h-3 w-3" />}
                {member.house_photo ? "Replace photo" : "Add photo"}
                <input type="file" accept="image/*" className="hidden" onChange={uploadPhoto} disabled={photoBusy} />
              </label>
            )}
          </div>
          {member.house_photo ? (
            <button type="button" onClick={() => viewDocument(member.house_photo)}
              className="text-xs font-medium text-brand-primary dark:text-brand-secondary hover:underline">
              View photo
            </button>
          ) : <p className="text-xs italic text-muted-foreground">No photo yet.</p>}
          {photoError && <p className="text-xs text-destructive">{photoError}</p>}
        </div>
      </CardContent>
      )}
      <PinPickerDialog
        open={editing !== null}
        onClose={() => setEditing(null)}
        title={`${place?.label || ""} location — ${member.full_name || "client"}`}
        initial={editing ? { latitude: member[`${editing}_latitude`], longitude: member[`${editing}_longitude`] } : null}
        onSave={save}
      />
    </Card>
  );
}
