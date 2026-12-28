import React from "react";
import { AlertPanel } from "./components/AlertPanel";
import { AuditCard } from "./components/AuditCard";
import { ControlBar } from "./components/ControlBar";
import { EnvironmentalStrip } from "./components/EnvironmentalStrip";
import { RiskPanel } from "./components/RiskPanel";
import { ShipmentMap } from "./components/ShipmentMap";
import { TelemetryCharts } from "./components/TelemetryCharts";
import { TelemetryOverview } from "./components/TelemetryOverview";
import { TrustFirewall } from "./components/TrustFirewall";
import { useDashboard } from "./hooks/useDashboard";
import "./styles.css";

export default function App() {
  const dashboard = useDashboard();

  return (
    <main className="control-room">
      <header className="topbar">
        <div>
          <p className="eyebrow">SPACE-CONNECTED COLD-CHAIN INTELLIGENCE</p>
          <h1>POLARIS <span>CONTROL ROOM</span></h1>
        </div>
        <div className="connection-stack" aria-live="polite">
          <ConnectionIndicator label="Telemetry" status={dashboard.telemetryStatus} />
          <ConnectionIndicator label="Alerts" status={dashboard.alertsSocketStatus} />
        </div>
      </header>

      {dashboard.error && <div className="notice notice-error" role="alert">{dashboard.error}</div>}
      {dashboard.notice && <div className="notice" role="status">{dashboard.notice}</div>}

      <ControlBar
        shipments={dashboard.shipments}
        selectedId={dashboard.selectedId}
        onSelect={dashboard.setSelectedId}
        onStart={dashboard.startSimulation}
        onStop={dashboard.stopSimulation}
        onScenario={dashboard.triggerScenario}
        simulationRunning={dashboard.simulationRunning}
        busy={dashboard.busy}
      />

      <EnvironmentalStrip data={dashboard.environmental} />

      <section className="primary-grid">
        <div className="main-column">
          <ShipmentMap
            shipment={dashboard.shipment}
            reading={dashboard.reading}
            risk={dashboard.risk}
          />
          <TelemetryCharts
            readings={dashboard.readings}
            safeRange={dashboard.shipment?.holdover_spec}
          />
        </div>
        <div className="side-column">
          <TelemetryOverview
            reading={dashboard.reading}
            safeRange={dashboard.shipment?.holdover_spec}
            holdoverRemaining={dashboard.holdoverRemaining}
          />
          <RiskPanel risk={dashboard.risk} recommendations={dashboard.recommendations} />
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
