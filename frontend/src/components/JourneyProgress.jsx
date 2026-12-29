import React from "react";

function distanceKm(a, b) {
  const radians = (degrees) => (degrees * Math.PI) / 180;
  const dLat = radians(b.lat - a.lat);
  const dLon = radians(b.lon - a.lon);
  const lat1 = radians(a.lat);
  const lat2 = radians(b.lat);
  const value = Math.sin(dLat / 2) ** 2 + Math.cos(lat1) * Math.cos(lat2) * Math.sin(dLon / 2) ** 2;
  return 6371 * 2 * Math.atan2(Math.sqrt(value), Math.sqrt(1 - value));
}

function readRoute(points, coordinates) {
  if (Array.isArray(coordinates) && coordinates.length > 1) {
    return coordinates
      .filter((point) => Array.isArray(point) && Number.isFinite(Number(point[0])) && Number.isFinite(Number(point[1])))
      .map(([lon, lat]) => ({ lat: Number(lat), lon: Number(lon) }));
  }
  return (points || []).filter((point) => Number.isFinite(Number(point?.lat)) && Number.isFinite(Number(point?.lon)));
}

function routeProgress(route, location) {
  if (route.length < 2 || !location) return null;
  const legs = route.slice(1).map((point, index) => distanceKm(route[index], point));
  const total = legs.reduce((sum, leg) => sum + leg, 0);
  if (!total) return null;
  let travelled = 0;
  let closestAlong = 0;
  let closestDistance = Infinity;
  for (let index = 1; index < route.length; index += 1) {
    const a = route[index - 1];
    const b = route[index];
    const leg = legs[index - 1];
    const denominator = (b.lat - a.lat) ** 2 + (b.lon - a.lon) ** 2;
    const fraction = denominator
      ? Math.max(0, Math.min(1, ((location.lat - a.lat) * (b.lat - a.lat) + (location.lon - a.lon) * (b.lon - a.lon)) / denominator))
      : 0;
    const nearest = { lat: a.lat + fraction * (b.lat - a.lat), lon: a.lon + fraction * (b.lon - a.lon) };
    const distance = distanceKm(location, nearest);
    if (distance < closestDistance) {
      closestDistance = distance;
      closestAlong = travelled + fraction * leg;
    }
    travelled += leg;
  }
  return { total, travelled: Math.max(0, Math.min(total, closestAlong)) };
}

export function JourneyProgress({ shipment, reading, reroute, diversion, routeOverride }) {
  const route = diversion?.coordinates?.length > 1
    ? readRoute([], diversion.coordinates)
    : routeOverride?.coordinates?.length > 1
      ? readRoute([], routeOverride.coordinates)
      : reroute?.current_route?.coordinates?.length > 1
        ? readRoute([], reroute.current_route.coordinates)
        : readRoute(shipment?.route?.length ? shipment.route : [shipment?.origin, shipment?.destination], null);
  const result = routeProgress(route, reading?.location);
<<<<<<< HEAD
  const diversionStart = diversion?.from_location
    ? routeProgress(route, diversion.from_location)
    : null;
  const complete = Number(reading?.route_progress) >= 1;
  const total = Number(diversion?.distance_km) > 0 ? Number(diversion.distance_km) : result?.total || 0;
  const routeTravelled = result?.travelled || 0;
  const travelled = complete
    ? total
    : diversion
      ? Math.max(0, routeTravelled - (diversionStart?.travelled || 0))
      : routeTravelled;
  const percent = total > 0 ? Math.max(0, Math.min(100, Math.round((travelled / total) * 100))) : 0;
=======
  const rawProgress = Number(reading?.route_progress);
  const hasProgress = reading?.route_progress !== null && reading?.route_progress !== undefined && Number.isFinite(rawProgress);
  const complete = hasProgress && rawProgress >= 1;
  // Always compute travelled and total against the same single active polyline
  // so mid-route diversions never inflate progress (diversion.distance_km is
  // only the remaining leg, whereas diversion.coordinates is origin->truck->depot).
  const total = result?.total || (Number(diversion?.distance_km) > 0 ? Number(diversion.distance_km) : 0);
  const travelled = complete
    ? total
    : result
      ? result.travelled
      : hasProgress && total > 0
        ? Math.max(0, Math.min(total, rawProgress * total))
        : 0;
  const percent = complete
    ? 100
    : hasProgress && rawProgress >= 0 && rawProgress <= 1
      ? Math.round(rawProgress * 100)
      : total > 0
        ? Math.max(0, Math.min(100, Math.round((travelled / total) * 100)))
        : 0;
>>>>>>> eec65343c2de99d5ce4377f715f2ae043d42c290fd53349d919fb3e92cbbe791

  return (
    <section className="journey-progress panel" aria-label="Journey progress">
      <div className="journey-progress-heading"><div><p className="eyebrow">LIVE ROUTE</p><h2>Journey progress</h2></div><strong>{percent}%</strong></div>
      <progress className="journey-progress-bar" aria-label="Distance travelled" value={percent} max="100" />
      <div className="journey-distance"><span>{travelled.toFixed(1)} km travelled</span><span>{total.toFixed(1)} km total</span></div>
      <div className="journey-locations"><span>{shipment?.origin?.name || "Origin"}</span><span>{diversion?.diverted_to || shipment?.destination?.name || "Destination"}</span></div>
    </section>
  );
}
