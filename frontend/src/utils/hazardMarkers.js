// In-map hazard markers: derived purely from live backend alerts and state
// — there is no external trigger. One marker per hazard class so repeated
// alerts never flood the map; the newest alert of a class wins (the alerts
// API returns newest first).
//
// Positioning (fix: signs must not travel with the truck). Each visible
// cycle drops the sign at a deterministic-random point on the drawn route
// (or jittered near the last known position when no route geometry
// exists), holds it for HAZARD_VISIBLE_MS, hides it for a
// HAZARD_COOLDOWN_MS cooldown and — while the underlying issue still
// persists — reappears at a fresh random spot. The refrigeration-failure
// sign is suppressed once the truck has reached its diversion depot: the
// cargo is safe there, so it stays off for the rest of the journey.

const HAZARD_CLASSES = {
  equipment_failure: {
    id: "refrigeration_failure",
    title: "Refrigeration Failure",
    icon: "❄",
  },
  tamper_detected: {
    id: "sensor_tamper",
    title: "Sensor Tamper Caught",
    icon: "⚠",
  },
  spoilage_risk: {
    id: "thermal_risk",
    title: "Thermal Risk",
    icon: "🌡",
  },
  offline: {
    id: "dead_zone",
    title: "Dead Zone / Offline Queue",
    icon: "⛔",
  },
};

const HAZARD_LIMIT = 6;

// Beacon cadence: the sign shows for 5 s, then a 5 s cooldown before it can
// reappear while the issue persists.
export const HAZARD_VISIBLE_MS = 5000;
export const HAZARD_COOLDOWN_MS = 5000;

function formatTimestamp(value) {
  if (!value) return "";
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? String(value) : date.toLocaleTimeString();
}

// Short, human-readable evidence lines for the popup (max three).
function evidenceLines(alert) {
  const evidence = alert?.evidence || {};
  const type = String(alert?.type || "");
  const lines = [];

  if (type === "tamper_detected") {
    // The trust firewall's story, in miniature: a valid signature over a
    // physically impossible reading is the fraud signal.
    if (evidence.hmac_valid === true) {
      lines.push("HMAC valid — signature intact, reading physically contradicted");
    } else if (evidence.hmac_valid === false) {
      lines.push("HMAC invalid — signature mismatch");
    }
    const contradiction = (evidence.anomalies || []).find(
      (item) => item && /physics/i.test(String(item.type || "")),
    );
    if (contradiction?.description) lines.push(contradiction.description);
    if (evidence.trust_score !== undefined && evidence.trust_score !== null) {
      lines.push(`Trust score ${evidence.trust_score}`);
    }
  } else if (type === "equipment_failure") {
    if (evidence.alert_type) {
      lines.push(String(evidence.alert_type).replaceAll("_", " "));
    }
    const inner = evidence.evidence;
    if (inner && typeof inner === "object" && !Array.isArray(inner)) {
      for (const [key, value] of Object.entries(inner)) {
        if (lines.length >= 3) break;
        if (typeof value === "number" || typeof value === "string") {
          lines.push(`${key.replaceAll("_", " ")}: ${value}`);
        }
      }
    } else if (typeof inner === "string" && inner) {
      lines.push(inner);
    }
  } else if (type === "spoilage_risk") {
    if (evidence.temperature !== undefined && evidence.safe_min !== undefined) {
      lines.push(
        `Temp ${evidence.temperature}°C vs safe ${evidence.safe_min}–${evidence.safe_max}°C`,
      );
    }
    if (evidence.spoilage?.reason) lines.push(evidence.spoilage.reason);
  }

  if (!lines.length && alert?.message) lines.push(alert.message);
  return lines.slice(0, 3);
}

// Deterministic per-cycle RNG (mulberry32 over an FNV-1a seed) so a sign's
// position is stable within its visible window and re-randomised on every
// reappearance — random to the eye, reproducible in tests.
function hashSeed(text) {
  let hash = 2166136261;
  for (let index = 0; index < text.length; index += 1) {
    hash ^= text.charCodeAt(index);
    hash = Math.imul(hash, 16777619);
  }
  return hash >>> 0;
}

function mulberry32(seed) {
  let a = seed >>> 0;
  return function next() {
    a += 0x6d2b79f5;
    let t = a;
    t = Math.imul(t ^ (t >>> 15), t | 1);
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

/**
 * Beacon phase for one hazard sign: visible for HAZARD_VISIBLE_MS measured
 * from `firstSeenMs`, then hidden for the cooldown, then repeating for as
 * long as the issue persists. `cycleIndex` increments on every reappearance
 * and seeds that cycle's random position.
 */
export function hazardCycle(firstSeenMs, nowMs) {
  const elapsed = Math.max(0, Number(nowMs || 0) - Number(firstSeenMs || 0));
  const cycleMs = HAZARD_VISIBLE_MS + HAZARD_COOLDOWN_MS;
  const cycleIndex = Math.floor(elapsed / cycleMs);
  const phase = elapsed - cycleIndex * cycleMs;
  return { visible: phase < HAZARD_VISIBLE_MS, cycleIndex };
}

// Random point on the drawn route polyline ([[lat, lon], ...]) for one
// hazard cycle; null when the route is missing or degenerate.
function randomRoutePoint(hazardId, cycleIndex, routePositions) {
  if (!Array.isArray(routePositions) || routePositions.length < 2) return null;
  const next = mulberry32(hashSeed(`${hazardId}:${cycleIndex}:route`));
  const segments = [];
  let total = 0;
  for (let index = 0; index < routePositions.length - 1; index += 1) {
    const [lat1, lon1] = routePositions[index];
    const [lat2, lon2] = routePositions[index + 1];
    const length = Math.hypot(lat2 - lat1, lon2 - lon1);
    if (Number.isFinite(length) && length > 0) {
      segments.push({ start: total, length, index });
      total += length;
    }
  }
  if (total <= 0) return null;
  const target = next() * total;
  for (const segment of segments) {
    if (target <= segment.start + segment.length) {
      const fraction = (target - segment.start) / segment.length;
      const [lat1, lon1] = routePositions[segment.index];
      const [lat2, lon2] = routePositions[segment.index + 1];
      return {
        lat: lat1 + (lat2 - lat1) * fraction,
        lon: lon1 + (lon2 - lon1) * fraction,
      };
    }
  }
  return null;
}

// Fallback when no route geometry is known: a seeded jitter around the last
// known position (fixed for the cycle — it does not follow the truck).
function jitterAround(anchor, hazardId, cycleIndex, spread = 0.12) {
  const next = mulberry32(hashSeed(`${hazardId}:${cycleIndex}:jitter`));
  return {
    lat: anchor.lat + (next() - 0.5) * 2 * spread,
    lon: anchor.lon + (next() - 0.5) * 2 * spread,
  };
}

/**
 * Derives hazard markers from live dashboard state.
 *
 * @param {Object}   input
 * @param {Array}    input.alerts          Alert list (newest first, as served).
 * @param {Object}   input.reading         Latest sensor reading (fallback anchor).
 * @param {Object}   input.queueStatus     Queue status (signal-loss source).
 * @param {number}   [input.now]           Current epoch ms (beacon phase).
 * @param {boolean}  [input.depotReached]  Truck reached its diversion depot.
 * @param {Array}    [input.routePositions] Drawn route as [[lat, lon], ...].
 * @param {Object}   [input.firstSeen]     hazardId → first-seen epoch ms map.
 * @param {number}   [input.limit]         Maximum markers to return.
 * @returns {Array} Markers: { id, kind, title, icon, severity, timestamp,
 *   status: "ACTIVE"|"ACKNOWLEDGED", evidenceLines, cycleIndex,
 *   position: {lat, lon} }.
 */
export function deriveHazardMarkers({
  alerts,
  reading,
  queueStatus,
  now = Date.now(),
  depotReached = false,
  routePositions = null,
  firstSeen = {},
  limit = HAZARD_LIMIT,
}) {
  const markers = [];
  const seen = new Set();
  const list = Array.isArray(alerts) ? alerts : [];

  const anchor = reading?.location
    ? { lat: Number(reading.location.lat), lon: Number(reading.location.lon) }
    : null;

  for (const alert of list) {
    const hazard = HAZARD_CLASSES[String(alert?.type || "")];
    if (!hazard || seen.has(hazard.id)) continue;
    // Depot rule: once the truck has reached the diversion depot the cargo
    // is safe — the refrigeration sign stays off for the rest of the journey.
    if (hazard.id === "refrigeration_failure" && depotReached) continue;
    seen.add(hazard.id);
    markers.push({
      id: hazard.id,
      kind: hazard.id,
      title: hazard.title,
      icon: hazard.icon,
      severity: String(alert.severity || "medium").toLowerCase(),
      timestamp: formatTimestamp(alert.timestamp),
      status: alert.acknowledged ? "ACKNOWLEDGED" : "ACTIVE",
      evidenceLines: evidenceLines(alert),
    });
  }

  // Signal loss: the live queue status is the source of truth; an offline
  // alert covers the case where queue status has not loaded yet.
  const signalLoss =
    Boolean(queueStatus?.signal_loss_active) ||
    list.some((alert) => String(alert?.type || "") === "offline");
  if (signalLoss && !seen.has("dead_zone")) {
    const queued = Number(queueStatus?.queued_count) || 0;
    markers.push({
      id: "dead_zone",
      kind: "dead_zone",
      title: HAZARD_CLASSES.offline.title,
      icon: HAZARD_CLASSES.offline.icon,
      severity: "medium",
      timestamp: "",
      status: "ACTIVE",
      evidenceLines: queued
        ? [
            `${queued} reading${queued === 1 ? "" : "s"} buffered offline — replay on reconnect`,
          ]
        : ["Connectivity lost — readings buffer offline until reconnect"],
    });
  }

  // Place each sign at its cycle-random spot; drop markers that cannot be
  // placed at all (no route geometry and no known position yet).
  return markers
    .map((marker) => {
      const seenAt = Number.isFinite(Number(firstSeen?.[marker.id]))
        ? Number(firstSeen[marker.id])
        : Number(now);
      const { cycleIndex } = hazardCycle(seenAt, now);
      const position =
        randomRoutePoint(marker.id, cycleIndex, routePositions) ||
        (anchor ? jitterAround(anchor, marker.id, cycleIndex) : null);
      return position ? { ...marker, cycleIndex, position } : null;
    })
    .filter(Boolean)
    .slice(0, limit);
}