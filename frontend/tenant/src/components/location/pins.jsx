import { MapPin, Navigation } from "lucide-react";

export const hasPin = (lat, lng) => lat != null && lat !== "" && lng != null && lng !== "";

export const googleMapsUrl = (lat, lng) => `https://www.google.com/maps/search/?api=1&query=${lat},${lng}`;
export const directionsUrl = (lat, lng) => `https://www.google.com/maps/dir/?api=1&destination=${lat},${lng}`;

/* A saved pin: small Google map preview plus "Open" / "Directions" links. */
export function PinPreview({ lat, lng, height = 160 }) {
  if (!hasPin(lat, lng)) return null;
  return (
    <div className="space-y-2">
      <iframe
        title="Map" loading="lazy" referrerPolicy="no-referrer-when-downgrade"
        className="w-full rounded-lg border border-border" style={{ height }}
        src={`https://maps.google.com/maps?q=${lat},${lng}&z=16&output=embed`}
      />
      <div className="flex flex-wrap items-center gap-x-4 gap-y-1 text-xs">
        <a href={googleMapsUrl(lat, lng)} target="_blank" rel="noreferrer"
          className="inline-flex items-center gap-1 font-medium text-brand-primary dark:text-brand-secondary hover:underline">
          <MapPin className="h-3.5 w-3.5" /> Open in Google Maps
        </a>
        <a href={directionsUrl(lat, lng)} target="_blank" rel="noreferrer"
          className="inline-flex items-center gap-1 font-medium text-brand-primary dark:text-brand-secondary hover:underline">
          <Navigation className="h-3.5 w-3.5" /> Directions
        </a>
        <span className="font-mono text-muted-foreground">{Number(lat).toFixed(6)}, {Number(lng).toFixed(6)}</span>
      </div>
    </div>
  );
}
