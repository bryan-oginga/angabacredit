import { lazy, Suspense, useEffect, useState } from "react";
import MemberService from "@/services/api/MemberService";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import {
  Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle,
} from "@/components/ui/dialog";
import { Crosshair, Link2, Loader2, MapPin } from "lucide-react";
import { googleMapsUrl } from "./pins";

const PinMap = lazy(() => import("./PinMap"));

const round6 = (n) => Math.round(Number(n) * 1e6) / 1e6;

// "-1.2921, 36.8219" or a long Google Maps link — parsed here; short links go to the server.
function parseLocally(text) {
  const t = decodeURIComponent(text || "").trim();
  const num = "(-?\\d{1,3}(?:\\.\\d+)?)";
  const patterns = [
    new RegExp(`!3d${num}!4d${num}`),
    new RegExp(`[?&](?:q|query|ll|destination|daddr|center)=${num}\\s*,\\s*${num}`),
    new RegExp(`/place/${num}\\s*,\\s*\\+?${num}`),
    new RegExp(`@${num},${num}`),
    new RegExp(`^${num}\\s*,\\s*${num}$`),
  ];
  for (const re of patterns) {
    const m = t.match(re);
    if (m) {
      const lat = Number(m[1]), lng = Number(m[2]);
      if (Math.abs(lat) <= 90 && Math.abs(lng) <= 180 && !(lat === 0 && lng === 0)) return [lat, lng];
    }
  }
  return null;
}

/* Set a map pin three ways: paste a Google Maps link / coordinates, click the map,
   or use this device's current position. onSave(lat, lng) — both null to clear. */
export default function PinPickerDialog({ open, onClose, title, description, initial, onSave }) {
  const [pin, setPin] = useState(null);       // [lat, lng] | null
  const [link, setLink] = useState("");
  const [busy, setBusy] = useState(null);     // null | "link" | "gps" | "save"
  const [error, setError] = useState(null);

  useEffect(() => {
    if (!open) return;
    const lat = initial?.latitude, lng = initial?.longitude;
    setPin(lat != null && lng != null ? [Number(lat), Number(lng)] : null);
    setLink(""); setError(null); setBusy(null);
  }, [open, initial]);

  const useLink = async () => {
    setError(null);
    const local = parseLocally(link);
    if (local) { setPin(local); return; }
    setBusy("link");
    try {
      const r = await MemberService.parseMapLink(link);
      setPin([Number(r.latitude), Number(r.longitude)]);
    } catch (e) {
      setError(e?.response?.data?.detail || "Couldn't read a location from that link.");
    } finally { setBusy(null); }
  };

  const useMyLocation = () => {
    setError(null);
    if (!navigator.geolocation) { setError("This browser can't share its location."); return; }
    setBusy("gps");
    navigator.geolocation.getCurrentPosition(
      (pos) => { setPin([pos.coords.latitude, pos.coords.longitude]); setBusy(null); },
      () => { setError("Location permission was refused or unavailable."); setBusy(null); },
      { enableHighAccuracy: true, timeout: 15000 },
    );
  };

  const save = async (clear = false) => {
    setBusy("save"); setError(null);
    try {
      await onSave(clear || !pin ? null : round6(pin[0]), clear || !pin ? null : round6(pin[1]));
      onClose();
    } catch (e) {
      const d = e?.response?.data;
      setError(d && typeof d === "object" ? Object.values(d).flat().join(" ") : "Couldn't save the location.");
    } finally { setBusy(null); }
  };

  return (
    <Dialog open={open} onOpenChange={(v) => !v && busy !== "save" && onClose()}>
      <DialogContent className="sm:max-w-2xl max-h-[92vh] overflow-y-auto">
        <DialogHeader>
          <DialogTitle>{title}</DialogTitle>
          <DialogDescription>{description || "Paste a Google Maps link, or click the map to drop the pin."}</DialogDescription>
        </DialogHeader>

        <div className="space-y-3">
          <div className="flex gap-2">
            <Input value={link} onChange={(e) => setLink(e.target.value)} placeholder="Google Maps link or coordinates"
              onKeyDown={(e) => { if (e.key === "Enter" && link.trim()) { e.preventDefault(); useLink(); } }} />
            <Button type="button" variant="outline" onClick={useLink} disabled={!link.trim() || busy !== null}>
              {busy === "link" ? <Loader2 className="h-4 w-4 animate-spin" /> : <Link2 className="h-4 w-4" />}
              <span className="ml-1.5 hidden sm:inline">Use link</span>
            </Button>
          </div>
          <div className="flex flex-wrap items-center justify-between gap-2">
            <Button type="button" variant="ghost" size="sm" className="px-0 text-brand-primary dark:text-brand-secondary"
              onClick={useMyLocation} disabled={busy !== null}>
              {busy === "gps" ? <Loader2 className="mr-1.5 h-4 w-4 animate-spin" /> : <Crosshair className="mr-1.5 h-4 w-4" />}
              Use my current location
            </Button>
            {pin && (
              <span className="flex items-center gap-1 text-xs text-muted-foreground font-mono">
                <MapPin className="h-3.5 w-3.5 text-brand-primary dark:text-brand-secondary" />
                {round6(pin[0])}, {round6(pin[1])}
                <a href={googleMapsUrl(pin[0], pin[1])} target="_blank" rel="noreferrer"
                  className="ml-2 font-sans text-brand-primary dark:text-brand-secondary hover:underline">Check in Google Maps</a>
              </span>
            )}
          </div>
          <Suspense fallback={<div className="flex h-[320px] items-center justify-center rounded-lg border border-border">
            <Loader2 className="h-5 w-5 animate-spin text-brand-primary" /></div>}>
            <PinMap lat={pin?.[0]} lng={pin?.[1]} onPick={(lat, lng) => setPin([lat, lng])} />
          </Suspense>
          {error && <p className="text-sm text-destructive">{error}</p>}
        </div>

        <DialogFooter className="gap-2 sm:justify-between">
          {initial?.latitude != null ? (
            <Button type="button" variant="ghost" className="text-destructive" onClick={() => save(true)} disabled={busy !== null}>
              Remove pin
            </Button>
          ) : <span />}
          <div className="flex gap-2">
            <Button type="button" variant="ghost" onClick={onClose} disabled={busy === "save"}>Cancel</Button>
            <Button type="button" onClick={() => save(false)} disabled={!pin || busy !== null}>
              {busy === "save" && <Loader2 className="mr-1.5 h-4 w-4 animate-spin" />}Save pin
            </Button>
          </div>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
