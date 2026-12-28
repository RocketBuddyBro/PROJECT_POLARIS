import React, { useMemo } from "react";
import { MapContainer, Marker, Polyline, Popup, TileLayer } from "react-leaflet";
import L from "leaflet";

const truckIcon = L.divIcon({
  className: "truck-marker",
  html: "<span>TRUCK</span>",
  iconSize: [58, 30],
  iconAnchor: [29, 15],
});

// Distinct line colours for alternative routes (up to five).
const ALTERNATIVE_COLORS = ["#4d9fff", "#b478ff", "#38c6d9", "#f59f4c", "#7ddc8a", "#ff7ab8"];

function routeColor(level) {
  const normalized = String(level || "").toLowerCase();
  if (normalized.includes("high") || normalized.includes("critical")) return "#ff596b";
  if (normalized.includes("elevated") || normalized.includes("medium") || normalized.includes("moderate")) return "#ffb84d";
  if (normalized.includes("low")) return "#42d392";
  return "#8393a8";
}

/**
 * Converts GeoJSON `[lon, lat]` pairs (the backend reroute payload format)
 * into Leaflet `[lat, lon]` positions. Malformed pairs are filtered out.
 */
export function toLatLng(coordinates) {
  if (!Array.isArray(coordinates)) return [];
  return coordinates
    .filter(
      (pair) =>
        Array.isArray(pair) &&
        pair.length >= 2 &&
        Number.isFinite(Number(pair[0])) &&
        Number.isFinite(Number(pair[1])),
    )
    .map(([lon, lat]) => [Number(lat), Number(lon)]);
}

/** Signed one-decimal delta text, e.g. "+18.8 km" / "-12.3 km". */
export function formatDelta(value, unit) {
  if (value === null || value === undefined || value === "") return `-- ${unit}`;
  const numeric = Number(value);
  if (!Number.isFinite(numeric)) return `-- ${unit}`;
  const rounded = Math.round(numeric * 10) / 10;
  return `${rounded > 0 ? "+" : ""}${rounded.toFixed(1)} ${unit}`;
}

export function ShipmentMap({ shipment, reading, risk, reroute }) {
  const waypointRoute = shipment?.route?.length
    ? shipment.route
    : shipment
      ? [shipment.origin, shipment.destination].filter(Boolean)
      : [];
  const center = waypointRoute[0] || { lat: 13.0827, lon: 80.2707 };

  // Prefer the road geometry from reroute-options; fall back to the
  // shipment's own waypoints so the map never loses its current route.
  const currentPositions = useMemo(() => {
    const road = toLatLng(reroute?.current_route?.coordinates);
    return road.length > 1 ? road : waypointRoute.map((point) => [point.lat, point.lon]);
  }, [reroute, waypointRoute]);

  const alternatives = Array.isArray(reroute?.alternatives) ? reroute.alternatives : [];
  const source = reroute?.provenance?.source
    ? String(reroute.provenance.source).toLowerCase()
    : null;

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
        {currentPositions.length > 1 && (
          <Polyline
            positions={currentPositions}
            pathOptions={{ color: routeColor(risk?.level), weight: 5, opacity: 0.9 }}
          />
        )}
        {alternatives.map((alternative, index) => {
          const positions = toLatLng(alternative?.coordinates);
          if (positions.length < 2) return null;
          return (
            <Polyline
              key={alternative?.index ?? index}
              positions={positions}
              pathOptions={{
                color: ALTERNATIVE_COLORS[index % ALTERNATIVE_COLORS.length],
                weight: 4,
                opacity: 0.85,
                dashArray: "8 6",
              }}
            />
          );
        })}
        {(reading?.location || shipment?.origin) && (
          <Marker
            position={[
              reading?.location?.lat ?? shipment.origin.lat,
              reading?.location?.lon ?? shipment.origin.lon,
            ]}
            icon={truckIcon}
          >
            <Popup>{reading?.location ? "Live truck position" : "Truck at journey origin"}</Popup>
          </Marker>
        )}
      </MapContainer>
      {reroute && (
        <div className="reroute-summary">
          <span className="reroute-caption">REROUTE OPTIONS</span>
          {alternatives.length ? (
            alternatives.map((alternative, index) => (
              <span className="reroute-row" key={alternative?.index ?? index}>
                <i
                  style={{ backgroundColor: ALTERNATIVE_COLORS[index % ALTERNATIVE_COLORS.length] }}
                  aria-hidden="true"
                />
                <b>ALT {alternative?.index ?? index + 1}</b>
                <span>
                  {formatDelta(alternative?.distance_delta_km, "km")} ·{" "}
                  {formatDelta(alternative?.duration_delta_min, "min")}
                </span>
              </span>
            ))
          ) : (
            <span className="reroute-row">No alternative routes returned</span>
          )}
          {source && <span className={`freshness freshness-${source}`}>{source}</span>}
        </div>
      )}
      <div className="map-legend"><i style={{ backgroundColor: routeColor(risk?.level) }} /> Route shown by current risk level</div>
    </article>
  );
}
