import React, { useEffect, useMemo, useState } from "react";
import { AlertPanel } from "./components/AlertPanel";
import { AuditCard } from "./components/AuditCard";
import { AuthControl } from "./components/AuthControl";
import { ControlBar } from "./components/ControlBar";
import { EnvironmentalStrip } from "./components/EnvironmentalStrip";
import { JourneyProgress } from "./components/JourneyProgress";
import { RiskPanel } from "./components/RiskPanel";
import { ShipmentMap } from "./components/ShipmentMap";
import { TelemetryCharts } from "./components/TelemetryCharts";
import { TelemetryOverview } from "./components/TelemetryOverview";
import { TrustFirewall } from "./components/TrustFirewall";
import { useDashboard } from "./hooks/useDashboard";
import "./styles.css";

const themes = [
  ["light", "Light"],
  ["dark", "Dark"],
  ["terminal", "Hacker terminal"],
  ["aurora", "Aurora"],
];

export default function App() {
  const dashboard = useDashboard();
  const [theme, setTheme] = useState(() => {
    const savedTheme = window.localStorage.getItem("polaris-theme");
    return themes.some(([value]) => value === savedTheme) ? savedTheme : "light";
  });
  // Re-route stepper preview: the route_index currently highlighted on
  // the map (0 = primary, 1..n = alternatives; null = nothing previewed).
  const [routePreviewIndex, setRoutePreviewIndex] = useState(null);

  // A fresh shipment rebuilds the stepper context; never carry a stale
  // preview highlight across shipments.
  useEffect(() => {
    setRoutePreviewIndex(null);
  }, [dashboard.selectedId]);

  // Residual R1: allow Escape anywhere on the page to dismiss the arrival modal.
  useEffect(() => {
    if (dashboard.arrivalNotice?.shipmentId !== dashboard.selectedId) return undefined;
    const onKeyDown = (event) => {
      if (event.key === "Escape") dashboard.dismissArrivalNotice();
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [dashboard.arrivalNotice, dashboard.selectedId, dashboard.dismissArrivalNotice]);

  // Plan B (Patch #7): the divert button highlights itself automatically
  // when risk is high/critical or an equipment-failure / tamper alert is
  // still open — no external trigger involved.
  const planBSuggested = useMemo(() => {
    const level = String(dashboard.risk?.level || "").toLowerCase();
    if (level === "high" || level === "critical") return true;
    return dashboard.alerts.some(
      (alert) =>
        !alert.acknowledged &&
        ["equipment_failure", "tamper_detected"].includes(String(alert.type || "")),
    );
  }, [dashboard.risk, dashboard.alerts]);
  // Audit #4: only the initial shipment-list failure means the shipment
  // service is down. Action failures (buttons/scenarios) surface as inline
  // notices and must never flip the sidebar to "Service unavailable".
  const shipmentServiceUnavailable = Boolean(dashboard.loadError);
  const monitoringLabel = dashboard.telemetryStatus === "connected"
    ? "Live monitoring"
    : dashboard.telemetryStatus === "connecting" || dashboard.telemetryStatus === "reconnecting"
      ? "Reconnecting"
      : "Monitoring offline";

  useEffect(() => {
    document.documentElement.dataset.theme = theme;
    window.localStorage.setItem("polaris-theme", theme);
  }, [theme]);

  return (
    <div className="workspace-shell">
      <aside className="sidebar">
        <a className="brand-lockup" href="#overview" aria-label="POLARIS operations home">
          <span className="brand-mark" aria-hidden="true">P</span>
          <span className="brand-name">POLARIS<small>OPERATIONS</small></span>
        </a>
        <nav className="primary-nav" aria-label="Dashboard sections">
          <span className="nav-caption">WORKSPACE</span>
          <a className="nav-link nav-link-active" href="#overview" aria-current="page">
            <span className="nav-icon" aria-hidden="true">01</span>Overview
          </a>
          <a className="nav-link" href="#route">
            <span className="nav-icon" aria-hidden="true">02</span>Route &amp; environment
          </a>
          <a className="nav-link" href="#telemetry">
            <span className="nav-icon" aria-hidden="true">03</span>Telemetry
          </a>
          <span className="nav-caption nav-caption-spaced">GOVERNANCE</span>
          <a className="nav-link" href="#assurance">
            <span className="nav-icon" aria-hidden="true">04</span>Trust &amp; audit
          </a>
        </nav>
        <div className="sidebar-footer">
          <span className="sidebar-footer-label">LIVE DATA</span>
          <strong>{dashboard.loadError ? "Service unavailable" : dashboard.shipments.length ? "Connected" : "Waiting for data"}</strong>
          <p>{dashboard.loadError ? "Reconnect the shipment service to restore live operations." : "Shipment and telemetry updates appear here."}</p>
        </div>
      </aside>

      <main className="control-room" id="overview">
        <header className="topbar">
          <div className="breadcrumb"><span>Workspace</span><b>/</b><strong>Overview</strong></div>
          <div className="topbar-tools">
            <AuthControl
              user={dashboard.authUser}
              busy={dashboard.authBusy}
              error={dashboard.authError}
              onLogin={dashboard.login}
              onLogout={dashboard.logout}
            />
            <label className="theme-control">
              <span>THEME</span>
              <select aria-label="Color theme" value={theme} onChange={(event) => setTheme(event.target.value)}>
                {themes.map(([value, label]) => <option key={value} value={value}>{label}</option>)}
              </select>
            </label>
            <div className="connection-stack" aria-live="polite">
              <ConnectionIndicator label="Telemetry" status={dashboard.telemetryStatus} />
              <ConnectionIndicator label="Alerts" status={dashboard.alertsSocketStatus} />
              <QueueIndicator status={dashboard.queueStatus} />
            </div>
          </div>
        </header>

        <section className="page-intro">
          <div>
            <p className="eyebrow">COLD-CHAIN MONITORING</p>
            <h1>Operations overview</h1>
            <p>Shipment condition, route exposure, and data integrity in one place.</p>
          </div>
          <span className={`monitoring-label monitoring-${dashboard.telemetryStatus}`}><i aria-hidden="true" /> {monitoringLabel}</span>
        </section>

          {shipmentServiceUnavailable && (
            <div className="service-notice" role="alert">
              <span className="service-notice-mark" aria-hidden="true">!</span>
              <div>
                <strong>Shipment service unavailable</strong>
                <p>Live shipment data and controls will return when the service reconnects.</p>
              </div>
              <details><summary>Error details</summary><code>{dashboard.loadError}</code></details>
            </div>
          )}
          {dashboard.error && <div className="notice notice-error" role="alert">{dashboard.error}</div>}
        {dashboard.notice && <div className="notice" role="status">{dashboard.notice}</div>}

          {dashboard.arrivalNotice?.shipmentId === dashboard.selectedId && (
            <div
              className="status-overlay"
              onClick={(event) => {
                if (event.target === event.currentTarget) dashboard.dismissArrivalNotice();
              }}
              onKeyDown={(event) => {
                if (event.key === "Escape") dashboard.dismissArrivalNotice();
              }}
            >
              <div className="audit-cracker-stage" aria-hidden="true">
                {[
                  { id: "left", className: "cracker-burst cracker-burst-left" },
                  { id: "center", className: "cracker-burst cracker-burst-center" },
                  { id: "right", className: "cracker-burst cracker-burst-right" },
                ].map((burst) => (
                  <div key={burst.id} className={burst.className}>
                    {Array.from({ length: 16 }, (_, index) => {
                      const colors = ["#ff5f6d", "#ffc371", "#38ef7d", "#4facfe", "#f093fb", "#ffe66d", "#ff8c42", "#00f5d4"];
                      return (
                        <span
                          key={index}
                          className="cracker-particle"
                          style={{
                            "--cracker-angle": `${(360 / 16) * index}deg`,
                            "--cracker-distance": `${index % 2 === 0 ? 125 : 88}px`,
                            "--cracker-color": colors[(index + burst.id.length) % colors.length],
                            "--cracker-delay": `${(index % 4) * 0.04}s`,
                          }}
                        />
                      );
                    })}
                  </div>
                ))}
              </div>
              <section
                className="status-modal arrival-modal audit-modal-verified"
                role="dialog"
                aria-modal="true"
                aria-labelledby="arrival-dialog-title"
              >
                <p className="eyebrow">{dashboard.arrivalNotice.kind === "depot" ? "COLD DEPOT CHECKPOINT" : "DELIVERY CONFIRMATION"}</p>
                <div className="arrival-mark arrival-mark-burst" aria-hidden="true">✓</div>
                <h2 id="arrival-dialog-title">{dashboard.arrivalNotice.kind === "depot" ? "Cold depot reached" : "Destination reached"}</h2>
                <p className="arrival-banner">{dashboard.arrivalNotice.kind === "depot" ? "The shipment is continuing to its main destination." : "It has reached the destination successfully!"}</p>
                <p className="status-modal-copy">
                  Shipment <strong>{dashboard.arrivalNotice.shipmentId}</strong> has
                  {dashboard.arrivalNotice.kind === "depot" ? "has reached " : "successfully reached "}{dashboard.arrivalNotice.destination}.
                </p>
<<<<<<< HEAD
                <button
                  className="button button-primary"
                  onClick={dashboard.dismissArrivalNotice}
                >
                  {dashboard.arrivalNotice.kind === "depot" ? "Continue journey" : "Continue monitoring"}
                </button>
=======
                <div style={{ display: "flex", gap: "8px", justifyContent: "center", flexWrap: "wrap" }}>
                  <button
                    className="button button-primary"
                    onClick={dashboard.dismissArrivalNotice}
                  >
                    Continue monitoring
                  </button>
                  <button
                    className="button button-subtle"
                    onClick={() => {
                      dashboard.dismissArrivalNotice();
                      dashboard.startSimulation();
                    }}
                  >
                    Start new run
                  </button>
                </div>
>>>>>>> eec65343c2de99d5ce4377f715f2ae043d42c290fd53349d919fb3e92cbbe791
              </section>
            </div>
          )}

        <ControlBar
          shipments={dashboard.shipments}
          selectedId={dashboard.selectedId}
          onSelect={dashboard.setSelectedId}
          onStart={dashboard.startSimulation}
          onFastForward={dashboard.fastForwardJourney}
          onStop={dashboard.stopSimulation}
          onSpeedChange={dashboard.updateJourneySpeed}
          journeySpeed={dashboard.journeySpeed}
          onScenario={dashboard.triggerScenario}
          onReset={dashboard.resetDemo}
          onDivert={dashboard.divertToDepot}
          onRestoreRoute={dashboard.restoreRoute}
          onApplyRoute={dashboard.applyRoute}
          simulationRunning={dashboard.simulationRunning}
          journeyComplete={dashboard.telemetryLive && dashboard.reading?.route_progress >= 1}
          telemetryLive={dashboard.telemetryLive}
          busy={dashboard.busy}
          resetBusy={dashboard.resetBusy}
          divertBusy={dashboard.rerouteBusy}
          divertSuggested={planBSuggested}
          diversionActive={Boolean(dashboard.diversion)}
          divertOptions={dashboard.nearbyDepots}
          routeOptions={dashboard.routeOptions}
          onRoutePreviewChange={setRoutePreviewIndex}
          resetEpoch={dashboard.dataEpoch}
        />

        <JourneyProgress
          shipment={dashboard.shipment}
          reading={dashboard.reading}
          reroute={dashboard.rerouteOptions}
          diversion={dashboard.diversion}
          routeOverride={dashboard.routeOverride}
        />

        <EnvironmentalStrip data={dashboard.environmental} />

        <section className="workspace-grid" id="route" aria-label="Shipment route and status">
          <ShipmentMap
            theme={theme}
            shipment={dashboard.shipment}
            reading={dashboard.reading}
            risk={dashboard.risk}
            reroute={dashboard.rerouteOptions}
            alerts={dashboard.alerts}
            queueStatus={dashboard.queueStatus}
            diversion={dashboard.diversion}
            routeOverride={dashboard.routeOverride}
            previewedAlternativeIndex={
              Number.isFinite(routePreviewIndex) && routePreviewIndex >= 1
                ? routePreviewIndex
                : null
            }
          />
          <div className="side-column">
            <TelemetryOverview
              reading={dashboard.reading}
              safeRange={dashboard.shipment?.holdover_spec}
              holdoverRemaining={dashboard.holdoverRemaining}
            />
            <RiskPanel risk={dashboard.risk} recommendations={dashboard.recommendations} />
          </div>
        </section>

        <section className="dashboard-section" id="telemetry" aria-labelledby="telemetry-heading">
          <div className="section-heading">
            <div><p className="eyebrow">SHIPMENT PERFORMANCE</p><h2 id="telemetry-heading">Telemetry trends</h2></div>
            <span>Temperature &amp; humidity</span>
          </div>
          <TelemetryCharts
            readings={dashboard.readings}
            safeRange={dashboard.shipment?.holdover_spec}
          />
        </section>

        <section className="dashboard-section" id="assurance" aria-labelledby="assurance-heading">
          <div className="section-heading">
            <div><p className="eyebrow">VERIFICATION &amp; RESPONSE</p><h2 id="assurance-heading">Operational assurance</h2></div>
            <span>Trust, events &amp; audit</span>
          </div>
          <div className="assurance-grid">
          <TrustFirewall reading={dashboard.reading} readings={dashboard.readings} risk={dashboard.risk} />
          <AlertPanel
            alerts={dashboard.alerts}
            error={dashboard.alertError}
            onAcknowledge={dashboard.acknowledgeAlert}
            acknowledging={dashboard.acknowledging}
          />
          <AuditCard
            status={dashboard.auditStatus}
            busy={dashboard.auditBusy}
            onVerify={dashboard.verifyAudit}
          />
          </div>
        </section>
      </main>
    </div>
  );
}

function ConnectionIndicator({ label, status }) {
  const descriptions = {
    connected: "LIVE",
    connecting: "CONNECTING",
    reconnecting: "RECONNECTING",
    disconnected: "OFFLINE",
  };

  return (
    <span className={`connection connection-${status}`}>
      <i aria-hidden="true" />
      {label} {descriptions[status] || "OFFLINE"}
    </span>
  );
}

// Offline-queue badge (Phase 4): reuses the connection pill vocabulary so
// it inherits every theme. Sequence/total details live in the tooltip to
// keep the topbar uncluttered.
function QueueIndicator({ status }) {
  let stateClass = "";
  let text = "WAITING";
  if (status) {
    const queued = Number(status.queued_count) || 0;
    if (status.signal_loss_active) {
      stateClass = "connection-disconnected";
      text = `SIGNAL LOSS · ${queued} queued`;
    } else if (queued > 0) {
      stateClass = "connection-reconnecting";
      text = `SYNCING · ${queued} queued`;
    } else {
      stateClass = "connection-connected";
      text = "SYNCED";
    }
  }
  const details = [];
  if (status?.next_sequence_number != null) {
    details.push(`next sequence ${status.next_sequence_number}`);
  }
  if (status?.total_queued_all_shipments) {
    details.push(`${status.total_queued_all_shipments} queued overall`);
  }

  return (
    <span
      className={`connection ${stateClass}`.trim()}
      title={details.length ? details.join(" · ") : undefined}
    >
      <i aria-hidden="true" />
      Queue {text}
    </span>
  );
}
