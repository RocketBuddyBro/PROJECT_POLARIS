// In-map hazard markers (Patch #4): derived purely from live backend
// alerts and state — there is no external trigger. One marker per hazard
// class so repeated alerts never flood the map; the newest alert of a
// class wins (the alerts API returns newest first).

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

// Deterministic fan-out so clustered markers stay clickable at demo zoom
// (the map shows India-scale extents where the truck barely moves).
const FAN_OFFSETS = [
  [0, 0],
  [0.09, 0.09],
  [-0.09, 0.09],
  [0.09, -0.09],
  [-0.09, -0.09],
  [0.18, 0],
];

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
 * Derives hazard markers from live dashboard state.
 *
 * @param {Object}   input
 * @param {Array}    input.alerts       Alert list (newest first, as served).
 * @param {Object}   input.reading      Latest sensor reading (truck anchor).
 * @param {Object}   input.queueStatus  Queue status (signal-loss source).
 * @param {number}   [input.limit]      Maximum markers to return.
 * @returns {Array} Markers: { id, kind, title, icon, severity, timestamp,
 *   status: "ACTIVE"|"ACKNOWLEDGED", evidenceLines, position: {lat, lon} }.
 */
export function deriveHazardMarkers({ alerts, reading, queueStatus, limit = HAZARD_LIMIT }) {
  const markers = [];
  const seen = new Set();
  const list = Array.isArray(alerts) ? alerts : [];

  const rawPosition = reading?.location
    ? { lat: Number(reading.location.lat), lon: Number(reading.location.lon) }
    : null;

  for (const alert of list) {
    const hazard = HAZARD_CLASSES[String(alert?.type || "")];
    if (!hazard || seen.has(hazard.id)) continue;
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
      position: rawPosition,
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
      position: rawPosition,
    });
  }

  // Anchor every marker at the last known truck position (fanned out so
  // clusters stay clickable); drop markers when no position is known yet.
  return markers
    .filter(
      (marker) =>
        marker.position &&
        Number.isFinite(marker.position.lat) &&
        Number.isFinite(marker.position.lon),
    )
    .slice(0, limit)
    .map((marker, index) => {
      const [dLat, dLon] = FAN_OFFSETS[index % FAN_OFFSETS.length];
      return {
        ...marker,
        position: { lat: marker.position.lat + dLat, lon: marker.position.lon + dLon },
      };
    });
}
