import React from "react";
import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { ControlBar } from "./ControlBar";

const baseProps = {
  shipments: [{ shipment_id: "S1" }],
  selectedId: "S1",
  onSelect: () => {},
  onStart: () => {},
  onStop: () => {},
  onScenario: () => {},
  onReset: () => {},
  onDivert: () => {},
  onRestoreRoute: () => {},
  onApplyRoute: () => {},
  simulationRunning: true,
  telemetryLive: false,
  busy: false,
  resetBusy: false,
  divertBusy: false,
  divertSuggested: false,
  diversionActive: false,
  divertOptions: [],
  routeOptions: [],
  onRoutePreviewChange: () => {},
};

function renderBar(overrides = {}) {
  const props = { ...baseProps, ...overrides };
  const result = render(<ControlBar {...props} />);
  return { ...props, unmount: result.unmount };
}

// Nearest → farthest depot list — the shape GET /api/shipments/{id}/nearby-depots
// produces. The stepper appends "Original destination" after these.
function divertOptionsFixture() {
  return [
    {
      name: "Sriperumbudur Cold Store",
      city: "Sriperumbudur",
      lat: 12.9667,
      lon: 79.9333,
      distance_km: 42.3,
      coordinate_status: "approximate",
    },
    {
      name: "Chennai Central Cold Storage",
      city: "Chennai",
      lat: 13.0827,
      lon: 80.2707,
      distance_km: 61.0,
      coordinate_status: "approximate",
    },
    {
      name: "Bengaluru Fresh Hub",
      city: "Bengaluru",
      lat: 12.9716,
      lon: 77.5946,
      distance_km: 108.4,
      coordinate_status: "approximate",
    },
  ];
}

function routesFixture() {
  return [
    { route_index: 0, label: "Route 1 (Primary)", distance_km: 348.0, delta_km: 0 },
    { route_index: 1, label: "Alt 1", distance_km: 405.0, delta_km: 57 },
    { route_index: 2, label: "Alt 2", distance_km: 422.4, delta_km: 74 },
  ];
}

function divertArrow(direction) {
  return screen.getByRole("button", {
    name: direction === "next" ? "Next divert option" : "Previous divert option",
  });
}

function routeArrow(direction) {
  return screen.getByRole("button", {
    name: direction === "next" ? "Next route option" : "Previous route option",
  });
}

function divertGroup() {
  return screen.getByRole("group", { name: "Emergency Divert" });
}

describe("ControlBar Emergency Divert stepper", () => {
  it("starts on the nearest depot and shows the option count", () => {
    renderBar({ divertOptions: divertOptionsFixture() });
    // 3 depots + "Original destination" = 4 options.
    expect(screen.getByText("4 options")).toBeInTheDocument();
    expect(screen.getByText("Sriperumbudur Cold Store · 42 km")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Divert" })).toBeEnabled();
  });

  it("cycles forward through every depot to Original destination without looping", () => {
    renderBar({ divertOptions: divertOptionsFixture(), diversionActive: true });

    fireEvent.click(divertArrow("next"));
    expect(screen.getByText("Chennai Central Cold Storage · 61 km")).toBeInTheDocument();
    fireEvent.click(divertArrow("next"));
    expect(screen.getByText("Bengaluru Fresh Hub · 108 km")).toBeInTheDocument();
    fireEvent.click(divertArrow("next"));
    expect(screen.getByText("Original destination")).toBeInTheDocument();
    // The action flips to Restore at the end of the list.
    expect(screen.getByRole("button", { name: "Restore" })).toBeEnabled();

    // At the end: no wrap-around back to the first depot.
    fireEvent.click(divertArrow("next"));
    expect(screen.getByText("Original destination")).toBeInTheDocument();
    expect(divertArrow("next")).toBeDisabled();
  });

  it("cycles backward through the depots and stops at the first option", () => {
    renderBar({ divertOptions: divertOptionsFixture() });

    fireEvent.click(divertArrow("next")); // depot 2
    fireEvent.click(divertArrow("next")); // depot 3
    fireEvent.click(divertArrow("next")); // Original destination
    fireEvent.click(divertArrow("previous"));
    expect(screen.getByText("Bengaluru Fresh Hub · 108 km")).toBeInTheDocument();
    fireEvent.click(divertArrow("previous"));
    expect(screen.getByText("Chennai Central Cold Storage · 61 km")).toBeInTheDocument();
    fireEvent.click(divertArrow("previous"));
    expect(screen.getByText("Sriperumbudur Cold Store · 42 km")).toBeInTheDocument();

    // At the first option: no wrap-around to the end.
    fireEvent.click(divertArrow("previous"));
    expect(screen.getByText("Sriperumbudur Cold Store · 42 km")).toBeInTheDocument();
    expect(divertArrow("previous")).toBeDisabled();
  });

  it("Divert diverts to the selected depot; Restore restores the original destination", () => {
    const onDivert = vi.fn();
    const onRestoreRoute = vi.fn();
    renderBar({ onDivert, onRestoreRoute, divertOptions: divertOptionsFixture(), diversionActive: true });

    // Default selection: nearest depot → Divert.
    fireEvent.click(screen.getByRole("button", { name: "Divert" }));
    expect(onDivert).toHaveBeenCalledWith("Sriperumbudur Cold Store");
    expect(onRestoreRoute).not.toHaveBeenCalled();

    // Cycle to Original destination → Restore.
    fireEvent.click(divertArrow("next"));
    fireEvent.click(divertArrow("next"));
    fireEvent.click(divertArrow("next"));
    fireEvent.click(screen.getByRole("button", { name: "Restore" }));
    expect(onRestoreRoute).toHaveBeenCalledTimes(1);
    expect(onDivert).toHaveBeenCalledTimes(1);
  });

  it("hides the stepper when the simulation is not live", () => {
    const { unmount } = renderBar({ divertOptions: divertOptionsFixture() });
    expect(divertGroup()).toBeInTheDocument();
    unmount();

    renderBar({
      divertOptions: divertOptionsFixture(),
      simulationRunning: false,
      telemetryLive: false,
    });
    expect(screen.queryByText(/EMERGENCY DIVERT/i)).not.toBeInTheDocument();
  });

  it("hides the stepper when no depot options are loaded", () => {
    renderBar({ divertOptions: [] });
    expect(screen.queryByText(/EMERGENCY DIVERT/i)).not.toBeInTheDocument();
  });

  it("shows the diverting state while a diversion request is in flight", () => {
    renderBar({ divertOptions: divertOptionsFixture(), divertBusy: true });
    expect(screen.getByRole("button", { name: "Diverting…" })).toBeDisabled();
    // Arrows stay usable mid-flight? No — the whole stepper is inert.
    expect(divertArrow("next")).toBeDisabled();
  });

  it("borrows the attention cues: suggested glow and active border", () => {
    const { unmount } = renderBar({
      divertOptions: divertOptionsFixture(),
      divertSuggested: true,
    });
    expect(divertGroup()).toHaveClass("stepper-suggested");
    unmount();

    renderBar({
      divertOptions: divertOptionsFixture(),
      divertSuggested: true,
      diversionActive: true,
    });
    const group = screen.getByRole("group", { name: "Emergency Divert" });
    expect(group).toHaveClass("stepper-active");
    // An active diversion suppresses the suggested glow.
    expect(group).not.toHaveClass("stepper-suggested");
  });
});

describe("ControlBar Re-route stepper", () => {
  it("starts on Route 1 and cycles alternatives without looping", () => {
    renderBar({ routeOptions: routesFixture() });
    expect(screen.getByText("Route 1 (Primary) · 348 km")).toBeInTheDocument();

    fireEvent.click(routeArrow("next"));
    expect(screen.getByText("Alt 1 (+57 km) · 405 km")).toBeInTheDocument();
    fireEvent.click(routeArrow("next"));
    expect(screen.getByText("Alt 2 (+74 km) · 422 km")).toBeInTheDocument();

    // At the last alternative: no wrap-around.
    fireEvent.click(routeArrow("next"));
    expect(screen.getByText("Alt 2 (+74 km) · 422 km")).toBeInTheDocument();
    expect(routeArrow("next")).toBeDisabled();

    // And backward.
    fireEvent.click(routeArrow("previous"));
    expect(screen.getByText("Alt 1 (+57 km) · 405 km")).toBeInTheDocument();
  });

  it("applies the selected alternative via onApplyRoute(route_index, label)", () => {
    const onApplyRoute = vi.fn();
    renderBar({ routeOptions: routesFixture(), onApplyRoute });

    fireEvent.click(routeArrow("next")); // Alt 1
    fireEvent.click(screen.getByRole("button", { name: "Apply route" }));
    expect(onApplyRoute).toHaveBeenCalledWith(
      1,
      "Alt 1 (+57 km) · 405 km",
    );

    fireEvent.click(routeArrow("next")); // Alt 2
    fireEvent.click(screen.getByRole("button", { name: "Apply route" }));
    expect(onApplyRoute).toHaveBeenCalledWith(
      2,
      "Alt 2 (+74 km) · 422 km",
    );
  });

  it("mirrors the previewed road up for the map highlight", () => {
    const onRoutePreviewChange = vi.fn();
    renderBar({
      routeOptions: routesFixture(),
      onRoutePreviewChange,
    });

    fireEvent.click(routeArrow("next"));
    expect(onRoutePreviewChange).toHaveBeenCalledWith(1);
    fireEvent.click(routeArrow("next"));
    expect(onRoutePreviewChange).toHaveBeenCalledWith(2);
    fireEvent.click(routeArrow("previous"));
    expect(onRoutePreviewChange).toHaveBeenLastCalledWith(1);
  });

  it("disables both arrows when only the primary road exists", () => {
    renderBar({ routeOptions: [routesFixture()[0]] });
    expect(screen.getByText("Route 1 (Primary) · 348 km")).toBeInTheDocument();
    expect(routeArrow("previous")).toBeDisabled();
    expect(routeArrow("next")).toBeDisabled();
    expect(screen.getByText("Only 1 road route available")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Apply route" })).toBeEnabled();
  });

  it("hides the stepper when fewer than one road option is known", () => {
    renderBar({ routeOptions: [] });
    expect(screen.queryByText(/RE-ROUTE/i)).not.toBeInTheDocument();
  });

  it("shows the applying state while a route change is in flight", () => {
    renderBar({ routeOptions: routesFixture(), divertBusy: true });
    expect(screen.getByRole("button", { name: "Applying…" })).toBeDisabled();
  });
});

// Audit #1/#7: every run-dependent control keys off one unified gate —
// the explicit running state OR live telemetry observed after a reload.
describe("ControlBar run gating", () => {
  it("holds scenarios and Stop until the journey is live", () => {
    renderBar({ simulationRunning: false, telemetryLive: false });
    expect(screen.getByRole("button", { name: "Start simulation" })).toBeEnabled();
    expect(screen.getByRole("button", { name: "Fast-forward to destination" })).toBeDisabled();
    expect(screen.getByRole("button", { name: "Stop simulation" })).toBeDisabled();
    // Scenarios disrupt a live simulation: disabled before Start (#1).
    expect(screen.getByRole("button", { name: "Cooler failure" })).toBeDisabled();
    expect(screen.getByRole("button", { name: "Door opening" })).toBeDisabled();
  });

  it("unifies Start/Stop/Fast-forward/scenarios on live telemetry after a reload", () => {
    // Backend still simulating after a page refresh: telemetry observed,
    // explicit start state lost. All controls must agree (#7).
    renderBar({ simulationRunning: false, telemetryLive: true });
    expect(screen.getByRole("button", { name: "Start simulation" })).toBeDisabled();
    expect(screen.getByRole("button", { name: "Fast-forward to destination" })).toBeEnabled();
    expect(screen.getByRole("button", { name: "Stop simulation" })).toBeEnabled();
    expect(screen.getByRole("button", { name: "Cooler failure" })).toBeEnabled();
  });
});