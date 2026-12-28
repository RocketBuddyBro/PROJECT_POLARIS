import { describe, expect, it } from "vitest";
import { deriveHazardMarkers } from "./hazardMarkers";

const reading = { location: { lat: 13.0, lon: 80.0 } };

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
  it("maps alert types to hazard classes anchored at the truck position", () => {
    const markers = deriveHazardMarkers({
      alerts: [makeAlert()],
      reading,
      queueStatus: null,
    });
    expect(markers).toHaveLength(1);
    const [marker] = markers;
    expect(marker.title).toBe("Refrigeration Failure");
    expect(marker.kind).toBe("refrigeration_failure");
    expect(marker.severity).toBe("high");
    expect(marker.status).toBe("ACTIVE");
    // First marker sits exactly on the last known truck position.
    expect(marker.position).toEqual({ lat: 13.0, lon: 80.0 });
    // No evidence → falls back to the alert message.
    expect(marker.evidenceLines).toEqual(["Compressor failure detected."]);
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
    });
    expect(markers).toHaveLength(1);
    expect(markers[0].severity).toBe("critical");
    expect(markers[0].evidenceLines).toEqual(["Newest failure"]);
  });

  it("marks acknowledged alerts and fans clusters out", () => {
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
    });
    expect(markers.map((marker) => marker.status)).toEqual([
      "ACTIVE",
      "ACKNOWLEDGED",
    ]);
    // Clustered markers stay clickable: distinct, deterministic positions.
    expect(markers[0].position).toEqual({ lat: 13.0, lon: 80.0 });
    expect(markers[1].position).not.toEqual(markers[0].position);
  });

  it("caps the marker count and drops markers without a position", () => {
    const alerts = [
      makeAlert({ type: "equipment_failure" }),
      makeAlert({ alert_id: "a2", type: "tamper_detected" }),
      makeAlert({ alert_id: "a3", type: "spoilage_risk" }),
    ];
    const capped = deriveHazardMarkers({ alerts, reading, limit: 2 });
    expect(capped).toHaveLength(2);

    // No reading yet → nothing to anchor to → no markers, no crash.
    expect(
      deriveHazardMarkers({ alerts, reading: null, queueStatus: null }),
    ).toEqual([]);
    // Garbage input is ignored.
    expect(
      deriveHazardMarkers({
        alerts: [null, makeAlert({ type: "unknown_type" })],
        reading,
      }),
    ).toEqual([]);
  });
});
