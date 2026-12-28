import React from "react";
import { MapContainer, Marker, Polyline, Popup, TileLayer } from "react-leaflet";
import L from "leaflet";

const truckIcon = L.divIcon({
  className: "truck-marker",
  html: "<span>TRUCK</span>",
  iconSize: [58, 30],
  iconAnchor: [29, 15],
});

function routeColor(level) {
  const normalized = String(level || "").toLowerCase();
  if (normalized.includes("high") || normalized.includes("critical")) return "#ff596b";
  if (normalized.includes("elevated") || normalized.includes("medium") || normalized.includes("moderate")) return "#ffb84d";
  if (normalized.includes("low")) return "#42d392";
  return "#8393a8";
}

export function ShipmentMap({ shipment, reading, risk }) {
  const route = shipment?.route?.length
    ? shipment.route
    : shipment
      ? [shipment.origin, shipment.destination].filter(Boolean)
      : [];
  const center = route[0] || { lat: 13.0827, lon: 80.2707 };

  return (
    <article className="map-card panel">
      <div className="panel-heading map-heading">
        <div>
          <p className="eyebrow">ROUTE TRACKING</p>
          <h2>{shipment?.shipment_id || "Shipment route"}</h2>
        </div>
        <span className={`map-risk ${String(risk?.level || "").toLowerCase()}`}>Route risk · {risk?.level ? String(risk.level).toUpperCase() : "--"}</span>
      </div>
      <MapContainer
        key={shipment?.shipment_id || "empty"}
        center={[center.lat, center.lon]}
        zoom={6}
        scrollWheelZoom
      >
        <TileLayer
          attribution="&copy; OpenStreetMap contributors"
          url="https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png"
        />
        {route.length > 1 && (
          <Polyline
            positions={route.map((point) => [point.lat, point.lon])}
            pathOptions={{ color: routeColor(risk?.level), weight: 5, opacity: 0.9 }}
          />
        )}
        {reading?.location && (
          <Marker position={[reading.location.lat, reading.location.lon]} icon={truckIcon}>
            <Popup>Live truck position</Popup>
          </Marker>
        )}
      </MapContainer>
      <div className="map-legend"><i style={{ backgroundColor: routeColor(risk?.level) }} /> Route shown by current risk level</div>
    </article>
  );
}
