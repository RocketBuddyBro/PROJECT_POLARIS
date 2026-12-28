import React from "react";

export function AlertPanel({ alerts, error, onAcknowledge, acknowledging }) {
  return (
    <article className="panel alert-panel">
      <div className="panel-heading">
        <div><p className="eyebrow">EVENT STREAM</p><h2>Live alerts</h2></div>
        <span className="count-badge">{alerts.filter((alert) => !alert.acknowledged).length} OPEN</span>
      </div>
      {error && <p className="inline-error" role="status">{error}</p>}
      {!alerts.length && <p className="muted-copy">No alerts recorded for this shipment.</p>}
      <div className="alert-list">
        {alerts.map((alert) => (
          <div className={`alert-item ${alert.acknowledged ? "alert-acknowledged" : ""}`} key={alert.alert_id}>
            <div className="alert-copy">
              <div className="alert-title-row">
                <strong>{String(alert.type || "alert").replaceAll("_", " ")}</strong>
                <span className={`severity severity-${String(alert.severity || "medium").toLowerCase()}`}>{alert.severity || "NOTICE"}</span>
              </div>
              <p>{alert.message || "No alert details provided."}</p>
              {alert.acknowledged && <span className="acknowledged-label">ACKNOWLEDGED</span>}
            </div>
            {!alert.acknowledged && (
              <button
                className="button button-subtle acknowledge-button"
                onClick={() => onAcknowledge(alert.alert_id)}
                disabled={acknowledging === alert.alert_id}
              >
                {acknowledging === alert.alert_id ? "Saving…" : "Acknowledge"}
              </button>
            )}
          </div>
        ))}
      </div>
    </article>
  );
}
