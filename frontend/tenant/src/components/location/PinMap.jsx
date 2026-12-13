import { useEffect } from "react";
import { CircleMarker, MapContainer, TileLayer, useMap, useMapEvents } from "react-leaflet";
import "leaflet/dist/leaflet.css";

// Kenya, roughly — where the map opens when there's no pin yet.
const DEFAULT_CENTER = [-0.6, 37.5];

function ClickToPin({ onPick }) {
  useMapEvents({ click: (e) => onPick?.(e.latlng.lat, e.latlng.lng) });
  return null;
}

function FollowPin({ lat, lng }) {
  const map = useMap();
  useEffect(() => {
    if (lat != null && lng != null) map.setView([lat, lng], Math.max(map.getZoom(), 16));
  }, [lat, lng, map]);
  return null;
}

/* Map for dropping a pin: click anywhere to move it. OpenStreetMap tiles, no API key.
   Loaded lazily (Leaflet is only needed when someone edits a location). */
export default function PinMap({ lat, lng, onPick, height = 320 }) {
  const has = lat != null && lng != null;
  return (
    <div className="overflow-hidden rounded-lg border border-border" style={{ height }}>
      <MapContainer center={has ? [lat, lng] : DEFAULT_CENTER} zoom={has ? 16 : 6} scrollWheelZoom
        style={{ height: "100%", width: "100%" }}>
        <TileLayer
          attribution='&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors'
          url="https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png"
        />
        <ClickToPin onPick={onPick} />
        <FollowPin lat={lat} lng={lng} />
        {has && (
          <CircleMarker center={[lat, lng]} radius={10}
            pathOptions={{ color: "#ffffff", weight: 3, fillColor: "#dc2626", fillOpacity: 1 }} />
        )}
      </MapContainer>
    </div>
  );
}
