import React, { useEffect, useMemo, useRef, useState } from "react";
import { MapContainer, Marker, Polyline, Popup, TileLayer } from "react-leaflet";
import L from "leaflet";
import { deriveHazardMarkers, hazardCycle } from "../utils/hazardMarkers";

const truckIcon = L.divIcon({
  className: "truck-marker",
  html: "<span>TRUCK</span>",
  iconSize: [58, 30],
  iconAnchor: [29, 15],
});

// Distinct line colours for alternative routes (up to five).
const ALTERNATIVE_COLORS = ["#facc15", "#22c55e", "#38c6d9", "#f59f4c", "#b478ff", "#ff7ab8"];

// Plan B diversion line (Patch #7): cyan, deliberately outside the risk
// palette and the alternative-route palette.
const DIVERSION_COLOR = "#22d3ee";

// Applied Re-route line (Patch #7 extension): solid blue — the truck is
// driving a specific alternative road toward the original destination.
const APPLIED_ROUTE_COLOR = "#4d9fff";

const MAP_VIEWS = {
  street: {
    label: "Street",
    url: "https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png",
    attribution: "&copy; OpenStreetMap contributors",
    subdomains: ["a", "b", "c"],
    maxNativeZoom: 19,
  },
  satellite: {
    label: "Satellite",
    url: "https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}",
    attribution: "Tiles &copy; Esri, Maxar, Earthstar Geographics, and the GIS User Community",
    maxNativeZoom: 19,
  },
  terrain: {
    label: "Terrain",
    url: "https://{s}.tile.opentopomap.org/{z}/{x}/{y}.png",
    attribution: "Map data &copy; OpenStreetMap contributors, SRTM | Map style &copy; OpenTopoMap (CC-BY-SA)",
    subdomains: ["a", "b", "c"],
    maxNativeZoom: 17,
  },
};

const depotIcon = L.divIcon({
  className: "depot-marker",
  html: "<span>❄</span>",
  iconSize: [30, 30],
  iconAnchor: [15, 15],
});

function hazardIcon(hazard) {
  return L.divIcon({
    className: `hazard-marker hazard-${hazard.kind}`,
    html: `<span>${hazard.icon || "!"}</span>`,
    iconSize: [26, 26],
    iconAnchor: [13, 13],
  });
}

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

export function ShipmentMap({ theme = "light", shipment, reading, risk, reroute, alerts, queueStatus, diversion, routeOverride, previewedAlternativeIndex = null, depotReached = false }) {
  const [mapView, setMapView] = useState(() => {
    const savedView = window.localStorage.getItem("polaris-map-view");
    return Object.prototype.hasOwnProperty.call(MAP_VIEWS, savedView) ? savedView : "street";
  });
  const selectedMapView = MAP_VIEWS[mapView];
  const waypointRoute = shipment?.route?.length
    ? shipment.route
    : shipment
      ? [shipment.origin, shipment.destination].filter(Boolean)
      : [];
  const center = waypointRoute[0] || { lat: 13.0827, lon: 80.2707 };

  // Prefer the road geometry from reroute-options; fall back to the
  // shipment's own waypoints so the map never loses its current route.
  const basePositions = useMemo(() => {
    const road = toLatLng(reroute?.current_route?.coordinates);
    return road.length > 1 ? road : waypointRoute.map((point) => [point.lat, point.lon]);
  }, [reroute, waypointRoute]);

  // Plan B override (Patch #7): when a diversion is active, the backend's
  // spliced polyline (travelled prefix + diversion leg) replaces the drawn
  // route, so the map always shows where the truck is actually headed.
  const diversionPositions = useMemo(() => toLatLng(diversion?.coordinates), [diversion]);
  const diversionActive = diversionPositions.length > 1;
  // Re-route / Restore override (Patch #7 extension): the latest applied
  // alternative road or restored route takes the same precedence slot,
  // without the depot-diversion styling.
  const overridePositions = useMemo(
    () => toLatLng(routeOverride?.coordinates),
    [routeOverride],
  );
  const overrideActive = overridePositions.length > 1;
  const currentPositions = diversionActive
    ? diversionPositions
    : overrideActive
      ? overridePositions
      : basePositions;

  // Trim the travelled portion behind the truck so the highlighted route only
  // extends forward from the live truck position to the destination.
  const activeRoutePositions = useMemo(() => {
    const truckLat = Number(reading?.location?.lat);
    const truckLon = Number(reading?.location?.lon);
    if (
      currentPositions.length < 2 ||
      reading?.location?.lat == null ||
      reading?.location?.lon == null ||
      !Number.isFinite(truckLat) ||
      !Number.isFinite(truckLon)
    ) {
      return currentPositions;
    }
    let nearestIdx = 0;
    let nearestDist = Infinity;
    for (let i = 0; i < currentPositions.length; i += 1) {
      const dLat = currentPositions[i][0] - truckLat;
      const dLon = currentPositions[i][1] - truckLon;
      const dist = dLat * dLat + dLon * dLon;
      if (dist < nearestDist) {
        nearestDist = dist;
        nearestIdx = i;
      }
    }
    const tail = currentPositions.slice(nearestIdx + 1);
    if (tail.length > 0) return [[truckLat, truckLon], ...tail];
    // Audit #3: the truck sits on (or past) the final vertex. Returning an
    // empty tail erased the route exactly when the journey completed — the
    // legend still promised a risk-coloured line. Keep the full route drawn
    // at progress >= 1; for any geometry where the nearest vertex is the
    // last one (notably the 2-point fallback, which vanishes at the
    // midpoint) keep the forward segment truck → destination.
    if (Number(reading?.route_progress) >= 1) return currentPositions;
    return [[truckLat, truckLon], currentPositions[currentPositions.length - 1]];
  }, [currentPositions, reading?.location?.lat, reading?.location?.lon, reading?.route_progress]);

  const alternatives = Array.isArray(reroute?.alternatives) ? reroute.alternatives : [];
  const source = reroute?.provenance?.source
    ? String(reroute.provenance.source).toLowerCase()
    : null;

  // Hazard beacons remain pinned to their source coordinates while cycling
  // visibility. The first-seen registry resets when the selected shipment
  // changes; depot arrival suppresses refrigeration alerts.
  const [mapNow, setMapNow] = useState(() => Date.now());
  useEffect(() => {
    const timer = setInterval(() => setMapNow(Date.now()), 1000);
    return () => clearInterval(timer);
  }, []);
  const hazardFirstSeen = useRef({});
  const hazardShipmentId = useRef(null);
  if (hazardShipmentId.current !== (shipment?.shipment_id || null)) {
    hazardShipmentId.current = shipment?.shipment_id || null;
    hazardFirstSeen.current = {};
  }
  const hazards = useMemo(() => {
    const derived = deriveHazardMarkers({
      alerts,
      reading,
      queueStatus,
      now: mapNow,
      depotReached,
      firstSeen: hazardFirstSeen.current,
    });
    const firstSeen = hazardFirstSeen.current;
    for (const hazard of derived) {
      if (firstSeen[hazard.id] === undefined) firstSeen[hazard.id] = mapNow;
    }
    return derived.filter((hazard) => {
      const seenAt = Number.isFinite(Number(firstSeen[hazard.id]))
        ? Number(firstSeen[hazard.id])
        : mapNow;
      return hazardCycle(seenAt, mapNow).visible;
    });
  }, [alerts, reading, queueStatus, mapNow, depotReached]);

  const depotCoords = diversion?.target_coords;
  const finiteCoord = (value) => {
    const numeric = Number(value);
    return value != null && Number.isFinite(numeric) ? numeric : null;
  };
  const depotLat = finiteCoord(depotCoords?.lat);
  const depotLon = finiteCoord(depotCoords?.lon);
  const depotValid = diversionActive && depotLat !== null && depotLon !== null;
  const diversionKm = Number(diversion?.distance_km);

  return (
    <article className="map-card panel">
      <div className="panel-heading map-heading">
        <div>
          <p className="eyebrow">ROUTE TRACKING</p>
          <h2>{shipment?.shipment_id || "Shipment route"}</h2>
        </div>
        <div className="map-heading-tools">
          <label className="map-view-control">
            <span>MAP VIEW</span>
            <select
              aria-label="Map view"
              value={mapView}
              onChange={(event) => {
                setMapView(event.target.value);
                window.localStorage.setItem("polaris-map-view", event.target.value);
              }}
            >
              {Object.entries(MAP_VIEWS).map(([value, view]) => (
                <option key={value} value={value}>{view.label}</option>
              ))}
            </select>
          </label>
          <span className={`map-risk ${String(risk?.level || "").toLowerCase()}`}>Route risk · {risk?.level ? String(risk.level).toUpperCase() : "--"}</span>
        </div>
      </div>
      <MapContainer
        className={`shipment-map ${theme === "light"
          ? ""
          : theme === "ocean"
            ? "shipment-map-ocean"
            : theme === "sunset"
              ? "shipment-map-sunset"
              : "shipment-map-dark"} map-view-${mapView}`}
        key={`${shipment?.shipment_id || "empty"}-${theme}`}
        center={[center.lat, center.lon]}
        zoom={6}
        maxZoom={19}
        scrollWheelZoom
      >
        <TileLayer
          key={mapView}
          attribution={selectedMapView.attribution}
          url={selectedMapView.url}
          {...(selectedMapView.subdomains ? { subdomains: selectedMapView.subdomains } : {})}
          maxZoom={19}
          maxNativeZoom={selectedMapView.maxNativeZoom}
        />
        {activeRoutePositions.length > 1 && (
          <Polyline
            positions={activeRoutePositions}
            pathOptions={diversionActive
              ? { color: DIVERSION_COLOR, weight: 5, opacity: 0.95 }
              : overrideActive
                ? { color: APPLIED_ROUTE_COLOR, weight: 5, opacity: 0.95 }
                : { color: routeColor(risk?.level), weight: 5, opacity: 0.9 }}
          />
        )}
        {!diversionActive && alternatives.map((alternative, index) => {
          const positions = toLatLng(alternative?.coordinates);
          if (positions.length < 2) return null;
          const altIndex = alternative?.index ?? index + 1;
          // Re-route stepper preview: the selected road gets a solid
          // highlight over its dashed baseline as the user cycles.
          const previewed =
            previewedAlternativeIndex != null && altIndex === previewedAlternativeIndex;
          const color = ALTERNATIVE_COLORS[index % ALTERNATIVE_COLORS.length];
          return (
            <React.Fragment key={alternative?.index ?? index}>
              <Polyline
                positions={positions}
                pathOptions={{
                  color,
                  weight: 4,
                  opacity: 0.85,
                  dashArray: "8 6",
                }}
              />
              {previewed && (
                <Polyline
                  positions={positions}
                  pathOptions={{ color, weight: 7, opacity: 1 }}
                />
              )}
            </React.Fragment>
          );
        })}
        {hazards.map((hazard) => (
          <Marker
            key={hazard.id}
            position={[hazard.position.lat, hazard.position.lon]}
            icon={hazardIcon(hazard)}
            zIndexOffset={1000}
          >
            <Popup>
              <div className="hazard-popup">
                <div className="hazard-title-row">
                  <strong>{hazard.title}</strong>
                  <span className={`severity severity-${hazard.severity}`}>{hazard.severity.toUpperCase()}</span>
                </div>
                {hazard.timestamp && <span className="hazard-time">{hazard.timestamp}</span>}
                {hazard.evidenceLines.map((line, index) => (
                  <p className="hazard-evidence" key={index}>{line}</p>
                ))}
                <span className={`hazard-status ${hazard.status === "ACTIVE" ? "hazard-status-active" : "hazard-status-ack"}`}>
                  {hazard.status}
                </span>
              </div>
            </Popup>
          </Marker>
        ))}
        {depotValid && (
          <Marker
            position={[depotLat, depotLon]}
            icon={depotIcon}
            zIndexOffset={1000}
          >
            <Popup>
              <div className="depot-popup">
                <strong>COLD DEPOT</strong>
                <span className="depot-name">{diversion.diverted_to || "Diversion target"}</span>
                {Number.isFinite(diversionKm) && (
                  <span className="depot-distance">{diversionKm.toFixed(1)} km from truck</span>
                )}
                <span className={`depot-badge ${diversion.coordinate_status === "verified" ? "depot-badge-verified" : "depot-badge-approx"}`}>
                  {diversion.coordinate_status === "verified" ? "VERIFIED" : "APPROXIMATE"}
                </span>
              </div>
            </Popup>
          </Marker>
        )}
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
      {diversionActive && (
        <div className="diversion-notice" role="status">
          Plan B active — diverting to {diversion.diverted_to}
          {Number.isFinite(diversionKm) ? ` (${diversionKm.toFixed(1)} km)` : ""}
        </div>
      )}
      {!diversionActive && overrideActive && (
        <div className="diversion-notice route-notice" role="status">
          {routeOverride?.target_type === "restore_original"
            ? `Route restored — heading back to ${routeOverride?.diverted_to || "the original destination"}`
            : `Route applied — ${routeOverride?.diverted_to || "new path"} toward the original destination`}
        </div>
      )}
      {reroute && (
        <div className="reroute-summary">
          <span className="reroute-caption">REROUTE OPTIONS</span>
          {alternatives.length ? (
            alternatives.map((alternative, index) => {
              const altIndex = alternative?.index ?? index + 1;
              const previewed =
                previewedAlternativeIndex != null && altIndex === previewedAlternativeIndex;
              return (
                <span
                  className={`reroute-row${previewed ? " reroute-row-previewed" : ""}`}
                  key={altIndex}
                >
                  <i
                    style={{ backgroundColor: ALTERNATIVE_COLORS[index % ALTERNATIVE_COLORS.length] }}
                    aria-hidden="true"
                  />
                  <b>ALT {altIndex}</b>
                  <span>
                    {formatDelta(alternative?.distance_delta_km, "km")} ·{" "}
                    {formatDelta(alternative?.duration_delta_min, "min")}
                  </span>
                </span>
              );
            })
          ) : (
            <span className="reroute-row">No alternative routes returned</span>
          )}
          {source && <span className={`freshness freshness-${source}`}>{source}</span>}
        </div>
      )}
      <div className="map-legend">
        <i style={{ backgroundColor: diversionActive ? DIVERSION_COLOR : overrideActive ? APPLIED_ROUTE_COLOR : routeColor(risk?.level) }} />
        {diversionActive
          ? "Diverted route (Plan B)"
          : overrideActive
            ? "Applied route (Re-route)"
            : "Route shown by current risk level"}
      </div>
      {(hazards.length > 0 || depotValid) && (
        <div className="map-legend map-legend-secondary">
          {depotValid && <span className="legend-key"><i className="legend-depot" aria-hidden="true">❄</i> Cold depot</span>}
          {hazards.length > 0 && <span className="legend-key"><i className="legend-hazard" aria-hidden="true">!</i> Live hazards ({hazards.length})</span>}
        </div>
      )}
    </article>
  );
}
