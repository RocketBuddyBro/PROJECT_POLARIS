import React from "react";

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
  simulationRunning,
  telemetryLive,
  busy,
}) {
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
      </div>
    </section>
  );
}
