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
  simulationRunning: false,
  telemetryLive: false,
  busy: false,
  resetBusy: false,
  divertBusy: false,
  divertSuggested: false,
  diversionActive: false,
};

function renderBar(overrides = {}) {
  const props = { ...baseProps, ...overrides };
  render(<ControlBar {...props} />);
  return props;
}

function planBButton() {
  return screen.getByRole("button", {
    name: /Plan B|Diverting/,
  });
}

describe("ControlBar Plan B diversion control", () => {
  it("renders the divert button, gated on a live simulation", () => {
    renderBar();
    const button = planBButton();
    expect(button).toHaveTextContent("Plan B: Divert to nearest depot");
    // Before start: disabled.
    expect(button).toBeDisabled();
  });

  it("enables after start (or once live telemetry is seen) and fires onDivert", () => {
    const onDivert = vi.fn();
    renderBar({ onDivert, simulationRunning: true });
    const button = planBButton();
    expect(button).toBeEnabled();
    fireEvent.click(button);
    expect(onDivert).toHaveBeenCalledTimes(1);
  });

  it("highlights automatically when a diversion is suggested", () => {
    renderBar({ simulationRunning: true, divertSuggested: true });
    expect(planBButton().className).toContain("plan-b-suggested");
  });

  it("shows the active state once a diversion succeeded", () => {
    renderBar({
      simulationRunning: true,
      diversionActive: true,
      divertSuggested: true, // suggested styling must not double up
    });
    const button = planBButton();
    expect(button).toHaveTextContent("Plan B active — re-divert");
    expect(button.className).toContain("plan-b-active");
    expect(button.className).not.toContain("plan-b-suggested");
    // Still clickable: re-diverting from the new position is allowed.
    expect(button).toBeEnabled();
  });

  it("shows a busy state while the reroute request is in flight", () => {
    renderBar({ simulationRunning: true, divertBusy: true });
    const button = planBButton();
    expect(button).toHaveTextContent("Diverting…");
    expect(button).toBeDisabled();
  });

  it("stays disabled without a selected shipment", () => {
    renderBar({ simulationRunning: true, selectedId: "" });
    expect(planBButton()).toBeDisabled();
  });
});
