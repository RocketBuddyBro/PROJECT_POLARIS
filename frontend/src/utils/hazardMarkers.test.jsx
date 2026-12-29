import { describe, expect, it } from "vitest";
import {
  deriveHazardMarkers,
  hazardCycle,
  HAZARD_COOLDOWN_MS,
  HAZARD_VISIBLE_MS,
} from "./hazardMarkers";

const reading = { location: { lat: 13.0, lon: 80.0 } };
const T0 = 1_000_000;

function makeAlert(overrides = {}) {
  return {
    alert_id: "alert-1",
    shipment_id: "S1",
    type: "equipment_failure",
    severity: "high",
    message: "Compressor failure detected.",
    timestamp: "2026-12-28T12:00:00Z",
    acknowledged: false,
    evidence: null,
    incident_location: reading.location,
    ...overrides,
  };
}

describe("deriveHazardMarkers", () => {
  it("uses an alert's incident location for its marker", () => {
    const incidentLocation = { lat: 12.98, lon: 80.04 };
    const markers = deriveHazardMarkers({
      alerts: [makeAlert({ incident_location: incidentLocation })],
      reading,
      queueStatus: null,
      now: T0,
    });
    expect(markers).toHaveLength(1);
    const [marker] = markers;
    expect(marker.title).toBe("Refrigeration Failure");
    expect(marker.kind).toBe("refrigeration_failure");
    expect(marker.severity).toBe("high");
    expect(marker.status).toBe("ACTIVE");
    expect(marker.position).toEqual(incidentLocation);
    // No evidence → falls back to the alert message.
    expect(marker.evidenceLines).toEqual(["Compressor failure detected."]);
  });

  it("keeps an alert at its incident location across beacon cycles", () => {
    const firstSeen = { refrigeration_failure: T0 };
    const incidentLocation = { lat: 12.98, lon: 80.04 };
    const derive = (now) =>
      deriveHazardMarkers({
        alerts: [makeAlert({ incident_location: incidentLocation })],
        reading,
        queueStatus: null,
        now,
        firstSeen,
      });
    const atStart = derive(T0);
    expect(atStart[0].cycleIndex).toBe(0);
    expect(atStart[0].position).toEqual(incidentLocation);
    const later = derive(T0 + HAZARD_VISIBLE_MS + HAZARD_COOLDOWN_MS);
    expect(later[0].cycleIndex).toBe(1);
    expect(later[0].position).toEqual(incidentLocation);
  });

  it("suppresses the refrigeration sign once the truck reached the depot", () => {
    const markers = deriveHazardMarkers({
      alerts: [
        makeAlert(),
        makeAlert({ alert_id: "a2", type: "tamper_detected" }),
      ],
      reading,
      queueStatus: null,
      now: T0,
      depotReached: true,
    });
    // Cargo is safe at the depot: only the unrelated hazard remains.
    expect(markers.map((marker) => marker.kind)).toEqual(["sensor_tamper"]);
    // Without the depot rule the refrigeration sign is present.
    const baseline = deriveHazardMarkers({
      alerts: [
        makeAlert(),
        makeAlert({ alert_id: "a2", type: "tamper_detected" }),
      ],
      reading,
      queueStatus: null,
      now: T0,
    });
    expect(baseline.map((marker) => marker.kind)).toEqual([
      "refrigeration_failure",
      "sensor_tamper",
    ]);
  });

  it("covers tamper, spoilage, and dead-zone hazards", () => {
    const markers = deriveHazardMarkers({
      alerts: [
        makeAlert({
          type: "spoilage_risk",
          severity: "critical",
          evidence: {
            temperature: 9.4,
            safe_min: 2,
            safe_max: 8,
            spoilage: { reason: "Holdover time exhausted." },
          },
        }),
        makeAlert({ type: "offline", severity: "medium" }),
      ],
      reading,
      queueStatus: { signal_loss_active: false, queued_count: 0 },
      now: T0,
    });
    const kinds = markers.map((marker) => marker.kind);
    expect(kinds).toEqual(["thermal_risk", "dead_zone"]);
    const thermal = markers[0];
    expect(thermal.title).toBe("Thermal Risk");
    expect(thermal.evidenceLines).toEqual([
      "Temp 9.4°C vs safe 2–8°C",
      "Holdover time exhausted.",
    ]);
    expect(markers[1].title).toBe("Dead Zone / Offline Queue");
  });

  it("surfaces the HMAC + physics-contradiction story on tamper alerts", () => {
    const [marker] = deriveHazardMarkers({
      alerts: [
        makeAlert({
          type: "tamper_detected",
          severity: "critical",
          evidence: {
            hmac_valid: true,
            trust_score: 32,
            anomalies: [
              {
                type: "physics_contradiction",
                description: "measured 4.0°C vs predicted 9.5°C",
              },
            ],
          },
        }),
      ],
      reading,
      now: T0,
    });
    expect(marker.title).toBe("Sensor Tamper Caught");
    expect(marker.evidenceLines).toEqual([
      "HMAC valid — signature intact, reading physically contradicted",
      "measured 4.0°C vs predicted 9.5°C",
      "Trust score 32",
    ]);
  });

  it("derives the dead zone from live queue status", () => {
    const [marker] = deriveHazardMarkers({
      alerts: [],
      reading,
      queueStatus: { signal_loss_active: true, queued_count: 4 },
      now: T0,
    });
    expect(marker.kind).toBe("dead_zone");
    expect(marker.evidenceLines).toEqual([
      "4 readings buffered offline — replay on reconnect",
    ]);
    // A single queued reading reads naturally too.
    const [single] = deriveHazardMarkers({
      alerts: [],
      reading,
      queueStatus: { signal_loss_active: true, queued_count: 1 },
      now: T0,
    });
    expect(single.evidenceLines[0]).toBe(
      "1 reading buffered offline — replay on reconnect",
    );
  });

  it("deduplicates repeated alerts per hazard class (newest wins)", () => {
    const markers = deriveHazardMarkers({
      alerts: [
        makeAlert({ alert_id: "newest", severity: "critical", message: "Newest failure" }),
        makeAlert({ alert_id: "middle", severity: "high", message: "Middle failure" }),
        makeAlert({ alert_id: "oldest", severity: "low", message: "Oldest failure" }),
      ],
      reading,
      now: T0,
    });
    expect(markers).toHaveLength(1);
    expect(markers[0].severity).toBe("critical");
    expect(markers[0].evidenceLines).toEqual(["Newest failure"]);
  });

  it("preserves each marker's coordinates when alert order changes", () => {
    const alerts = [
      makeAlert({
        alert_id: "equipment",
        type: "equipment_failure",
        incident_location: { lat: 13.01, lon: 80.02 },
      }),
      makeAlert({
        alert_id: "tamper",
        type: "tamper_detected",
        acknowledged: true,
        incident_location: { lat: 12.99, lon: 79.98 },
      }),
    ];
    const positionsById = (items) =>
      Object.fromEntries(
        deriveHazardMarkers({ alerts: items, reading })
          .map((marker) => [marker.id, marker.position]),
      );

    expect(positionsById(alerts)).toEqual({
      refrigeration_failure: { lat: 13.01, lon: 80.02 },
      sensor_tamper: { lat: 12.99, lon: 79.98 },
    });
    expect(positionsById([...alerts].reverse())).toEqual(positionsById(alerts));
  });

  it("uses the last known truck location for a queue-only dead-zone marker", () => {
    const markers = deriveHazardMarkers({
      alerts: [],
      reading,
      queueStatus: { signal_loss_active: true, queued_count: 2 },
      now: T0,
    });
    expect(markers[0].position).toEqual(reading.location);
    expect(markers[0].evidenceLines).toEqual([
      "2 readings buffered offline — replay on reconnect",
    ]);
  });

  it("omits locationless historical alert markers without queue status", () => {
    expect(
      deriveHazardMarkers({
        alerts: [
          makeAlert({ type: "offline", incident_location: null }),
          makeAlert({
            alert_id: "equipment-locationless",
            type: "equipment_failure",
            incident_location: null,
          }),
        ],
        reading,
        queueStatus: null,
        now: T0,
      }),
    ).toEqual([]);
  });

  it("caps the marker count and drops markers that cannot be placed", () => {
    const alerts = [
      makeAlert({ type: "equipment_failure" }),
      makeAlert({ alert_id: "a2", type: "tamper_detected" }),
      makeAlert({ alert_id: "a3", type: "spoilage_risk" }),
    ];
    const capped = deriveHazardMarkers({
      alerts,
      reading,
      queueStatus: null,
      now: T0,
      limit: 2,
    });
    expect(capped).toHaveLength(2);

    // Incident coordinates remain authoritative when no latest reading exists.
    const withoutReading = deriveHazardMarkers({
      alerts: [makeAlert({ incident_location: { lat: 12.5, lon: 79.5 } })],
      reading: null,
      queueStatus: null,
      now: T0,
    });
    expect(withoutReading[0].position).toEqual({ lat: 12.5, lon: 79.5 });
    // Garbage input is ignored.
    expect(
      deriveHazardMarkers({
        alerts: [null, makeAlert({ type: "unknown_type" })],
        reading,
        now: T0,
      }),
    ).toEqual([]);
  });
});

describe("hazardCycle", () => {
  it("shows for the visible window, cools down, then reappears", () => {
    expect(hazardCycle(T0, T0)).toEqual({ visible: true, cycleIndex: 0 });
    expect(hazardCycle(T0, T0 + HAZARD_VISIBLE_MS - 1).visible).toBe(true);
    expect(hazardCycle(T0, T0 + HAZARD_VISIBLE_MS).visible).toBe(false);
    // Late in the cooldown window, still hidden (just before the cycle flips).
    expect(
      hazardCycle(T0, T0 + HAZARD_VISIBLE_MS + HAZARD_COOLDOWN_MS - 1).visible,
    ).toBe(false);
    const back = hazardCycle(T0, T0 + HAZARD_VISIBLE_MS + HAZARD_COOLDOWN_MS);
    expect(back.visible).toBe(true);
    expect(back.cycleIndex).toBe(1);
    // Future timestamps never run negative.
    expect(hazardCycle(T0 + 5000, T0).visible).toBe(true);
  });
});