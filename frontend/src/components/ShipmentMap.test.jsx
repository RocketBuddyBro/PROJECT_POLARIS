import React from "react";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { ShipmentMap, formatDelta, toLatLng } from "./ShipmentMap";

vi.mock("react-leaflet", () => ({
  MapContainer: ({ children }) => <div data-testid="map">{children}</div>,
  Marker: ({ children, position }) => (
    <div data-testid="marker" data-position={JSON.stringify(position)}>{children}</div>
  ),
  // Render the converted positions so the GeoJSON -> Leaflet mapping is
  // asserted end to end, not just on the pure helper. Path options ride
  // along as data attributes (preview-overlay assertions).
  Polyline: ({ positions, pathOptions = {} }) => (
    <div
      data-testid="polyline"
      data-color={pathOptions.color}
      data-weight={pathOptions.weight}
      data-dash={pathOptions.dashArray || ""}
    >
      {JSON.stringify(positions)}
    </div>
  ),
  Popup: ({ children }) => <div>{children}</div>,
  TileLayer: ({ attribution, url, maxNativeZoom }) => (
    <div
      data-testid="tile-layer"
      data-attribution={attribution}
      data-url={url}
      data-max-native-zoom={maxNativeZoom}
    />
  ),
}));

vi.mock("leaflet", () => ({
  default: {
    divIcon: vi.fn(() => ({})),
  },
}));

const shipment = {
  shipment_id: "VAC-CHN-BLR-001",
  origin: { lat: 13.0827, lon: 80.2707, name: "Chennai" },
  destination: { lat: 12.9716, lon: 77.5946, name: "Bengaluru" },
  route: [
    { lat: 13.0827, lon: 80.2707, name: "Chennai" },
    { lat: 12.9716, lon: 77.5946, name: "Bengaluru" },
  ],
  holdover_spec: { min_temp: 2, max_temp: 8, max_excursion_time: 3600 },
};

function rerouteFixture(overrides = {}) {
  return {
    shipment_id: "VAC-CHN-BLR-001",
    origin: shipment.origin,
    destination: shipment.destination,
    current_route: {
      distance_km: 327.3,
      duration_min: 355.0,
      coordinates: [[80.2707, 13.0827], [79.0, 12.9], [77.5946, 12.9716]],
    },
    alternatives: [],
    max_alternatives_requested: 2,
    provenance: { source: "live", fetched_at: "2026-12-28T12:00:00", is_stale: false },
    ...overrides,
  };
}

describe("toLatLng (GeoJSON [lon, lat] -> Leaflet [lat, lon])", () => {
  it("swaps coordinates for well-formed pairs", () => {
    expect(toLatLng([[80.2707, 13.0827], [77.5946, 12.9716]])).toEqual([
      [13.0827, 80.2707],
      [12.9716, 77.5946],
    ]);
  });

  it("returns an empty list for missing or malformed input", () => {
    expect(toLatLng(undefined)).toEqual([]);
    expect(toLatLng("nope")).toEqual([]);
    expect(toLatLng([[80.27, 13.08], [77.59], null, [77.6, "abc"], [77.7, 12.9]])).toEqual([
      [13.08, 80.27],
      [12.9, 77.7],
    ]);
  });
});

describe("formatDelta", () => {
  it("signs and rounds deltas", () => {
    expect(formatDelta(18.8, "km")).toBe("+18.8 km");
    expect(formatDelta(-12.34, "km")).toBe("-12.3 km");
    expect(formatDelta(0, "min")).toBe("0.0 min");
    expect(formatDelta(15, "min")).toBe("+15.0 min");
  });

  it("renders missing values as placeholders", () => {
    expect(formatDelta(null, "km")).toBe("-- km");
    expect(formatDelta(undefined, "min")).toBe("-- min");
    expect(formatDelta("abc", "min")).toBe("-- min");
  });
});

describe("ShipmentMap reroute rendering", () => {
  it("offers street, satellite, and terrain tiles and remembers the selected view", async () => {
    window.localStorage.removeItem("polaris-map-view");
    const user = userEvent.setup();
    render(<ShipmentMap shipment={shipment} reading={null} risk={null} reroute={null} />);

    expect(screen.getByRole("combobox", { name: "Map view" })).toHaveValue("street");
    expect(screen.getByTestId("tile-layer")).toHaveAttribute(
      "data-url",
      "https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png",
    );

    await user.selectOptions(screen.getByRole("combobox", { name: "Map view" }), "satellite");
    expect(screen.getByTestId("tile-layer")).toHaveAttribute(
      "data-url",
      "https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}",
    );
    expect(window.localStorage.getItem("polaris-map-view")).toBe("satellite");

    await user.selectOptions(screen.getByRole("combobox", { name: "Map view" }), "terrain");
    expect(screen.getByTestId("tile-layer")).toHaveAttribute(
      "data-url",
      "https://{s}.tile.opentopomap.org/{z}/{x}/{y}.png",
    );
    expect(screen.getByTestId("tile-layer")).toHaveAttribute("data-max-native-zoom", "17");
    expect(screen.getByTestId("tile-layer").getAttribute("data-attribution")).toContain("OpenTopoMap");
  });

  it("draws current and alternative polylines with converted positions", () => {
    render(
      <ShipmentMap
        shipment={shipment}
        reading={null}
        risk={{ level: "low" }}
        reroute={rerouteFixture({
          alternatives: [
            {
              index: 1,
              distance_km: 340.0,
              duration_min: 370.0,
              coordinates: [[80.3, 13.1], [77.6, 12.98]],
              distance_delta_km: 12.7,
              duration_delta_min: 15,
            },
            {
              index: 2,
              distance_km: 355.0,
              duration_min: 390.0,
              coordinates: [[80.4, 13.2], [77.7, 12.99]],
              distance_delta_km: 27.7,
              duration_delta_min: 35,
            },
          ],
        })}
      />,
    );

    const polylines = screen
      .getAllByTestId("polyline")
      .map((node) => node.textContent);
    // Current route first (road geometry from reroute-options), then each
    // alternative — all in Leaflet [lat, lon] order.
    expect(polylines[0]).toBe(
      JSON.stringify([[13.0827, 80.2707], [12.9, 79.0], [12.9716, 77.5946]]),
    );
    expect(polylines[1]).toBe(JSON.stringify([[13.1, 80.3], [12.98, 77.6]]));
    expect(polylines[2]).toBe(JSON.stringify([[13.2, 80.4], [12.99, 77.7]]));
    expect(screen.getByText("ALT 1")).toBeInTheDocument();
    expect(screen.getByText("+12.7 km · +15.0 min")).toBeInTheDocument();
    expect(screen.getByText("+27.7 km · +35.0 min")).toBeInTheDocument();
    expect(screen.getByText("live", { exact: true })).toBeInTheDocument();
  });

  it("handles an empty alternatives list gracefully", () => {
    render(<ShipmentMap shipment={shipment} reading={null} risk={null} reroute={rerouteFixture()} />);
    expect(screen.getByTestId("map")).toBeInTheDocument();
    expect(screen.getByText("No alternative routes returned")).toBeInTheDocument();
    expect(screen.getByText("live", { exact: true })).toBeInTheDocument();
  });

  it("survives an offline fallback response", () => {
    render(
      <ShipmentMap
        shipment={shipment}
        reading={null}
        risk={null}
        reroute={rerouteFixture({
          current_route: { distance_km: 291.4, duration_min: 320.0, coordinates: [] },
          alternatives: [],
          provenance: { source: "fallback", fetched_at: null, is_stale: true, error: "OSRM unreachable" },
        })}
      />,
    );
    // Empty road geometry falls back to the shipment waypoints; the chip
    // shows the degraded provenance instead of crashing the map.
    expect(screen.getAllByTestId("polyline")).toHaveLength(1);
    expect(screen.getByText("No alternative routes returned")).toBeInTheDocument();
    expect(screen.getByText("fallback", { exact: true })).toBeInTheDocument();
  });

  it("renders without a reroute payload at all", () => {
    render(<ShipmentMap shipment={shipment} reading={null} risk={null} reroute={null} />);
    expect(screen.getAllByTestId("polyline")).toHaveLength(1);
    expect(screen.queryByText("REROUTE OPTIONS")).not.toBeInTheDocument();
  });
});

// Audit #3: the trimmed "forward of the truck" route must never collapse
// to an empty polyline — at the last vertex (arrival) or on the 2-point
// fallback past the midpoint.
describe("ShipmentMap route retention at journey end", () => {
  function solidRoutes() {
    return screen.getAllByTestId("polyline").filter((node) => node.dataset.dash === "");
  }

  it("keeps the full route drawn when the truck reaches the last vertex", () => {
    render(
      <ShipmentMap
        shipment={shipment}
        reading={{ location: { lat: 12.9716, lon: 77.5946 }, route_progress: 1 }}
        risk={{ level: "low" }}
        reroute={rerouteFixture()}
      />,
    );
    // Previously the trimmed tail was empty here and the solid route
    // vanished exactly at arrival.
    const solid = solidRoutes();
    expect(solid).toHaveLength(1);
    expect(solid[0].textContent).toBe(
      JSON.stringify([[13.0827, 80.2707], [12.9, 79.0], [12.9716, 77.5946]]),
    );
  });

  it("keeps a forward segment on 2-point geometry past the midpoint", () => {
    render(
      <ShipmentMap
        shipment={shipment}
        reading={{ location: { lat: 12.98, lon: 78.5 }, route_progress: 0.6 }}
        risk={{ level: "low" }}
        reroute={null}
      />,
    );
    // The waypoint fallback used to erase the line at the midpoint; the
    // truck → destination segment must stay visible.
    const solid = solidRoutes();
    expect(solid).toHaveLength(1);
    expect(solid[0].textContent).toBe(
      JSON.stringify([[12.98, 78.5], [12.9716, 77.5946]]),
    );
  });

  it("still trims to the forward tail mid-route on road geometry", () => {
    render(
      <ShipmentMap
        shipment={shipment}
        reading={{ location: { lat: 13.05, lon: 79.8 }, route_progress: 0.4 }}
        risk={{ level: "low" }}
        reroute={rerouteFixture()}
      />,
    );
    // Nearest vertex is the first one; the line runs truck → remaining
    // waypoints, exactly as before the retention fix.
    const solid = solidRoutes();
    expect(solid).toHaveLength(1);
    expect(solid[0].textContent).toBe(
      JSON.stringify([[13.05, 79.8], [12.9, 79.0], [12.9716, 77.5946]]),
    );
  });
});

// --- Patch #4 (hazards) + Patch #7 (Plan B diversion) -------------------

const diversionFixture = {
  shipment_id: "VAC-CHN-BLR-001",
  diverted_to: "Sriperumbudur Cold Store",
  target_type: "nearest_depot",
  distance_km: 38.7,
  duration_min: 41.2,
  // GeoJSON [lon, lat] spliced polyline from the backend.
  coordinates: [[80.2707, 13.0827], [80.1077, 13.011], [79.9448, 12.9394]],
  from_location: { lat: 13.0827, lon: 80.2707 },
  target_coords: { lat: 12.9394, lon: 79.9448 },
  coordinate_status: "approximate",
  provenance: { source: "live", fetched_at: null, is_stale: false },
  audit_entry_id: "audit-divert-1",
};

describe("ShipmentMap hazard markers (Patch #4)", () => {
  it("derives markers from live alerts with an interactive popup", () => {
    render(
      <ShipmentMap
        shipment={shipment}
        reading={{ location: { lat: 13.0, lon: 80.0 } }}
        risk={null}
        reroute={null}
        alerts={[{
          alert_id: "a1",
          type: "equipment_failure",
          severity: "critical",
          message: "Compressor failed.",
          timestamp: "2026-12-28T12:00:00Z",
          acknowledged: false,
          incident_location: { lat: 12.99, lon: 80.03 },
          evidence: null,
        }]}
      />,
    );
    expect(screen.getByText("Refrigeration Failure")).toBeInTheDocument();
    expect(screen.getByText("CRITICAL")).toBeInTheDocument();
    expect(screen.getByText("ACTIVE")).toBeInTheDocument();
    expect(screen.getByText("Compressor failed.")).toBeInTheDocument();
    // Hazard marker + truck marker.
    expect(screen.getAllByTestId("marker")).toHaveLength(2);
    expect(screen.getAllByTestId("marker")[0]).toHaveAttribute(
      "data-position",
      "[12.99,80.03]",
    );
    // Legend announces live hazards.
    expect(screen.getByText(/Live hazards \(1\)/)).toBeInTheDocument();
  });

  it("surfaces the tamper HMAC/physics evidence in the popup", () => {
    render(
      <ShipmentMap
        shipment={shipment}
        reading={{ location: { lat: 13.0, lon: 80.0 } }}
        risk={null}
        reroute={null}
        alerts={[{
          alert_id: "a2",
          type: "tamper_detected",
          severity: "critical",
          message: "Reported telemetry contradicts the expected physics state (valid signature — physically inconsistent).",
          timestamp: "2026-12-28T12:00:00Z",
          acknowledged: true,
          incident_location: { lat: 12.99, lon: 80.03 },
          evidence: {
            hmac_valid: true,
            trust_score: 32,
            anomalies: [{
              type: "physics_contradiction",
              description: "measured 4.0°C vs predicted 9.5°C",
            }],
          },
        }]}
      />,
    );
    expect(screen.getByText("Sensor Tamper Caught")).toBeInTheDocument();
    expect(screen.getByText(/HMAC valid/)).toBeInTheDocument();
    expect(screen.getByText("measured 4.0°C vs predicted 9.5°C")).toBeInTheDocument();
    expect(screen.getByText("ACKNOWLEDGED")).toBeInTheDocument();
  });

  it("adds a dead-zone marker while signal loss is active", () => {
    render(
      <ShipmentMap
        shipment={shipment}
        reading={{ location: { lat: 13.0, lon: 80.0 } }}
        risk={null}
        reroute={null}
        alerts={[]}
        queueStatus={{ signal_loss_active: true, queued_count: 3 }}
      />,
    );
    expect(screen.getByText("Dead Zone / Offline Queue")).toBeInTheDocument();
    expect(screen.getByText(/3 readings buffered offline/)).toBeInTheDocument();
  });

  it("hides the refrigeration sign once the truck reached the depot", () => {
    render(
      <ShipmentMap
        shipment={shipment}
        reading={{ location: { lat: 13.0, lon: 80.0 } }}
        risk={null}
        reroute={null}
        alerts={[{
          alert_id: "a3",
          type: "equipment_failure",
          severity: "critical",
          message: "Compressor failed.",
          timestamp: "2026-12-28T12:00:00Z",
          acknowledged: false,
          incident_location: { lat: 13.01, lon: 80.02 },
          evidence: null,
        }]}
        depotReached
      />,
    );
    // Cargo is safe at the depot: the sign and its legend line are gone,
    // and only the truck marker remains.
    expect(screen.queryByText("Refrigeration Failure")).not.toBeInTheDocument();
    expect(screen.queryByText(/Live hazards/)).not.toBeInTheDocument();
    expect(screen.getAllByTestId("marker")).toHaveLength(1);
  });
});

describe("ShipmentMap Plan B diversion (Patch #7)", () => {
  it("overrides the drawn route with the diverted polyline", () => {
    render(
      <ShipmentMap
        shipment={shipment}
        reading={null}
        risk={{ level: "high" }}
        reroute={rerouteFixture({
          alternatives: [{
            index: 1,
            distance_km: 340.0,
            duration_min: 370.0,
            coordinates: [[80.3, 13.1], [77.6, 12.98]],
            distance_delta_km: 12.7,
            duration_delta_min: 15,
          }],
        })}
        diversion={diversionFixture}
      />,
    );
    // Only the diverted polyline is drawn on the map (alternatives are
    // suppressed while a diversion is active)...
    const polylines = screen
      .getAllByTestId("polyline")
      .map((node) => node.textContent);
    expect(polylines).toHaveLength(1);
    expect(polylines[0]).toBe(
      JSON.stringify([[13.0827, 80.2707], [13.011, 80.1077], [12.9394, 79.9448]]),
    );
    // ...but the reroute summary still reports the evaluated options.
    expect(screen.getByText("ALT 1")).toBeInTheDocument();
    expect(screen.getByText("Diverted route (Plan B)")).toBeInTheDocument();
  });

  it("renders the cold depot marker, badge, and diversion notice", () => {
    render(
      <ShipmentMap
        shipment={shipment}
        reading={null}
        risk={null}
        reroute={rerouteFixture()}
        diversion={diversionFixture}
      />,
    );
    expect(screen.getByText("COLD DEPOT")).toBeInTheDocument();
    expect(screen.getByText("Sriperumbudur Cold Store")).toBeInTheDocument();
    expect(screen.getByText("38.7 km from truck")).toBeInTheDocument();
    expect(screen.getByText("APPROXIMATE")).toBeInTheDocument();
    expect(
      screen.getByText(/Plan B active — diverting to Sriperumbudur Cold Store \(38\.7 km\)/),
    ).toBeInTheDocument();
    expect(screen.getByText(/Cold depot/)).toBeInTheDocument();
  });

  it("shows a VERIFIED badge for verified depots", () => {
    render(
      <ShipmentMap
        shipment={shipment}
        reading={null}
        risk={null}
        reroute={null}
        diversion={{ ...diversionFixture, coordinate_status: "verified" }}
      />,
    );
    expect(screen.getByText("VERIFIED")).toBeInTheDocument();
  });

  it("ignores a diversion without usable geometry", () => {
    render(
      <ShipmentMap
        shipment={shipment}
        reading={null}
        risk={null}
        reroute={rerouteFixture()}
        diversion={{ ...diversionFixture, coordinates: [] }}
      />,
    );
    // Falls back to the reroute-options route; no notice, no depot marker.
    expect(screen.getAllByTestId("polyline")).toHaveLength(1);
    expect(screen.queryByText(/Plan B active/)).not.toBeInTheDocument();
    expect(screen.queryByText("COLD DEPOT")).not.toBeInTheDocument();
  });
});

// --- Patch #7 extension: Re-route preview + applied/restore override -----

const routeAlternativesFixture = [
  {
    index: 1,
    distance_km: 340.0,
    duration_min: 370.0,
    coordinates: [[80.3, 13.1], [77.6, 12.98]],
    distance_delta_km: 12.7,
    duration_delta_min: 15,
  },
  {
    index: 2,
    distance_km: 355.0,
    duration_min: 390.0,
    coordinates: [[80.4, 13.2], [77.7, 12.99]],
    distance_delta_km: 27.7,
    duration_delta_min: 35,
  },
];

const appliedRouteFixture = {
  shipment_id: "VAC-CHN-BLR-001",
  diverted_to: "Bengaluru Cold Depot",
  target_type: "alternative_route",
  route_index: 1,
  distance_km: 330.2,
  duration_min: 360.0,
  // GeoJSON [lon, lat] spliced polyline from the backend.
  coordinates: [[80.2707, 13.0827], [78.4, 13.02], [77.5946, 12.9716]],
  from_location: { lat: 13.0827, lon: 80.2707 },
  target_coords: { lat: 12.9716, lon: 77.5946 },
  coordinate_status: "verified",
  provenance: { source: "live", fetched_at: null, is_stale: false },
  audit_entry_id: "audit-route-1",
};

describe("ShipmentMap Re-route preview (Patch #7 extension)", () => {
  function renderMap(previewedAlternativeIndex) {
    return render(
      <ShipmentMap
        shipment={shipment}
        reading={null}
        risk={{ level: "low" }}
        reroute={rerouteFixture({ alternatives: routeAlternativesFixture })}
        previewedAlternativeIndex={previewedAlternativeIndex}
      />,
    );
  }

  it("draws a solid highlight over the previewed alternative", () => {
    renderMap(1);
    const lines = screen.getAllByTestId("polyline");
    // Current route + alt 1 dashed + alt 1 preview overlay + alt 2 dashed.
    expect(lines).toHaveLength(4);
    const overlay = lines.filter(
      (node) => node.getAttribute("data-weight") === "7",
    );
    expect(overlay).toHaveLength(1);
    expect(overlay[0].textContent).toBe(
      JSON.stringify([[13.1, 80.3], [12.98, 77.6]]),
    );
    // The matching summary row is flagged for the stepper sync.
    const previewedRow = document.querySelector(".reroute-row-previewed");
    expect(previewedRow).toBeInTheDocument();
    expect(previewedRow).toHaveTextContent("ALT 1");
  });

  it("moves the highlight as the selection cycles", () => {
    const { rerender } = renderMap(1);
    rerender(
      <ShipmentMap
        shipment={shipment}
        reading={null}
        risk={{ level: "low" }}
        reroute={rerouteFixture({ alternatives: routeAlternativesFixture })}
        previewedAlternativeIndex={2}
      />,
    );
    const overlay = screen
      .getAllByTestId("polyline")
      .filter((node) => node.getAttribute("data-weight") === "7");
    expect(overlay).toHaveLength(1);
    expect(overlay[0].textContent).toBe(
      JSON.stringify([[13.2, 80.4], [12.99, 77.7]]),
    );
    expect(document.querySelector(".reroute-row-previewed")).toHaveTextContent("ALT 2");
  });

  it("draws no highlight when nothing is previewed", () => {
    renderMap(null);
    const lines = screen.getAllByTestId("polyline");
    expect(lines).toHaveLength(3);
    expect(
      lines.filter((node) => node.getAttribute("data-weight") === "7"),
    ).toHaveLength(0);
    expect(document.querySelector(".reroute-row-previewed")).toBeNull();
  });
});

describe("ShipmentMap applied route override (Patch #7 extension)", () => {
  it("draws the applied road as the current route with a success notice", () => {
    render(
      <ShipmentMap
        shipment={shipment}
        reading={null}
        risk={{ level: "low" }}
        reroute={rerouteFixture()}
        routeOverride={appliedRouteFixture}
      />,
    );
    const lines = screen.getAllByTestId("polyline");
    expect(lines).toHaveLength(1);
    expect(lines[0].textContent).toBe(
      JSON.stringify([[13.0827, 80.2707], [13.02, 78.4], [12.9716, 77.5946]]),
    );
    expect(lines[0].getAttribute("data-color")).toBe("#4d9fff");
    expect(
      screen.getByText(
        /Route applied — Bengaluru Cold Depot toward the original destination/,
      ),
    ).toBeInTheDocument();
    expect(screen.getByText("Applied route (Re-route)")).toBeInTheDocument();
  });

  it("announces a restored route differently", () => {
    render(
      <ShipmentMap
        shipment={shipment}
        reading={null}
        risk={{ level: "low" }}
        reroute={rerouteFixture()}
        routeOverride={{
          ...appliedRouteFixture,
          target_type: "restore_original",
        }}
      />,
    );
    expect(
      screen.getByText(/Route restored — heading back to Bengaluru Cold Depot/),
    ).toBeInTheDocument();
    expect(screen.queryByText(/Route applied/)).not.toBeInTheDocument();
  });

  it("keeps an active depot diversion authoritative over the override", () => {
    render(
      <ShipmentMap
        shipment={shipment}
        reading={null}
        risk={null}
        reroute={rerouteFixture()}
        diversion={diversionFixture}
        routeOverride={appliedRouteFixture}
      />,
    );
    // The cyan diversion line wins the precedence slot...
    expect(
      screen.getAllByTestId("polyline")[0].getAttribute("data-color"),
    ).toBe("#22d3ee");
    expect(screen.getByText(/Plan B active/)).toBeInTheDocument();
    // ...and the applied-route notice stays hidden.
    expect(screen.queryByText(/Route applied/)).not.toBeInTheDocument();
  });

  it("ignores an override without usable geometry", () => {
    render(
      <ShipmentMap
        shipment={shipment}
        reading={null}
        risk={null}
        reroute={rerouteFixture()}
        routeOverride={{ ...appliedRouteFixture, coordinates: [] }}
      />,
    );
    expect(screen.getAllByTestId("polyline")).toHaveLength(1);
    expect(screen.queryByText(/Route applied/)).not.toBeInTheDocument();
  });
});
