import React from "react";
import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { ShipmentMap, formatDelta, toLatLng } from "./ShipmentMap";

vi.mock("react-leaflet", () => ({
  MapContainer: ({ children }) => <div data-testid="map">{children}</div>,
  Marker: ({ children }) => <div data-testid="marker">{children}</div>,
  // Render the converted positions so the GeoJSON -> Leaflet mapping is
  // asserted end to end, not just on the pure helper.
  Polyline: ({ positions }) => <div data-testid="polyline">{JSON.stringify(positions)}</div>,
  Popup: ({ children }) => <div>{children}</div>,
  TileLayer: () => null,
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
