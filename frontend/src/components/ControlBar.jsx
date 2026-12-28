import React, { useState } from "react";

const scenarios = [
  ["compressor_failure", "Cooler failure"],
  ["door_open", "Door opening"],
  ["weather_stress", "Weather stress"],
  ["sensor_tamper", "Sensor tamper"],
  ["signal_loss", "Signal loss"],
];

export function ControlBar({
  shipments,
  selectedId,
  onSelect,
  onStart,
  onStop,
  onScenario,
  onReset,
  onDivert,
  simulationRunning,
  telemetryLive,
  busy,
  resetBusy,
  divertBusy,
  divertSuggested,
  diversionActive,
}) {
  // Two-step confirmation so the destructive reset is never one stray click.
  const [confirming, setConfirming] = useState(false);
  const resetDisabled = busy || resetBusy;

  const confirmReset = async () => {
    setConfirming(false);
    if (onReset) await onReset();
  };

  return (
    <section className="control-bar panel">
      <label className="shipment-select">
        <span>ACTIVE SHIPMENT</span>
        <select
          aria-label="Shipment"
          value={selectedId}
          onChange={(event) => onSelect(event.target.value)}
          disabled={!shipments.length}
        >
          {!shipments.length && <option value="">No shipments available</option>}
          {shipments.map((item) => (
            <option key={item.shipment_id} value={item.shipment_id}>
              {item.shipment_id}
            </option>
          ))}
        </select>
      </label>
      <div className="control-actions">
        <button className="button button-primary" onClick={onStart} disabled={!selectedId || busy || simulationRunning}>
          Start simulation
        </button>
        <button className="button button-danger" onClick={onStop} disabled={!selectedId || busy || (!simulationRunning && !telemetryLive)}>
          Stop simulation
        </button>
        {/* Plan B (Patch #7): manual diversion to the nearest cold depot.
            Highlighted automatically when risk is high/critical or an
            equipment-failure / tamper alert is open; usable any time the
            simulation is live. */}
        <button
          className={[
            "button",
            "button-subtle",
            "plan-b",
            divertSuggested && !diversionActive ? "plan-b-suggested" : "",
            diversionActive ? "plan-b-active" : "",
          ].filter(Boolean).join(" ")}
          onClick={onDivert}
          disabled={!selectedId || divertBusy || (!simulationRunning && !telemetryLive)}
          title={
            diversionActive
              ? "A diversion is active — click again to re-divert to the nearest depot from the current position"
              : "Divert the live shipment to the nearest cold depot (Plan B)"
          }
        >
          {divertBusy
            ? "Diverting…"
            : diversionActive
              ? "Plan B active — re-divert"
              : "Plan B: Divert to nearest depot"}
        </button>
      </div>
      <div className="scenario-actions" aria-label="Demo scenarios">
        {scenarios.map(([id, label]) => (
          <button
            className="button button-subtle"
            key={id}
            onClick={() => onScenario(id)}
            disabled={!selectedId || busy}
          >
            {label}
          </button>
        ))}
        <div className="demo-reset" role="group" aria-label="Demo reset">
          {confirming ? (
            <>
              <span className="reset-confirm-text">Reset all demo data?</span>
              <button
                className="button button-danger"
                onClick={confirmReset}
                disabled={resetDisabled}
              >
                {resetBusy ? "Resetting…" : "Confirm reset"}
              </button>
              <button
                className="button button-subtle"
                onClick={() => setConfirming(false)}
                disabled={resetBusy || busy}
              >
                Cancel
              </button>
            </>
          ) : (
            <button
              className="button button-subtle"
              onClick={() => setConfirming(true)}
              disabled={resetDisabled}
            >
              Reset demo
            </button>
          )}
        </div>
      </div>
    </section>
  );
}
