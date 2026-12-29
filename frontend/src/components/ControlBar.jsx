import React, { useEffect, useState } from "react";

const scenarios = [
  ["compressor_failure", "Cooler failure"],
  ["door_open", "Door opening"],
  ["weather_stress", "Weather stress"],
  ["sensor_tamper", "Sensor tamper"],
  ["signal_loss", "Signal loss"],
];

// Emergency Divert always ends with this synthetic option: cycling right
// from the farthest depot lands on "Original destination" (Restore), and
// cycling left from there walks back through the depots.
const ORIGINAL_DESTINATION = { name: null, label: "Original destination" };

function formatKm(value) {
  const numeric = Number(value);
  return Number.isFinite(numeric) ? `${Math.round(numeric)} km` : null;
}

// "<Depot> · <X> km" for depots, plain label for the original destination.
function divertTargetLabel(option) {
  if (!option?.name) return ORIGINAL_DESTINATION.label;
  const km = formatKm(option.distance_km);
  return km ? `${option.name} · ${km}` : option.name;
}

// "Route 1 (Primary) · 348 km" / "Alt 1 (+57 km) · 405 km".
function routeTargetLabel(option) {
  if (!option) return "";
  const base = option.label || `Route ${option.route_index + 1}`;
  const delta = Number(option.delta_km);
  const deltaText =
    option.route_index > 0 && Number.isFinite(delta)
      ? ` (${delta > 0 ? "+" : ""}${Math.round(delta)} km)`
      : "";
  const km = formatKm(option.distance_km);
  return km ? `${base}${deltaText} · ${km}` : `${base}${deltaText}`;
}

export function ControlBar({
  shipments,
  selectedId,
  onSelect,
  onStart,
  onFastForward,
  onStop,
  onSpeedChange,
  journeySpeed = 1,
  onScenario,
  onReset,
  onDivert,
  onRestoreRoute,
  onApplyRoute,
  simulationRunning,
  journeyComplete,
  telemetryLive,
  busy,
  resetBusy,
  divertBusy,
  divertSuggested,
  diversionActive,
  divertOptions = [],
  routeOptions = [],
  onRoutePreviewChange,
  resetEpoch = 0,
}) {
  // Two-step confirmation so the destructive reset is never one stray click.
  const [confirming, setConfirming] = useState(false);
  // Stepper cursors: index into the divert choices / route options.
  const [divertIndex, setDivertIndex] = useState(0);
  const [routeIdx, setRouteIdx] = useState(0);

  // Reset stepper cursors on shipment switch or demo reset so a stale
  // "Original destination" / "Alt 1" selection never survives reset.
  useEffect(() => {
    setDivertIndex(0);
    setRouteIdx(0);
  }, [selectedId, resetEpoch]);
  const resetDisabled = busy || resetBusy;
  // Unified "is the backend simulating this shipment" truth (audit #1/#7):
  // the explicit start/stop state OR live telemetry observed for the
  // selection (covers a page reload while the engine keeps running). Every
  // run-dependent control — Start, Fast-forward, Stop, scenarios — keys off
  // this single gate so no button ever disagrees with another.
  const live = simulationRunning || telemetryLive;

  // Emergency Divert choices: depots nearest → farthest (backend order),
  // ending with "Original destination".
  const divertChoices = [...divertOptions, ORIGINAL_DESTINATION];
  const divertIdx = Math.min(Math.max(divertIndex, 0), divertChoices.length - 1);
  const selectedDivert = divertChoices[divertIdx];
  const atOriginal = !selectedDivert?.name;
  const divertControlsDisabled = !selectedId || !live || divertBusy || (atOriginal && !diversionActive);

  // Re-route choices: Route 1 (Primary) + OSRM alternatives.
  const routeIdxClamped = Math.min(
    Math.max(routeIdx, 0),
    Math.max(routeOptions.length - 1, 0),
  );
  const selectedRoute = routeOptions[routeIdxClamped];
  const singleRoad = routeOptions.length === 1;
  const routeControlsDisabled = !selectedId || !live || divertBusy;

  const confirmReset = async () => {
    setConfirming(false);
    if (onReset) await onReset();
  };

  const cycleDivert = (delta) => {
    setDivertIndex((current) =>
      Math.min(
        Math.max(current + delta, 0),
        divertChoices.length - 1,
      ),
    );
  };

  const cycleRoute = (delta) => {
    const next = Math.min(
      Math.max(routeIdxClamped + delta, 0),
      routeOptions.length - 1,
    );
    setRouteIdx(next);
    // Mirror the previewed road up to the map (route_index contract:
    // 0 = primary, 1..n = alternatives).
    if (onRoutePreviewChange && routeOptions[next]) {
      onRoutePreviewChange(routeOptions[next].route_index);
    }
  };

  const handleDivertAction = () => {
    if (divertControlsDisabled) return;
    if (atOriginal) {
      if (onRestoreRoute) onRestoreRoute();
    } else if (onDivert) {
      onDivert(selectedDivert.name);
    }
  };

  const handleApplyRoute = () => {
    if (routeControlsDisabled || !selectedRoute) return;
    if (onApplyRoute) onApplyRoute(selectedRoute.route_index, routeTargetLabel(selectedRoute));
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
        <button className="button button-primary" onClick={onStart} disabled={!selectedId || busy || live}>
          Start simulation
        </button>
        <button
          className="button button-subtle"
          onClick={onFastForward}
          disabled={!selectedId || busy || !live || journeyComplete}
        >
          Fast-forward to destination
        </button>
        <button className="button button-danger" onClick={onStop} disabled={!selectedId || busy || !live}>
          Stop simulation
        </button>
        <label className="speed-control" title="Adjust demo journey speed along the route">
          <span className="speed-control-label">
            DEMO SPEED <strong>{journeySpeed}×</strong>
          </span>
          <input
            type="range"
            min="1"
            max="1000"
            step="1"
            aria-label="Demo journey speed"
            value={journeySpeed}
            onChange={(event) => onSpeedChange && onSpeedChange(Number(event.target.value))}
            disabled={!selectedId || busy}
          />
        </label>
        {/* Emergency Divert (Patch #7 extension): ◀ cycle through the
            corridor depots — dynamically sorted nearest → farthest from
            the truck's live GPS — ending with "Original destination"
            (Restore). Highlighted automatically when risk is
            high/critical or an equipment-failure / tamper alert is open. */}
        {live && divertOptions.length > 0 && (
          <div
            className={[
              "stepper-group",
              "divert-stepper",
              divertSuggested && !diversionActive ? "stepper-suggested" : "",
              diversionActive ? "stepper-active" : "",
            ].filter(Boolean).join(" ")}
            role="group"
            aria-label="Emergency Divert"
          >
            <span className="stepper-caption">EMERGENCY DIVERT</span>
            <div className="stepper-row">
              <button
                type="button"
                className="stepper-arrow"
                aria-label="Previous divert option"
                onClick={() => cycleDivert(-1)}
                disabled={!selectedId || !live || divertBusy || divertIdx === 0}
              >
                ◀
              </button>
              <span className="stepper-target" title={divertTargetLabel(selectedDivert)}>
                {divertTargetLabel(selectedDivert)}
              </span>
              <button
                type="button"
                className="stepper-arrow"
                aria-label="Next divert option"
                onClick={() => cycleDivert(1)}
                disabled={
                  !selectedId ||
                  !live ||
                  divertBusy ||
                  divertIdx === divertChoices.length - 1
                }
              >
                ▶
              </button>
              <span className="stepper-count">{divertChoices.length} options</span>
            </div>
            <button
              type="button"
              className={[
                "button",
                atOriginal ? "button-subtle" : "button-warning",
              ].join(" ")}
              onClick={handleDivertAction}
              disabled={divertControlsDisabled}
              title={
                atOriginal
                  ? "Re-path from the current position back to the original destination"
                  : `Divert the live shipment to ${selectedDivert?.name || "the selected depot"}`
              }
            >
              {divertBusy
                ? atOriginal
                  ? "Restoring…"
                  : "Diverting…"
                : atOriginal
                  ? "Restore"
                  : "Divert"}
            </button>
          </div>
        )}
        {/* Re-route (Patch #7 extension): ◀ cycle the primary road and
            OSRM alternatives toward the original destination; the
            previewed road highlights on the map, Apply moves the truck
            onto it. Hidden entirely when no reroute data is loaded. */}
        {live && routeOptions.length >= 1 && (
          <div className="stepper-group reroute-stepper" role="group" aria-label="Re-route">
            <span className="stepper-caption">RE-ROUTE</span>
            <div className="stepper-row">
              <button
                type="button"
                className="stepper-arrow"
                aria-label="Previous route option"
                onClick={() => cycleRoute(-1)}
                disabled={!selectedId || !live || divertBusy || singleRoad || routeIdxClamped === 0}
              >
                ◀
              </button>
              <span className="stepper-target" title={routeTargetLabel(selectedRoute)}>
                {routeTargetLabel(selectedRoute)}
              </span>
              <button
                type="button"
                className="stepper-arrow"
                aria-label="Next route option"
                onClick={() => cycleRoute(1)}
                disabled={
                  !selectedId ||
                  !live ||
                  divertBusy ||
                  singleRoad ||
                  routeIdxClamped === routeOptions.length - 1
                }
              >
                ▶
              </button>
              {singleRoad && (
                <span className="stepper-note">Only 1 road route available</span>
              )}
            </div>
            <button
              type="button"
              className="button button-subtle"
              onClick={handleApplyRoute}
              disabled={routeControlsDisabled || !selectedRoute}
              title={
                selectedRoute
                  ? `Move the truck onto ${routeTargetLabel(selectedRoute)}`
                  : "No route available"
              }
            >
              {divertBusy ? "Applying…" : "Apply route"}
            </button>
          </div>
        )}
      </div>
      <div className="scenario-actions" aria-label="Demo scenarios">
        {scenarios.map(([id, label]) => (
          <button
            className="button button-subtle"
            key={id}
            onClick={() => onScenario(id)}
            // Scenarios disrupt a LIVE simulation (audit #1): gating them
            // on the run state keeps the 409 path out of the happy path.
            disabled={!selectedId || busy || !live}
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