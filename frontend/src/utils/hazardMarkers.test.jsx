import { describe, expect, it } from "vitest";
import {
  deriveHazardMarkers,
  hazardCycle,
  HAZARD_COOLDOWN_MS,
  HAZARD_VISIBLE_MS,
} from "./hazardMarkers";

const reading = { location: { lat: 13.0, lon: 80.0 } };
const T0 = 1_000_000;
// A stable drawn-route fixture: [[lat, lon], ...].
const route = [
  [13.0, 80.0],
  [13.5, 80.5],
  [14.0, 81.0],
];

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
    ...overrides,
  };
}

describe("deriveHazardMarkers", () => {
  it("maps alert types to hazard classes with evidence fallback", () => {
    const markers = deriveHazardMarkers({
      alerts: [makeAlert()],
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
    // No evidence → falls back to the alert message.
    expect(marker.evidenceLines).toEqual(["Compressor failure detected."]);
  });

  it("places signs at a random spot on the drawn route, not on the truck", () => {
    // Truck sits far from the route corridor so an on-route placement can
    // never coincide with the truck anchor.
    const farReading = { location: { lat: 12.0, lon: 79.0 } };
    const [marker] = deriveHazardMarkers({
      alerts: [makeAlert()],
      reading: farReading,
      queueStatus: null,
      now: T0,
      routePositions: route,
    });
    expect(marker.position.lat).toBeGreaterThanOrEqual(13.0);
    expect(marker.position.lat).toBeLessThanOrEqual(14.0);
    expect(marker.position.lon).toBeGreaterThanOrEqual(80.0);
    expect(marker.position.lon).toBeLessThanOrEqual(81.0);
    expect(marker.position.lat).not.toBe(12.0);
  });

  it("is deterministic within a cycle and re-randomises on reappearance", () => {
    const firstSeen = { refrigeration_failure: T0 };
    const derive = (now) =>
      deriveHazardMarkers({
        alerts: [makeAlert()],
        reading,
        queueStatus: null,
        now,
        routePositions: route,
        firstSeen,
      });
    const atStart = derive(T0);
    expect(atStart[0].cycleIndex).toBe(0);
    // Same cycle → same stable position (the sign does not drift).
    expect(derive(T0 + 3000)[0].position).toEqual(atStart[0].position);
    // After the cooldown the sign reappears in a new cycle at a fresh spot.
    const later = derive(T0 + HAZARD_VISIBLE_MS + HAZARD_COOLDOWN_MS);
    expect(later[0].cycleIndex).toBe(1);
    expect(later[0].position).not.toEqual(atStart[0].position);
  });

  it("jitters near the last known position when no route geometry exists", () => {
    const [marker] = deriveHazardMarkers({
      alerts: [makeAlert()],
      reading,
      queueStatus: null,
      now: T0,
    });
    expect(Math.abs(marker.position.lat - 13.0)).toBeLessThanOrEqual(0.12);
    expect(Math.abs(marker.position.lon - 80.0)).toBeLessThanOrEqual(0.12);
    // The jitter is seeded: stable across calls with identical inputs.
    const again = deriveHazardMarkers({
      alerts: [makeAlert()],
      reading,
      queueStatus: null,
      now: T0,
    });
    expect(again[0].position).toEqual(marker.position);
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

  it("marks acknowledged alerts and separates clustered signs", () => {
    const markers = deriveHazardMarkers({
      alerts: [
        makeAlert({ type: "equipment_failure" }),
        makeAlert({
          alert_id: "alert-2",
          type: "tamper_detected",
          acknowledged: true,
        }),
      ],
      reading,
      now: T0,
      routePositions: route,
    });
    expect(markers.map((marker) => marker.status)).toEqual([
      "ACTIVE",
      "ACKNOWLEDGED",
    ]);
    // Distinct signs never share one spot.
    expect(markers[1].position).not.toEqual(markers[0].position);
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

    // No reading and no route → nothing to place → no markers, no crash.
    expect(
      deriveHazardMarkers({
        alerts,
        reading: null,
        queueStatus: null,
        now: T0,
      }),
    ).toEqual([]);
    // A known route alone is enough to place signs, truck position or not.
    const placed = deriveHazardMarkers({
      alerts: [makeAlert()],
      reading: null,
      queueStatus: null,
      now: T0,
      routePositions: route,
    });
    expect(placed).toHaveLength(1);
    expect(placed[0].position.lat).toBeGreaterThanOrEqual(13.0);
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