// In-map hazard markers: derived purely from live backend alerts and state
// — there is no external trigger. One marker per hazard class so repeated
// alerts never flood the map; the newest alert of a class wins (the alerts
// API returns newest first).
//
// Alert markers stay at their recorded incident locations. Visible beacons
// cycle on and off while an issue persists; depot arrival suppresses the
// refrigeration-failure sign.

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

/**
 * Beacon phase for one hazard sign: visible for HAZARD_VISIBLE_MS measured
 * from `firstSeenMs`, then hidden for the cooldown, then repeating for as
 * long as the issue persists. `cycleIndex` increments on every reappearance.
 */
export function hazardCycle(firstSeenMs, nowMs) {
  const elapsed = Math.max(0, Number(nowMs || 0) - Number(firstSeenMs || 0));
  const cycleMs = HAZARD_VISIBLE_MS + HAZARD_COOLDOWN_MS;
  const cycleIndex = Math.floor(elapsed / cycleMs);
  const phase = elapsed - cycleIndex * cycleMs;
  return { visible: phase < HAZARD_VISIBLE_MS, cycleIndex };
}

/**
 * Derives hazard markers from live dashboard state.
 *
 * @param {Object}   input
 * @param {Array}    input.alerts       Alert list (newest first, as served).
 * @param {Object}   input.reading      Latest reading (queue-only marker anchor).
 * @param {Object}   input.queueStatus  Queue status (signal-loss source).
 * @param {number}   [input.now]        Current epoch ms (beacon phase).
 * @param {boolean}  [input.depotReached] Truck reached its diversion depot.
 * @param {Object}   [input.firstSeen]  hazardId → first-seen epoch ms map.
 * @param {number}   [input.limit]      Maximum markers to return.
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
  firstSeen = {},
  limit = HAZARD_LIMIT,
}) {
  const markers = [];
  const seen = new Set();
  const list = Array.isArray(alerts) ? alerts : [];

  const normalizePosition = (location) => {
    if (!location || location.lat == null || location.lon == null) return null;
    const lat = Number(location.lat);
    const lon = Number(location.lon);
    return Number.isFinite(lat) && Number.isFinite(lon) ? { lat, lon } : null;
  };
  const rawPosition = normalizePosition(reading?.location);

  for (const alert of list) {
    const hazard = HAZARD_CLASSES[String(alert?.type || "")];
    if (!hazard || seen.has(hazard.id)) continue;
    // Depot rule: once the truck has reached the diversion depot the cargo
    // is safe — the refrigeration sign stays off for the rest of the journey.
    if (hazard.id === "refrigeration_failure" && depotReached) continue;
    seen.add(hazard.id);
    const position = normalizePosition(alert.incident_location);
    if (!position) continue;
    markers.push({
      id: hazard.id,
      kind: hazard.id,
      title: hazard.title,
      icon: hazard.icon,
      severity: String(alert.severity || "medium").toLowerCase(),
      timestamp: formatTimestamp(alert.timestamp),
      status: alert.acknowledged ? "ACKNOWLEDGED" : "ACTIVE",
      evidenceLines: evidenceLines(alert),
      position,
    });
  }

  // The queue-status-only marker has no incident location, so it uses the
  // latest reading location.
  const signalLoss = Boolean(queueStatus?.signal_loss_active);
  if (signalLoss && !markers.some((marker) => marker.id === "dead_zone")) {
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
      position: rawPosition,
    });
  }

  // Keep beacon timing independent of geography: alert positions always
  // come from their own incident record, and queue status uses the last
  // known truck position.
  return markers
    .filter(
      (marker) =>
        marker.position &&
        Number.isFinite(marker.position.lat) &&
        Number.isFinite(marker.position.lon),
    )
    .map((marker) => {
      const seenAt = Number.isFinite(Number(firstSeen?.[marker.id]))
        ? Number(firstSeen[marker.id])
        : Number(now);
      const { cycleIndex } = hazardCycle(seenAt, now);
      return { ...marker, cycleIndex };
    })
    .slice(0, limit);
}
