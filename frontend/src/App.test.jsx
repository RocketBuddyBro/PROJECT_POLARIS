import React from "react";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import App from "./App";
import { TelemetryOverview } from "./components/TelemetryOverview";
import { TrustFirewall } from "./components/TrustFirewall";

vi.mock("react-leaflet", () => ({
  MapContainer: ({ children, className }) => (
    <div data-testid="map" className={className}>
      {children}
    </div>
  ),
  Marker: ({ children }) => <div>{children}</div>,
  Polyline: () => null,
  Popup: ({ children }) => <div>{children}</div>,
  TileLayer: () => null,
}));

vi.mock("leaflet", () => ({
  default: {
    divIcon: vi.fn(() => ({})),
  },
}));

class MockWebSocket {
  static instances = [];

  constructor(url) {
    this.url = url;
    this.onopen = null;
    this.onmessage = null;
    this.onerror = null;
    this.onclose = null;
    MockWebSocket.instances.push(this);
  }

  close() {
    this.onclose?.();
  }
}

globalThis.WebSocket = MockWebSocket;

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

function mockJsonResponse(data, status = 200) {
  return Promise.resolve({
    ok: status >= 200 && status < 300,
    status,
    json: () => Promise.resolve(data),
  });
}

const queueDefaults = {
  shipment_id: "VAC-CHN-BLR-001",
  signal_loss_active: false,
  queued_count: 0,
  oldest_queued_at: null,
  newest_queued_at: null,
  next_sequence_number: null,
  total_queued_all_shipments: 0,
};

const rerouteDefaults = {
  shipment_id: "VAC-CHN-BLR-001",
  origin: shipment.origin,
  destination: shipment.destination,
  current_route: {
    distance_km: 291.4,
    duration_min: 320.5,
    coordinates: [[80.2707, 13.0827], [77.5946, 12.9716]],
  },
  alternatives: [],
  max_alternatives_requested: 2,
  provenance: { source: "live", fetched_at: "2026-12-28T12:00:00", is_stale: false },
};

// Central fetch mock: sensible Phase 4 defaults (empty queue, live reroute
// with no alternatives, demo login + /me) with per-test overrides keyed by
// URL substring. Override values are raw JSON (wrapped in a 200 response)
// or functions returning a custom response (e.g. 401/403 errors).
function createFetchMock(overrides = {}) {
  return vi.fn((url, options = {}) => {
    for (const [marker, handler] of Object.entries(overrides)) {
      if (url.includes(marker)) {
        return typeof handler === "function" ? handler() : mockJsonResponse(handler);
      }
    }
    if (url.endsWith("/api/shipments")) return mockJsonResponse([shipment]);
    if (url.includes("/api/auth/login")) {
      return mockJsonResponse({
        access_token: "demo-access-token",
        token_type: "bearer",
        expires_in: 3600,
        user: { username: "operator", role: "operator" },
      });
    }
    if (url.includes("/api/auth/me")) {
      return mockJsonResponse({
        username: "operator",
        role: "operator",
        issuer: "polaris-demo",
        expires_at: null,
        auth_enabled: true,
      });
    }
    if (url.includes("/queue-status")) return mockJsonResponse(queueDefaults);
    if (url.includes("/reroute-options")) return mockJsonResponse(rerouteDefaults);
    if (url.includes("/acknowledge")) return mockJsonResponse({ status: "acknowledged" });
    if (url.includes("/api/alerts")) return mockJsonResponse([]);
    if (url.includes("/api/simulation/start")) return mockJsonResponse({ status: "started" });
    if (url.includes("/api/simulation/stop")) return mockJsonResponse({ status: "stopped" });
    if (url.includes("/api/simulation/scenario")) return mockJsonResponse({ status: "triggered" });
    if (url.includes("/api/audit/verify")) {
      return mockJsonResponse({ valid: true, entries_checked: 12, broken_at: null, reason: null });
    }
    if (url.includes("/api/demo/reset")) {
      return mockJsonResponse({
        status: "reset",
        shipments_seeded: 2,
        cleared: ["readings", "alerts", "audit_entries", "offline_queue", "shipments"],
        audit_entry_id: "audit-fresh-1",
      });
    }
    throw new Error(`Unexpected request: ${url} ${options.method || "GET"}`);
  });
}

describe("POLARIS dashboard", () => {
  beforeEach(() => {
    MockWebSocket.instances = [];
    window.localStorage.clear();
    // The arrival-dismissal ledger (audit #2) lives in sessionStorage;
    // clear it so tests start from a never-celebrated session.
    window.sessionStorage.clear();
    delete document.documentElement.dataset.theme;
    globalThis.fetch = createFetchMock();
  });

  it("switches themes and remembers the selection", async () => {
    const user = userEvent.setup();
    render(<App />);

    await user.click(screen.getByRole("tab", { name: "Route & environment" }));
    await screen.findByTestId("map");
    await user.selectOptions(screen.getByRole("combobox", { name: "Color theme" }), "sunset");

    expect(document.documentElement).toHaveAttribute("data-theme", "sunset");
    expect(window.localStorage.getItem("polaris-theme")).toBe("sunset");
    expect(screen.getByTestId("map")).toHaveClass("shipment-map-sunset");
  });

  it("organizes Home into tabs and mounts the map in Route & environment", async () => {
    const user = userEvent.setup();
    render(<App />);

    await screen.findByDisplayValue("VAC-CHN-BLR-001");
    expect(document.getElementById("home-panel-overview")).toBeInTheDocument();
    const header = document.querySelector(".topbar");
    const tabs = document.querySelector(".home-tabs");
    const intro = document.querySelector(".page-intro");
    expect(header.compareDocumentPosition(tabs) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    expect(tabs.compareDocumentPosition(intro) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    expect(screen.queryByTestId("map")).not.toBeInTheDocument();
    await user.selectOptions(screen.getByRole("combobox", { name: "Color theme" }), "christmas");
    expect(document.querySelectorAll(".theme-atmosphere > span")).toHaveLength(16);

    await user.click(screen.getByRole("tab", { name: "Route & environment" }));
    expect(await screen.findByTestId("map")).toBeInTheDocument();
    expect(document.querySelectorAll(".theme-atmosphere > span")).toHaveLength(0);
    await user.click(screen.getByRole("tab", { name: "Telemetry" }));
    expect(await screen.findByRole("heading", { name: "Telemetry trends" })).toBeInTheDocument();
    await user.click(screen.getByRole("tab", { name: "Assurance" }));
    expect(await screen.findByRole("heading", { name: "Operational assurance" })).toBeInTheDocument();
  });

  it("styles the awaiting telemetry state as a neutral themed status", () => {
    render(<TelemetryOverview reading={null} safeRange={null} holdoverRemaining={null} />);

    expect(screen.getByText("AWAITING DATA")).toHaveClass("state-awaiting");
  });

  it("supports sidebar collapse, seasonal themes, and account sign-in entry", async () => {
    const user = userEvent.setup();
    render(<App />);
    await screen.findByDisplayValue("VAC-CHN-BLR-001");

    await user.click(screen.getByRole("button", { name: "Hide sidebar" }));
    expect(document.querySelector(".workspace-shell")).toHaveClass("sidebar-collapsed");
    expect(window.localStorage.getItem("polaris-sidebar-collapsed")).toBe("true");
    await user.click(screen.getByRole("button", { name: "Show sidebar" }));

    await user.click(screen.getByRole("button", { name: "Account management" }));
    expect(await screen.findByRole("heading", { name: "Sign in to POLARIS" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Sign in" })).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Settings" }));
    await user.selectOptions(screen.getByRole("combobox", { name: "Settings color theme" }), "christmas");
    expect(document.documentElement).toHaveAttribute("data-theme", "christmas");
    expect(document.querySelector(".atmosphere-christmas")).toBeInTheDocument();
    expect(screen.getByRole("combobox", { name: "Settings shipment" })).toHaveValue("VAC-CHN-BLR-001");
    expect(screen.getByRole("slider", { name: "Settings demo journey speed" })).toHaveValue("1");

    await user.selectOptions(screen.getByRole("combobox", { name: "Settings color theme" }), "forest");
    expect(document.querySelector(".atmosphere-forest")).toBeInTheDocument();
  });

  it("loads shipments and displays live telemetry", async () => {
    const user = userEvent.setup();
    render(<App />);

    expect(await screen.findByDisplayValue("VAC-CHN-BLR-001")).toBeInTheDocument();
    await user.click(screen.getByRole("tab", { name: "Route & environment" }));
    expect(screen.getByTestId("map")).toBeInTheDocument();

    const socket = MockWebSocket.instances.find((instance) =>
      instance.url.includes("/ws/shipments/"),
    );
    socket.onmessage({
      data: JSON.stringify({
        type: "sensor_update",
        data: {
          shipment_id: "VAC-CHN-BLR-001",
          timestamp: new Date().toISOString(),
          temperature: 5.2,
          humidity: 64.5,
          trust_score: 91,
          sequence_number: 7,
          location: { lat: 13.0, lon: 80.1 },
        },
      }),
    });

    await waitFor(() => {
      expect(screen.getByText("5.2°C")).toBeInTheDocument();
      expect(screen.getByText(/91 \/ 100/)).toBeInTheDocument();
    });
  });

  it("starts a simulation and triggers a scenario", async () => {
    const user = userEvent.setup();
    let currentScore = 0.15;
    globalThis.fetch = createFetchMock({
      "/risk": () => mockJsonResponse({
        overall_risk: currentScore > 0.5 ? "critical" : "low",
        risk_score: currentScore,
        contributing_factors: [],
      }),
    });
    render(<App />);

    await screen.findByDisplayValue("VAC-CHN-BLR-001");
    await user.click(screen.getByRole("button", { name: "Start simulation" }));
    await waitFor(() => expect(screen.getByText("Simulation started")).toBeInTheDocument());

    await user.click(screen.getByRole("button", { name: "Cooler failure" }));
    currentScore = 0.77;
    await waitFor(() => {
      expect(screen.getByText("compressor failure triggered")).toBeInTheDocument();
    });
    expect(await screen.findByText("77", {}, { timeout: 2500 })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Stop simulation" })).toBeEnabled();
    await user.click(screen.getByRole("button", { name: "Stop simulation" }));
    await waitFor(() => expect(screen.getByText("Simulation stopped")).toBeInTheDocument());
  });

  it("keeps the journey on screen when Start hits an already-running simulation", async () => {
    const user = userEvent.setup();
    globalThis.fetch = createFetchMock({
      "/history": {
        readings: [{
          reading_id: "mid-journey-reading",
          shipment_id: shipment.shipment_id,
          timestamp: new Date().toISOString(),
          temperature: 4.6,
          humidity: 65,
          compressor_status: "working",
          door_state: "closed",
          trust_score: 96,
          sequence_number: 42,
          location: { lat: 13.02, lon: 79.9 },
        }],
      },
      "/api/simulation/start": {
        status: "already_running",
        shipment_id: shipment.shipment_id,
        message: "Simulation already running — journey preserved",
      },
    });
    render(<App />);

    await screen.findByDisplayValue("VAC-CHN-BLR-001");
    await user.click(screen.getByRole("button", { name: "Start simulation" }));

    await waitFor(() =>
      expect(
        screen.getByText("Simulation already running — journey preserved"),
      ).toBeInTheDocument(),
    );
    // The server preserved the live journey: the running history must
    // stay on screen (no rewind-to-origin wipe).
    expect(screen.getByText("4.6°C")).toBeInTheDocument();
  });

  it("treats idle intelligence payloads as no-data and keeps the local fallback", async () => {
    globalThis.fetch = createFetchMock({
      "/history": {
        readings: [{
          reading_id: "idle-window-reading",
          shipment_id: shipment.shipment_id,
          timestamp: new Date().toISOString(),
          temperature: 4.2,
          humidity: 65,
          compressor_status: "working",
          door_state: "closed",
          trust_score: 96,
          sequence_number: 1,
        }],
      },
      "/risk": {
        status: "idle",
        shipment_id: shipment.shipment_id,
        detail: "No telemetry processed yet.",
      },
      "/recommendations": {
        status: "idle",
        shipment_id: shipment.shipment_id,
        detail: "No telemetry processed yet.",
      },
    });
    render(<App />);

    // 4.2 °C sits inside the 2–8 °C band: the local estimate says LOW.
    // An idle payload must not surface as an UNKNOWN service badge.
    expect(
      await screen.findByText("LOW", { selector: ".risk-badge" }),
    ).toBeInTheDocument();
    expect(screen.queryByText("risk service")).not.toBeInTheDocument();
    // The local-estimate recommendation fallback still shows.
    expect(
      screen.getByText(/Continue monitoring; cargo is currently within its safe range/),
    ).toBeInTheDocument();
  });

  it("opens an audit integrity popup and displays the verification result", async () => {
    const user = userEvent.setup();
    render(<App />);
    await screen.findByDisplayValue("VAC-CHN-BLR-001");

    await user.click(screen.getByRole("tab", { name: "Assurance" }));
    fireEvent.click(screen.getByRole("button", { name: "Verify audit chain" }));

    expect(await screen.findByRole("dialog", { name: "Audit integrity" })).toBeInTheDocument();
    const dialog = screen.getByRole("dialog", { name: "Audit integrity" });
    expect(within(dialog).getByText("VALID")).toBeInTheDocument();
    expect(screen.getByText("12 entries checked")).toBeInTheDocument();
    expect(within(dialog).getByText(/After checking, it is valid!/)).toBeInTheDocument();
  });

  it("confirms successful delivery when telemetry reaches the shipment destination", async () => {
    render(<App />);
    await screen.findByDisplayValue("VAC-CHN-BLR-001");

    const socket = MockWebSocket.instances.find((instance) =>
      instance.url.includes("/ws/shipments/"),
    );
    socket.onmessage({
      data: JSON.stringify({
        type: "sensor_update",
        data: {
          shipment_id: shipment.shipment_id,
          timestamp: new Date().toISOString(),
          temperature: 5.2,
          humidity: 64.5,
          trust_score: 91,
          sequence_number: 8,
          route_progress: 1,
          location: shipment.destination,
        },
      }),
    });

    const dialog = await screen.findByRole("dialog", { name: "Destination reached" });
    expect(within(dialog).getByText(/successfully reached Bengaluru/)).toBeInTheDocument();
    await userEvent.setup().click(within(dialog).getByRole("button", { name: "Continue monitoring" }));
    expect(screen.queryByRole("dialog", { name: "Destination reached" })).not.toBeInTheDocument();
  });

  it("returns the controls to Start when the engine auto-stops at the destination", async () => {
    render(<App />);
    await screen.findByDisplayValue("VAC-CHN-BLR-001");

    const socket = MockWebSocket.instances.find((instance) =>
      instance.url.includes("/ws/shipments/"),
    );
    socket.onmessage({
      data: JSON.stringify({
        type: "sensor_update",
        data: {
          shipment_id: shipment.shipment_id,
          timestamp: new Date().toISOString(),
          temperature: 4.6,
          humidity: 64,
          trust_score: 100,
          sequence_number: 8,
          route_progress: 0.5,
          location: { lat: 13.02, lon: 77.9 },
        },
      }),
    });

    // Live telemetry gates the bar to Stop (audit #7).
    expect(await screen.findByRole("button", { name: "Stop simulation" })).toBeInTheDocument();

    // The engine retires the simulation itself on arrival and announces it
    // on the shipment's own channel, right after the final reading.
    socket.onmessage({
      data: JSON.stringify({
        type: "simulation_stopped",
        data: {
          event: "simulation_stopped",
          shipment_id: shipment.shipment_id,
          reason: "arrival",
          timestamp: new Date().toISOString(),
        },
      }),
    });

    expect(await screen.findByText("Journey complete — simulation stopped at destination")).toBeInTheDocument();
    // The unified gate flips back: Start enabled, Stop disabled (the bar
    // keeps every button mounted and switches them via `disabled`).
    expect(await screen.findByRole("button", { name: "Start simulation" })).toBeEnabled();
    expect(screen.getByRole("button", { name: "Stop simulation" })).toBeDisabled();
  });

  it("keeps the truck moving on the map while sensor telemetry is offline", async () => {
    render(<App />);
    await screen.findByDisplayValue("VAC-CHN-BLR-001");
    await waitFor(() => expect(MockWebSocket.instances.some((instance) =>
      instance.url.includes("/ws/shipments/"),
    )).toBe(true));

    const socket = MockWebSocket.instances.find((instance) =>
      instance.url.includes("/ws/shipments/"),
    );
    socket.onmessage({
      data: JSON.stringify({
        type: "sensor_update",
        data: {
          shipment_id: shipment.shipment_id,
          timestamp: new Date().toISOString(),
          temperature: 4.6,
          humidity: 64,
          route_progress: 0.2,
          location: { lat: 13.05, lon: 79.8 },
        },
      }),
    });

    socket.onmessage({
      data: JSON.stringify({
        type: "truck_progress",
        data: {
          shipment_id: shipment.shipment_id,
          timestamp: new Date().toISOString(),
          route_progress: 0.7,
          location: { lat: 13.0, lon: 78.2 },
          door_state: "open",
        },
      }),
    });

    expect(await screen.findByText("70%")).toBeInTheDocument();
    expect(screen.getByText("Door").parentElement).toHaveTextContent("open");
  });

  it("does not announce an arrival from old saved telemetry alone", async () => {
    globalThis.fetch = createFetchMock({
      "/history": {
        readings: [{
          reading_id: "old-arrival-reading",
          shipment_id: shipment.shipment_id,
          timestamp: new Date().toISOString(),
          temperature: 4.2,
          humidity: 65,
          location: shipment.destination,
          route_progress: 1,
        }],
      },
    });
    render(<App />);

    await screen.findByDisplayValue("VAC-CHN-BLR-001");
    expect(screen.queryByRole("dialog", { name: "Destination reached" })).not.toBeInTheDocument();
  });

  it("updates live alerts and acknowledges them", async () => {
    const user = userEvent.setup();
    render(<App />);
    await screen.findByDisplayValue("VAC-CHN-BLR-001");
    await user.click(screen.getByRole("tab", { name: "Assurance" }));

    const socket = MockWebSocket.instances.find((instance) => instance.url.endsWith("/ws/alerts"));
    socket.onmessage({
      data: JSON.stringify({
        type: "new_alert",
        data: {
          alert_id: "alert-live-1",
          shipment_id: "VAC-CHN-BLR-001",
          type: "spoilage_risk",
          severity: "high",
          message: "Temperature exceeded the safe range.",
          acknowledged: false,
        },
      }),
    });

    // The hazard map popup also surfaces the alert message as an evidence
    // line and mirrors the acknowledged status, so scope the assertions to
    // the alert panel itself.
    const alertPanel = screen
      .getByRole("heading", { name: "Live alerts" })
      .closest("article");
    expect(
      await within(alertPanel).findByText("Temperature exceeded the safe range."),
    ).toBeInTheDocument();
    await user.click(
      within(alertPanel).getByRole("button", { name: "Acknowledge" }),
    );
    expect(
      await within(alertPanel).findByText("ACKNOWLEDGED"),
    ).toBeInTheDocument();
  });

  it("flags a physically impossible reading despite a valid HMAC", () => {
    const previous = {
      timestamp: "2026-12-28T10:00:00.000Z",
      temperature: 4,
      sequence_number: 1,
      compressor_status: "working",
      door_state: "closed",
    };
    const current = {
      timestamp: "2026-12-28T10:01:00.000Z",
      temperature: 14,
      sequence_number: 2,
      compressor_status: "working",
      door_state: "closed",
      trust_score: 60,
      hmac_valid: true,
    };

    render(<TrustFirewall reading={current} readings={[previous, current]} />);

    expect(screen.getByText("VALID HMAC · PHYSICALLY IMPOSSIBLE READING")).toBeInTheDocument();
  });

  it("renders Phase 3 risk, trust, recommendations, and environmental payloads", async () => {
    globalThis.fetch = vi.fn((url) => {
      if (url.endsWith("/api/shipments")) return mockJsonResponse([shipment]);
      if (url.includes("/history")) {
        return mockJsonResponse({
          readings: [{
            reading_id: "phase3-reading",
            shipment_id: shipment.shipment_id,
            timestamp: new Date().toISOString(),
            temperature: 4.5,
            humidity: 65,
            compressor_status: "working",
            door_state: "closed",
            trust_score: 49,
            sequence_number: 1,
          }],
        });
      }
      if (url.includes("/api/alerts")) return mockJsonResponse([]);
      if (url.endsWith("/risk")) {
        return mockJsonResponse({
          overall_risk: "high",
          risk_score: 0.75,
          contributing_factors: [{
            id: "trust:1",
            category: "trust",
            level: "critical",
            evidence: { anomalies: [{ description: "Physics contradiction" }] },
          }],
          trust: {
            score: 49,
            factors: { hmac_valid: true, physics_consistent: false },
            dimensions: {
              authenticity: { points: 30, max_points: 30 },
              integrity: { points: 20, max_points: 40 },
              plausibility: { points: 0, max_points: 20 },
              freshness: { points: 10, max_points: 10 },
            },
          },
        });
      }
      if (url.endsWith("/recommendations")) {
        return mockJsonResponse({
          recommended_action: "Quarantine and inspect the sensor.",
          cited_evidence: [{ id: "trust:1" }],
        });
      }
      if (url.includes("/api/environmental/route/")) {
        return mockJsonResponse({
          weather: {
            source: "live",
            is_stale: false,
            aggregate: { temperature: 34, shortwave_radiation: 720 },
          },
          space_weather: {
            source: "live",
            is_stale: false,
            data: { risk_level: "high", reason: "Geomagnetic storm", count: 1 },
          },
        });
      }
      throw new Error(`Unexpected request: ${url}`);
    });

    const user = userEvent.setup();
    render(<App />);

    expect(await screen.findByText("risk service")).toBeInTheDocument();
    expect(screen.getByText("HIGH", { selector: ".risk-badge" })).toBeInTheDocument();
    expect(screen.getByText("75")).toBeInTheDocument();
    expect(screen.getByText("Quarantine and inspect the sensor.")).toBeInTheDocument();
    await user.click(screen.getByRole("tab", { name: "Route & environment" }));
    expect(screen.getByText("Ambient 34°C")).toBeInTheDocument();
    expect(screen.getByText("720 W/m²")).toBeInTheDocument();
    expect(screen.getByText("high", { selector: ".environment-metric strong" })).toBeInTheDocument();
    await user.click(screen.getByRole("tab", { name: "Assurance" }));
    expect(screen.getByText("VALID HMAC · PHYSICALLY IMPOSSIBLE READING")).toBeInTheDocument();
    expect(screen.getByText("30 / 30")).toBeInTheDocument();
  });

  it("shows the synced offline-queue badge and empty reroute state by default", async () => {
    const user = userEvent.setup();
    render(<App />);

    expect(await screen.findByText(/Queue SYNCED/)).toBeInTheDocument();
    await user.click(screen.getByRole("tab", { name: "Route & environment" }));
    expect(screen.getByText("No alternative routes returned")).toBeInTheDocument();
    expect(screen.getByText("live", { exact: true })).toBeInTheDocument();
  });

  it("shows the signal-loss offline-queue badge with the queued count", async () => {
    globalThis.fetch = createFetchMock({
      "/queue-status": {
        ...queueDefaults,
        signal_loss_active: true,
        queued_count: 4,
        next_sequence_number: 12,
        total_queued_all_shipments: 4,
      },
    });
    render(<App />);

    expect(await screen.findByText(/SIGNAL LOSS · 4 queued/)).toBeInTheDocument();
  });

  it("renders reroute alternatives with deltas and provenance", async () => {
    const user = userEvent.setup();
    globalThis.fetch = createFetchMock({
      "/reroute-options": {
        ...rerouteDefaults,
        alternatives: [
          {
            index: 1,
            distance_km: 310.2,
            duration_min: 340.0,
            coordinates: [[80.3, 13.1], [77.6, 12.98]],
            distance_delta_km: 18.8,
            duration_delta_min: 19.5,
          },
        ],
      },
    });
    render(<App />);

    await user.click(screen.getByRole("tab", { name: "Route & environment" }));
    expect(await screen.findByText("ALT 1")).toBeInTheDocument();
    expect(screen.getByText("+18.8 km · +19.5 min")).toBeInTheDocument();
  });

  it("signs in, shows the user chip with role, and persists the token", async () => {
    const user = userEvent.setup();
    render(<App />);
    await screen.findByDisplayValue("VAC-CHN-BLR-001");

    await user.click(screen.getByRole("button", { name: "Account management" }));
    await user.click(screen.getByRole("button", { name: "Sign in" }));
    const dialog = screen.getByRole("dialog");
    await user.type(within(dialog).getByLabelText("Username"), "operator");
    await user.type(within(dialog).getByLabelText("Password"), "demo-operator");
    await user.click(within(dialog).getByRole("button", { name: "Sign in" }));

    expect(await screen.findByText("Signed in as operator (operator).")).toBeInTheDocument();
    expect(screen.getByText("operator", { selector: ".auth-user" })).toBeInTheDocument();
    expect(screen.getByText("operator", { selector: ".auth-role" })).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Available shipments" })).toBeInTheDocument();
    expect(within(screen.getByRole("list")).getByText("VAC-CHN-BLR-001")).toBeInTheDocument();
    expect(window.localStorage.getItem("polaris_auth_token")).toBe("demo-access-token");
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  });

  it("restores a stored session via /me and sends the bearer token", async () => {
    const user = userEvent.setup();
    window.localStorage.setItem("polaris_auth_token", "demo-access-token");
    render(<App />);

    await user.click(screen.getByRole("button", { name: "Account management" }));
    expect(await screen.findByText("operator", { selector: ".auth-user" })).toBeInTheDocument();
    expect(screen.getByText("operator", { selector: ".auth-role" })).toBeInTheDocument();

    const meCall = globalThis.fetch.mock.calls.find(([url]) => url.includes("/api/auth/me"));
    expect(meCall[1].headers.get("Authorization")).toBe("Bearer demo-access-token");
  });

  it("clears a stale token when /me answers 401 without breaking the dashboard", async () => {
    const user = userEvent.setup();
    window.localStorage.setItem("polaris_auth_token", "expired-token");
    globalThis.fetch = createFetchMock({
      "/api/auth/me": () => mockJsonResponse({ detail: "Valid bearer token required" }, 401),
    });
    render(<App />);

    expect(await screen.findByText(/Session expired/)).toBeInTheDocument();
    expect(window.localStorage.getItem("polaris_auth_token")).toBeNull();
    // The dashboard keeps working and offers a fresh sign-in.
    expect(await screen.findByDisplayValue("VAC-CHN-BLR-001")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Account management" }));
    expect(screen.getByRole("button", { name: "Sign in" })).toBeInTheDocument();
  });

  it("surfaces Sign in required and drops the session when a control action 401s", async () => {
    const user = userEvent.setup();
    window.localStorage.setItem("polaris_auth_token", "demo-access-token");
    globalThis.fetch = createFetchMock({
      "/api/simulation/start": () => mockJsonResponse({ detail: "Authentication required" }, 401),
    });
    render(<App />);

    // Session restored from the stored token...
    await user.click(screen.getByRole("button", { name: "Account management" }));
    expect(await screen.findByText("operator", { selector: ".auth-user" })).toBeInTheDocument();
    await screen.findByDisplayValue("VAC-CHN-BLR-001");
    // ...then the control action is refused with 401.
    await user.click(screen.getByRole("button", { name: "Home" }));
    await user.click(screen.getByRole("button", { name: "Start simulation" }));
    expect(await screen.findByText("Sign in required")).toBeInTheDocument();
    expect(window.localStorage.getItem("polaris_auth_token")).toBeNull();
    await user.click(screen.getByRole("button", { name: "Account management" }));
    expect(screen.getByRole("button", { name: "Sign in" })).toBeInTheDocument();
  });

  it("keeps the session and explains a 403 role refusal", async () => {
    const user = userEvent.setup();
    window.localStorage.setItem("polaris_auth_token", "viewer-token");
    globalThis.fetch = createFetchMock({
      "/api/auth/me": {
        username: "viewer",
        role: "viewer",
        issuer: "polaris-demo",
        expires_at: null,
        auth_enabled: true,
      },
      "/api/simulation/start": () => mockJsonResponse({ detail: "Operator role required" }, 403),
    });
    render(<App />);

    await user.click(screen.getByRole("button", { name: "Account management" }));
    expect(await screen.findByText("viewer", { selector: ".auth-user" })).toBeInTheDocument();
    await screen.findByDisplayValue("VAC-CHN-BLR-001");
    await user.click(screen.getByRole("button", { name: "Home" }));
    await user.click(screen.getByRole("button", { name: "Start simulation" }));
    expect(await screen.findByText("Insufficient role for this action")).toBeInTheDocument();
    // A role refusal keeps the session; only the action is blocked.
    await user.click(screen.getByRole("button", { name: "Account management" }));
    expect(screen.getByText("viewer", { selector: ".auth-user" })).toBeInTheDocument();
    expect(window.localStorage.getItem("polaris_auth_token")).toBe("viewer-token");
  });

  it("signs out and clears the stored token", async () => {
    const user = userEvent.setup();
    window.localStorage.setItem("polaris_auth_token", "demo-access-token");
    render(<App />);

    await user.click(screen.getByRole("button", { name: "Account management" }));
    expect(await screen.findByText("operator", { selector: ".auth-user" })).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Sign out" }));

    expect(await screen.findByText("Signed out.")).toBeInTheDocument();
    expect(window.localStorage.getItem("polaris_auth_token")).toBeNull();
    expect(screen.queryByText("operator", { selector: ".auth-user" })).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Sign in" })).toBeInTheDocument();
  });

  it("runs the full demo flow without any session when auth is disabled", async () => {
    const user = userEvent.setup();
    render(<App />);

    await screen.findByDisplayValue("VAC-CHN-BLR-001");
    await user.click(screen.getByRole("button", { name: "Start simulation" }));
    expect(await screen.findByText("Simulation started")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Cooler failure" }));
    expect(await screen.findByText("compressor failure triggered")).toBeInTheDocument();

    // No token stored -> the app never touches the auth endpoints.
    const authCalls = globalThis.fetch.mock.calls.filter(([url]) => url.includes("/api/auth/"));
    expect(authCalls).toHaveLength(0);
  });

  it("requires a confirmation step before the demo reset and honors cancel", async () => {
    const user = userEvent.setup();
    render(<App />);
    await screen.findByDisplayValue("VAC-CHN-BLR-001");

    await user.click(screen.getByRole("button", { name: "Reset demo" }));
    expect(screen.getByText("Reset all demo data?")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Cancel" }));

    expect(screen.queryByText("Reset all demo data?")).not.toBeInTheDocument();
    const resetCalls = globalThis.fetch.mock.calls
      .filter(([url]) => url.includes("/api/demo/reset"));
    expect(resetCalls).toHaveLength(0);
  });

  it("resets the demo: re-seeds shipments and reports the seeded count", async () => {
    const user = userEvent.setup();
    render(<App />);
    await screen.findByDisplayValue("VAC-CHN-BLR-001");

    await user.click(screen.getByRole("button", { name: "Reset demo" }));
    await user.click(screen.getByRole("button", { name: "Confirm reset" }));

    expect(await screen.findByText("Demo reset — 2 shipments seeded")).toBeInTheDocument();
    // The reset call went out as a POST...
    const resetCall = globalThis.fetch.mock.calls
      .find(([url]) => url.includes("/api/demo/reset"));
    expect(resetCall[1].method).toBe("POST");
    // ...and the shipment list was reloaded afterwards (initial + reload).
    const shipmentCalls = globalThis.fetch.mock.calls
      .filter(([url]) => url.endsWith("/api/shipments"));
    expect(shipmentCalls.length).toBeGreaterThanOrEqual(2);
    // Selection survives on the reseeded list.
    expect(screen.getByDisplayValue("VAC-CHN-BLR-001")).toBeInTheDocument();
  });

  it("surfaces the backend demo-mode message distinctly from RBAC", async () => {
    const user = userEvent.setup();
    globalThis.fetch = createFetchMock({
      "/api/demo/reset": () => mockJsonResponse(
        { detail: "Demo reset requires DEMO_MODE=true" },
        403,
      ),
    });
    render(<App />);
    await screen.findByDisplayValue("VAC-CHN-BLR-001");

    await user.click(screen.getByRole("button", { name: "Reset demo" }));
    await user.click(screen.getByRole("button", { name: "Confirm reset" }));

    expect(await screen.findByText(/Demo reset requires DEMO_MODE=true/)).toBeInTheDocument();
    expect(screen.queryByText("Insufficient role for this action")).not.toBeInTheDocument();
  });

  it("maps a non-admin reset refusal to the RBAC notice", async () => {
    const user = userEvent.setup();
    globalThis.fetch = createFetchMock({
      "/api/demo/reset": () => mockJsonResponse(
        { detail: "This action requires the 'admin' role or higher" },
        403,
      ),
    });
    render(<App />);
    await screen.findByDisplayValue("VAC-CHN-BLR-001");

    await user.click(screen.getByRole("button", { name: "Reset demo" }));
    await user.click(screen.getByRole("button", { name: "Confirm reset" }));

    expect(await screen.findByText("Insufficient role for this action")).toBeInTheDocument();
  });

  it("asks to sign in when the reset endpoint answers 401", async () => {
    const user = userEvent.setup();
    globalThis.fetch = createFetchMock({
      "/api/demo/reset": () => mockJsonResponse(
        { detail: "Valid bearer token required" },
        401,
      ),
    });
    render(<App />);
    await screen.findByDisplayValue("VAC-CHN-BLR-001");

    await user.click(screen.getByRole("button", { name: "Reset demo" }));
    await user.click(screen.getByRole("button", { name: "Confirm reset" }));

    expect(await screen.findByText("Sign in required")).toBeInTheDocument();
  });

  // --- UI workflow audit regressions (2026-12-29) -------------------------

  it("marks the shipment service unavailable only when the shipment list fails to load", async () => {
    // Audit #4: the sidebar's "Service unavailable" is reserved for the
    // initial shipment fetch — not for every failed action.
    globalThis.fetch = vi.fn((url) => {
      if (url.endsWith("/api/shipments")) {
        return mockJsonResponse({ detail: "boom" }, 500);
      }
      throw new Error(`Unexpected request: ${url}`);
    });
    render(<App />);

    expect(await screen.findByText("Service unavailable")).toBeInTheDocument();
    expect(screen.getByText("Shipment service unavailable")).toBeInTheDocument();
  });

  it("keeps the sidebar Connected when only a control action fails", async () => {
    const user = userEvent.setup();
    globalThis.fetch = createFetchMock({
      "/api/simulation/scenario": () => mockJsonResponse(
        { detail: "Simulation not found" },
        409,
      ),
    });
    render(<App />);
    await screen.findByDisplayValue("VAC-CHN-BLR-001");
    await user.click(screen.getByRole("tab", { name: "Route & environment" }));

    await user.click(screen.getByRole("button", { name: "Start simulation" }));
    await waitFor(() => expect(screen.getByText("Simulation started")).toBeInTheDocument());
    await user.click(screen.getByRole("button", { name: "Cooler failure" }));

    // The action error surfaces inline; the shipment service stays up.
    expect(await screen.findByText("Simulation not found (409)")).toBeInTheDocument();
    expect(screen.getByText("Connected")).toBeInTheDocument();
    expect(screen.queryByText("Service unavailable")).not.toBeInTheDocument();
  });

  it("defaults the selection to the vaccine corridor and falls back to the first shipment", async () => {
    // Audit #23: the demo narrative is vaccine-centric, so VAC-CHN-BLR-001
    // wins the default selection regardless of seed order.
    const prdShipment = {
      shipment_id: "PRD-MUM-DEL-002",
      origin: { lat: 19.076, lon: 72.8777, name: "Mumbai" },
      destination: { lat: 28.6139, lon: 77.209, name: "Delhi" },
      route: [
        { lat: 19.076, lon: 72.8777, name: "Mumbai" },
        { lat: 28.6139, lon: 77.209, name: "Delhi" },
      ],
      holdover_spec: { min_temp: 0, max_temp: 4, max_excursion_time: 7200 },
    };
    const fetchForList = (list) => vi.fn((url) => {
      if (url.endsWith("/api/shipments")) return mockJsonResponse(list);
      if (url.includes("/history")) return mockJsonResponse({ readings: [] });
      if (url.includes("/api/alerts")) return mockJsonResponse([]);
      if (url.endsWith("/risk")) {
        return mockJsonResponse({ status: "idle", shipment_id: "seed" });
      }
      if (url.endsWith("/recommendations")) {
        return mockJsonResponse({ status: "idle", shipment_id: "seed" });
      }
      if (url.includes("/api/environmental/route/")) return mockJsonResponse({});
      if (url.includes("/reroute-options")) return mockJsonResponse(rerouteDefaults);
      if (url.includes("/nearby-depots")) return mockJsonResponse({ depots: [] });
      if (url.includes("/queue-status")) return mockJsonResponse(queueDefaults);
      throw new Error(`Unexpected request: ${url}`);
    });

    globalThis.fetch = fetchForList([prdShipment, shipment]);
    const first = render(<App />);
    expect(await screen.findByDisplayValue("VAC-CHN-BLR-001")).toBeInTheDocument();
    first.unmount();

    globalThis.fetch = fetchForList([prdShipment]);
    render(<App />);
    expect(await screen.findByDisplayValue("PRD-MUM-DEL-002")).toBeInTheDocument();
  });

  it("debounces the journey-speed slider into a single committed POST", async () => {
    // Audit #5: one drag must not become a POST per pixel tick.
    globalThis.fetch = createFetchMock({
      "/api/simulation/speed": { status: "ok" },
    });
    render(<App />);
    await screen.findByDisplayValue("VAC-CHN-BLR-001");

    const speedPosts = () => globalThis.fetch.mock.calls
      .filter(([url]) => url.includes("/api/simulation/speed"));
    const slider = screen.getByRole("slider", { name: "Demo journey speed" });

    for (const value of [10, 50, 100, 250, 500]) {
      fireEvent.change(slider, { target: { value: String(value) } });
    }
    // Nothing commits while the drag is in flight...
    expect(speedPosts()).toHaveLength(0);

    // ...and once it settles, exactly one POST carries the final value.
    await waitFor(() => expect(speedPosts()).toHaveLength(1), { timeout: 2000 });
    expect(speedPosts()[0][0]).toContain("multiplier=500");
  });

  it("reverts the optimistic speed when the commit fails", async () => {
    // Audit #14: the slider must never claim a speed the server rejected.
    render(<App />);
    await screen.findByDisplayValue("VAC-CHN-BLR-001");

    // The default fetch mock has no speed handler; give the first commit
    // a success response so the revert anchor is a real accepted speed.
    globalThis.fetch = createFetchMock({
      "/api/simulation/speed": { status: "ok" },
    });
    const slider = screen.getByRole("slider", { name: "Demo journey speed" });
    fireEvent.change(slider, { target: { value: "10" } });
    await waitFor(() => {
      const posts = globalThis.fetch.mock.calls
        .filter(([url]) => url.includes("/api/simulation/speed"));
      expect(posts).toHaveLength(1);
    });
    expect(slider.value).toBe("10");

    // The endpoint starts refusing: snap back to the last accepted speed.
    globalThis.fetch = createFetchMock({
      "/api/simulation/speed": () => mockJsonResponse({ detail: "nope" }, 500),
    });
    fireEvent.change(slider, { target: { value: "999" } });

    await waitFor(() => expect(slider.value).toBe("10"));
    expect(await screen.findByText("nope (500)")).toBeInTheDocument();
  });

  it("returns the speed slider to 1× on demo reset and re-arms a fresh commit", async () => {
    // QA #3: the reseed puts the engine back at 1× — the slider must not
    // keep claiming the pre-reset multiplier, and a new choice after the
    // reset must still reach the server.
    globalThis.fetch = createFetchMock({
      "/api/simulation/speed": { status: "ok" },
    });
    render(<App />);
    await screen.findByDisplayValue("VAC-CHN-BLR-001");

    const speedPosts = () => globalThis.fetch.mock.calls
      .filter(([url]) => url.includes("/api/simulation/speed"));
    let slider = screen.getByRole("slider", { name: "Demo journey speed" });

    // Commit 6× first so the desync precondition exists.
    fireEvent.change(slider, { target: { value: "6" } });
    await waitFor(() => expect(speedPosts()).toHaveLength(1), { timeout: 2000 });
    expect(slider.value).toBe("6");

    const user = userEvent.setup();
    await user.click(screen.getByRole("button", { name: "Reset demo" }));
    await user.click(screen.getByRole("button", { name: "Confirm reset" }));
    expect(await screen.findByText("Demo reset — 2 shipments seeded")).toBeInTheDocument();

    // The slider mirrors the reseeded engine...
    slider = screen.getByRole("slider", { name: "Demo journey speed" });
    expect(slider.value).toBe("1");
    // ...and a new non-1× choice fires a fresh POST.
    fireEvent.change(slider, { target: { value: "5" } });
    await waitFor(() => expect(speedPosts()).toHaveLength(2), { timeout: 2000 });
    expect(speedPosts()[1][0]).toContain("multiplier=5");
  });

  it("cancels a pending debounced speed commit when reset lands mid-drag", async () => {
    // QA #3: a slider POST queued moments before the reset must not fire
    // afterwards and re-accelerate the freshly reseeded engine.
    globalThis.fetch = createFetchMock({
      "/api/simulation/speed": { status: "ok" },
    });
    render(<App />);
    await screen.findByDisplayValue("VAC-CHN-BLR-001");

    const speedPosts = () => globalThis.fetch.mock.calls
      .filter(([url]) => url.includes("/api/simulation/speed"));
    const slider = screen.getByRole("slider", { name: "Demo journey speed" });

    // Drag, then reset within the 250 ms debounce window (synchronous
    // clicks keep the reset handler ahead of the queued timer).
    fireEvent.change(slider, { target: { value: "6" } });
    fireEvent.click(screen.getByRole("button", { name: "Reset demo" }));
    fireEvent.click(screen.getByRole("button", { name: "Confirm reset" }));
    expect(await screen.findByText("Demo reset — 2 shipments seeded")).toBeInTheDocument();

    // Past the debounce window: no speed POST may have landed, and the
    // slider sits at the reseeded 1×.
    await new Promise((resolve) => setTimeout(resolve, 400));
    expect(speedPosts()).toHaveLength(0);
    expect(screen.getByRole("slider", { name: "Demo journey speed" }).value).toBe("1");
  });

  it("refetches risk immediately when a live alert arrives", async () => {
    // Audit #8: a new alert means the assessment just changed — pull it
    // now instead of waiting for the 30 s poll.
    render(<App />);
    await screen.findByDisplayValue("VAC-CHN-BLR-001");

    const riskCalls = () => globalThis.fetch.mock.calls
      .filter(([url]) => url.includes("/risk")).length;
    const before = riskCalls();
    expect(before).toBeGreaterThan(0);

    const socket = MockWebSocket.instances.find((instance) =>
      instance.url.endsWith("/ws/alerts"),
    );
    socket.onmessage({
      data: JSON.stringify({
        type: "new_alert",
        data: {
          alert_id: "alert-risk-1",
          shipment_id: "VAC-CHN-BLR-001",
          type: "spoilage_risk",
          severity: "high",
          message: "Temperature drifting upward.",
          acknowledged: false,
        },
      }),
    });

    await waitFor(() => expect(riskCalls()).toBeGreaterThan(before));
  });

  it("restarts the holdover countdown on a fresh Start after an excursion", async () => {
    // Audit #11: the previous run's excursion origin must not seed the
    // next run's countdown.
    const user = userEvent.setup();
    const staleStart = new Date(Date.now() - 2 * 3600 * 1000).toISOString();
    globalThis.fetch = createFetchMock({
      "/history": {
        readings: [{
          reading_id: "stale-excursion-reading",
          shipment_id: shipment.shipment_id,
          timestamp: staleStart,
          temperature: 14, // outside the 2–8 °C band
          humidity: 65,
          compressor_status: "working",
          door_state: "closed",
          trust_score: 96,
          sequence_number: 1,
          location: { lat: 13.0, lon: 80.0 },
        }],
      },
    });
    render(<App />);
    await screen.findByDisplayValue("VAC-CHN-BLR-001");

    // The stale excursion began two hours ago: its budget is exhausted.
    await waitFor(() => {
      expect(document.querySelector(".holdover-row strong").textContent)
        .toBe("00:00");
    });

    await user.click(screen.getByRole("button", { name: "Start simulation" }));
    await waitFor(() => expect(screen.getByText("Simulation started")).toBeInTheDocument());

    const socket = MockWebSocket.instances.find((instance) =>
      instance.url.includes("/ws/shipments/"),
    );
    socket.onmessage({
      data: JSON.stringify({
        type: "sensor_update",
        data: {
          reading_id: "fresh-excursion-reading",
          shipment_id: shipment.shipment_id,
          timestamp: new Date().toISOString(),
          temperature: 14,
          humidity: 65,
          compressor_status: "working",
          door_state: "closed",
          trust_score: 96,
          sequence_number: 2,
          location: { lat: 13.0, lon: 80.0 },
        },
      }),
    });

    // The fresh excursion counts from now, not from the stale start.
    await waitFor(() => {
      const countdown = document.querySelector(".holdover-row strong").textContent;
      expect(countdown).toMatch(/^\d{2}:\d{2}$/);
      expect(countdown).not.toBe("00:00");
    });
  });

  it("keeps the diversion overlay when the stop request fails", async () => {
    // Audit #12: the diverted geometry survives a failed Stop.
    const user = userEvent.setup();
    globalThis.fetch = createFetchMock({
      // Marker order matters: reroute-options must be tested before the
      // bare reroute POST marker (substring matching).
      "/reroute-options": rerouteDefaults,
      "/nearby-depots": {
        depots: [{
          name: "Sriperumbudur Cold Store",
          city: "Sriperumbudur",
          lat: 12.9667,
          lon: 79.9333,
          distance_km: 42.3,
          coordinate_status: "approximate",
        }],
      },
      "/reroute": {
        shipment_id: shipment.shipment_id,
        diverted_to: "Sriperumbudur Cold Store",
        target_type: "nearest_depot",
        distance_km: 38.7,
        duration_min: 41.2,
        coordinates: [[80.2707, 13.0827], [79.9448, 12.9394]],
        from_location: { lat: 13.0827, lon: 80.2707 },
        target_coords: { lat: 12.9394, lon: 79.9448 },
        coordinate_status: "approximate",
        provenance: { source: "live", fetched_at: null, is_stale: false },
      },
      "/api/simulation/stop": () => mockJsonResponse(
        { detail: "Simulation not found" },
        409,
      ),
    });
    render(<App />);
    await screen.findByDisplayValue("VAC-CHN-BLR-001");
    await user.click(screen.getByRole("tab", { name: "Route & environment" }));

    await user.click(screen.getByRole("button", { name: "Start simulation" }));
    await waitFor(() => expect(screen.getByText("Simulation started")).toBeInTheDocument());

    await user.click(screen.getByRole("button", { name: "Divert" }));
    const divertNotice = /Plan B active — diverting to Sriperumbudur Cold Store/;
    expect(await screen.findByText(divertNotice)).toBeInTheDocument();

    // The stop now fails: the truck is still diverted, so the overlay and
    // geometry must stay on screen.
    await user.click(screen.getByRole("button", { name: "Stop simulation" }));
    expect(await screen.findByText("Simulation not found (409)")).toBeInTheDocument();
    expect(screen.getByText(divertNotice)).toBeInTheDocument();
    expect(screen.getByText("Connected")).toBeInTheDocument();
  });

  it("does not re-open the arrival modal after a refresh, and re-arms on a fresh Start", async () => {
    // Audit #2: the celebration is dismissed once per session per shipment.
    const user = userEvent.setup();
    const arrivalReading = (readingId, sequence) => ({
      type: "sensor_update",
      data: {
        reading_id: readingId,
        shipment_id: shipment.shipment_id,
        timestamp: new Date().toISOString(),
        temperature: 5.2,
        humidity: 64.5,
        trust_score: 91,
        sequence_number: sequence,
        route_progress: 1,
        location: shipment.destination,
      },
    });

    // First visit: celebrate once, keep the dismissal.
    const first = render(<App />);
    await screen.findByDisplayValue("VAC-CHN-BLR-001");
    let socket = MockWebSocket.instances.find((instance) =>
      instance.url.includes("/ws/shipments/"),
    );
    socket.onmessage({ data: JSON.stringify(arrivalReading("arrival-1", 8)) });
    const dialog = await screen.findByRole("dialog", { name: "Destination reached" });
    await user.click(within(dialog).getByRole("button", { name: "Continue monitoring" }));
    expect(screen.queryByRole("dialog", { name: "Destination reached" })).not.toBeInTheDocument();
    expect(window.sessionStorage.getItem("polaris_arrival_dismissed"))
      .toContain("VAC-CHN-BLR-001");
    first.unmount();

    // Refresh post-arrival: the same telemetry must not re-open the
    // blocking overlay.
    render(<App />);
    await screen.findByDisplayValue("VAC-CHN-BLR-001");
    socket = MockWebSocket.instances.filter((instance) =>
      instance.url.includes("/ws/shipments/"),
    ).at(-1);
    socket.onmessage({ data: JSON.stringify(arrivalReading("arrival-2", 9)) });
    // Once the reading is on screen, the arrival effect has run.
    await screen.findByText("5.2°C");
    expect(screen.queryByRole("dialog", { name: "Destination reached" })).not.toBeInTheDocument();

    // A fresh Start clears the ledger: the next arrival celebrates again.
    await user.click(screen.getByRole("button", { name: "Stop simulation" }));
    await waitFor(() => expect(screen.getByText("Simulation stopped")).toBeInTheDocument());
    await user.click(screen.getByRole("button", { name: "Start simulation" }));
    await waitFor(() => expect(screen.getByText("Simulation started")).toBeInTheDocument());
    socket.onmessage({ data: JSON.stringify(arrivalReading("arrival-3", 10)) });
    await screen.findByRole("dialog", { name: "Destination reached" });
  });
});
