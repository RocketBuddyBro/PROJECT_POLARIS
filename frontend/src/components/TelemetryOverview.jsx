import React from "react";

function formatTemperature(value) {
  return Number.isFinite(Number(value)) ? `${Number(value).toFixed(1)}°C` : "--";
}

function formatCountdown(seconds) {
  if (!Number.isFinite(seconds)) return "--";
  const minutes = Math.floor(seconds / 60);
  const remainingSeconds = seconds % 60;
  return `${String(minutes).padStart(2, "0")}:${String(remainingSeconds).padStart(2, "0")}`;
}

export function TelemetryOverview({ reading, safeRange, holdoverRemaining }) {
  const temp = reading?.temperature;
  const outside = Number.isFinite(Number(temp)) && safeRange &&
    (temp < safeRange.min_temp || temp > safeRange.max_temp);
  const stateClass = outside ? "state-danger" : reading ? "state-good" : "state-awaiting";

  return (
    <article className="panel overview-card">
      <div className="panel-heading">
        <div><p className="eyebrow">CARGO CONDITION</p><h2>Live telemetry</h2></div>
        <span className={`state-pill ${stateClass}`}>{outside ? "OUT OF RANGE" : reading ? "IN RANGE" : "AWAITING DATA"}</span>
      </div>
      <div className="metric-pair">
        <div><span>Temperature</span><strong>{formatTemperature(temp)}</strong></div>
        <div><span>Humidity</span><strong>{Number.isFinite(Number(reading?.humidity)) ? `${Number(reading.humidity).toFixed(1)}%` : "--"}</strong></div>
      </div>
      <div className="state-pair">
        <div><span>Compressor</span><strong>{reading?.compressor_status || "--"}</strong></div>
        <div><span>Door</span><strong>{reading?.door_state || "--"}</strong></div>
      </div>
      <div className="holdover-row">
        <span>Holdover remaining</span>
        <strong className={holdoverRemaining === 0 ? "text-danger" : ""}>
          {outside ? formatCountdown(holdoverRemaining) : reading ? "SAFE" : "--"}
        </strong>
      </div>
      <div className="reading-meta">
        <span>Trust {reading?.trust_score ?? "--"} / 100</span>
        <span>Sequence {reading?.sequence_number ?? "--"}</span>
      </div>
    </article>
  );
}
