import React, { useEffect, useMemo, useRef, useState } from "react";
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
  ["ocean", "Ocean blue"],
  ["sunset", "Sunset"],
  ["christmas", "Christmas"],
  ["forest", "Forest"],
  ["autumn", "Autumn"],
];

const homeTabs = [
  ["overview", "Operations overview"],
  ["route", "Route & environment"],
  ["telemetry", "Telemetry"],
  ["assurance", "Assurance"],
];

export default function App() {
  const dashboard = useDashboard();
  const [theme, setTheme] = useState(() => {
    const savedTheme = window.localStorage.getItem("polaris-theme");
    return themes.some(([value]) => value === savedTheme) ? savedTheme : "light";
  });
  const [primaryView, setPrimaryView] = useState("home");
  const [homeTab, setHomeTab] = useState("overview");
  const [sidebarCollapsed, setSidebarCollapsed] = useState(
    () => window.localStorage.getItem("polaris-sidebar-collapsed") === "true",
  );
  const homeTabRefs = useRef({});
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

  useEffect(() => {
    window.localStorage.setItem("polaris-sidebar-collapsed", String(sidebarCollapsed));
  }, [sidebarCollapsed]);

  const selectPrimaryView = (view) => {
    setPrimaryView(view);
    if (view === "home") setHomeTab("overview");
  };

  const titleByView = {
    home: homeTabs.find(([value]) => value === homeTab)?.[1] || "Operations overview",
    account: "Account management",
    settings: "Settings",
  };

  return (
    <div className={`workspace-shell${sidebarCollapsed ? " sidebar-collapsed" : ""}`}>
      <aside className="sidebar" aria-label="Main navigation">
        <a
          className="brand-lockup"
          href="#home"
          aria-label="POLARIS operations home"
          onClick={() => selectPrimaryView("home")}
        >
          <span className="brand-mark" aria-hidden="true">P</span>
          <span className="brand-name">POLARIS<small>OPERATIONS</small></span>
        </a>
        <nav className="primary-nav" aria-label="Main sections">
          <span className="nav-caption">WORKSPACE</span>
          <button
            type="button"
            className={`nav-link ${primaryView === "account" ? "nav-link-active" : ""}`}
            aria-current={primaryView === "account" ? "page" : undefined}
            onClick={() => selectPrimaryView("account")}
            title="Account management"
          >
            <span className="nav-icon" aria-hidden="true">◎</span><span className="nav-label">Account management</span>
          </button>
          <button
            type="button"
            className={`nav-link ${primaryView === "settings" ? "nav-link-active" : ""}`}
            aria-current={primaryView === "settings" ? "page" : undefined}
            onClick={() => selectPrimaryView("settings")}
            title="Settings"
          >
            <span className="nav-icon" aria-hidden="true">⚙</span><span className="nav-label">Settings</span>
          </button>
          <button
            type="button"
            className={`nav-link ${primaryView === "home" ? "nav-link-active" : ""}`}
            aria-current={primaryView === "home" ? "page" : undefined}
            onClick={() => selectPrimaryView("home")}
            title="Home"
          >
            <span className="nav-icon" aria-hidden="true">⌂</span><span className="nav-label">Home</span>
          </button>
        </nav>
        <div className="sidebar-footer">
          <span className="sidebar-footer-label">LIVE DATA</span>
          <strong>{dashboard.loadError ? "Service unavailable" : dashboard.shipments.length ? "Connected" : "Waiting for data"}</strong>
          <p>{dashboard.loadError ? "Reconnect the shipment service to restore live operations." : "Shipment and telemetry updates appear here."}</p>
        </div>
        <button
          type="button"
          className="sidebar-toggle"
          aria-label={sidebarCollapsed ? "Show sidebar" : "Hide sidebar"}
          aria-expanded={!sidebarCollapsed}
          onClick={() => setSidebarCollapsed((collapsed) => !collapsed)}
        >
          <span aria-hidden="true">{sidebarCollapsed ? "›" : "‹"}</span>
          <span className="nav-label">{sidebarCollapsed ? "Expand menu" : "Hide menu"}</span>
        </button>
      </aside>

      <main className="control-room" id="home">
        <div className={`theme-atmosphere atmosphere-${theme}`} aria-hidden="true">
          {!(primaryView === "home" && homeTab === "route") &&
            ["christmas", "forest", "autumn"].includes(theme) &&
            Array.from({ length: 16 }, (_, index) => (
            <span
              key={index}
              style={{
                "--particle-x": `${(index * 37) % 100}%`,
                "--particle-delay": `${(index % 8) * -1.7}s`,
                "--particle-duration": `${12 + (index % 5) * 2}s`,
                "--particle-size": `${12 + (index % 4) * 3}px`,
              }}
            >
              {theme === "christmas" ? "❄" : theme === "forest" ? "🍃" : "🍂"}
            </span>
          ))}
        </div>
        <header className="topbar">
          <div className="breadcrumb"><span>Workspace</span><b>/</b><strong>{titleByView[primaryView]}</strong></div>
          <div className="topbar-tools">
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

        {primaryView === "home" && (
          <nav className="home-tabs" role="tablist" aria-label="Home dashboard sections">
            {homeTabs.map(([value, label]) => (
              <button
                key={value}
                type="button"
                role="tab"
                id={`home-tab-${value}`}
                aria-selected={homeTab === value}
                aria-controls={`home-panel-${value}`}
                className={`home-tab${homeTab === value ? " home-tab-active" : ""}`}
                tabIndex={homeTab === value ? 0 : -1}
                ref={(element) => { homeTabRefs.current[value] = element; }}
                onClick={() => setHomeTab(value)}
                onKeyDown={(event) => {
                  const currentIndex = homeTabs.findIndex(([tabValue]) => tabValue === value);
                  let nextIndex = currentIndex;
                  if (event.key === "ArrowRight") nextIndex = (currentIndex + 1) % homeTabs.length;
                  else if (event.key === "ArrowLeft") nextIndex = (currentIndex - 1 + homeTabs.length) % homeTabs.length;
                  else if (event.key === "Home") nextIndex = 0;
                  else if (event.key === "End") nextIndex = homeTabs.length - 1;
                  else return;
                  event.preventDefault();
                  const nextTab = homeTabs[nextIndex][0];
                  setHomeTab(nextTab);
                  homeTabRefs.current[nextTab]?.focus();
                }}
              >
                {label}
              </button>
            ))}
          </nav>
        )}

        <section className="page-intro">
          <div>
            <p className="eyebrow">COLD-CHAIN MONITORING</p>
            <h1>{titleByView[primaryView]}</h1>
            <p>{primaryView === "home"
              ? "Shipment condition, route exposure, and data integrity in one place."
              : primaryView === "account"
                ? "Manage your POLARIS identity and review shipment access."
                : "Adjust appearance and operational preferences."}</p>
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
                  Shipment <strong>{dashboard.arrivalNotice.shipmentId}</strong>{" "}
                  {dashboard.arrivalNotice.kind === "depot" ? "has reached " : "has successfully reached "}
                  {dashboard.arrivalNotice.destination}.
                </p>
                <div style={{ display: "flex", gap: "8px", justifyContent: "center", flexWrap: "wrap" }}>
                  <button
                    className="button button-primary"
                    onClick={dashboard.dismissArrivalNotice}
                  >
                    {dashboard.arrivalNotice.kind === "depot" ? "Continue journey" : "Continue monitoring"}
                  </button>
                  {dashboard.arrivalNotice.kind !== "depot" && (
                    <button
                      className="button button-subtle"
                      onClick={() => {
                        dashboard.dismissArrivalNotice();
                        dashboard.startSimulation();
                      }}
                    >
                      Start new run
                    </button>
                  )}
                </div>
              </section>
            </div>
          )}

        <section className="home-workspace" hidden={primaryView !== "home"}>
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

          <section
            id="home-panel-overview"
            role="tabpanel"
            aria-labelledby="home-tab-overview"
            hidden={homeTab !== "overview"}
            className="home-tab-panel"
          >
            {homeTab === "overview" && (
              <>
            <JourneyProgress
              shipment={dashboard.shipment}
              reading={dashboard.reading}
              reroute={dashboard.rerouteOptions}
              diversion={dashboard.diversion}
              routeOverride={dashboard.routeOverride}
            />
            <div className="overview-grid">
              <TelemetryOverview
                reading={dashboard.reading}
                safeRange={dashboard.shipment?.holdover_spec}
                holdoverRemaining={dashboard.holdoverRemaining}
              />
              <RiskPanel risk={dashboard.risk} recommendations={dashboard.recommendations} />
            </div>
              </>
            )}
          </section>

          <section
            id="home-panel-route"
            role="tabpanel"
            aria-labelledby="home-tab-route"
            hidden={homeTab !== "route"}
            className="home-tab-panel"
          >
            {homeTab === "route" && (
              <>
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
                depotReached={dashboard.depotReached}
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
              </>
            )}
          </section>

          <section
            id="home-panel-telemetry"
            role="tabpanel"
            aria-labelledby="home-tab-telemetry"
            hidden={homeTab !== "telemetry"}
            className="home-tab-panel"
          >
            {homeTab === "telemetry" && (
              <>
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
              </>
            )}
          </section>

          <section
            id="home-panel-assurance"
            role="tabpanel"
            aria-labelledby="home-tab-assurance"
            hidden={homeTab !== "assurance"}
            className="home-tab-panel"
          >
            {homeTab === "assurance" && (
              <>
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
              </>
            )}
          </section>
        </section>

        {primaryView === "account" && (
          <section className="account-view" aria-labelledby="account-heading">
          <div className="view-heading">
            <p className="eyebrow">IDENTITY &amp; ACCESS</p>
            <h2 id="account-heading">Your account</h2>
            <p>Sign in to view your account details and shipment access.</p>
          </div>
          {dashboard.authUser ? (
            <div className="account-grid">
              <section className="panel account-card">
                <div className="section-heading">
                  <div><p className="eyebrow">SIGNED-IN PROFILE</p><h2>Account information</h2></div>
                  <AuthControl
                    user={dashboard.authUser}
                    busy={dashboard.authBusy}
                    error={dashboard.authError}
                    onLogin={dashboard.login}
                    onLogout={dashboard.logout}
                  />
                </div>
                <dl className="account-details">
                  <div><dt>Username</dt><dd>{dashboard.authUser.username || "—"}</dd></div>
                  <div><dt>Role</dt><dd>{dashboard.authUser.role || "Not specified"}</dd></div>
                  <div><dt>Identity provider</dt><dd>{dashboard.authUser.issuer || "Not specified"}</dd></div>
                  <div><dt>Authentication</dt><dd>{dashboard.authEnabled ? "Enabled" : "Not enabled"}</dd></div>
                  <div><dt>Session expires</dt><dd>{dashboard.authUser.expires_at || "Not reported"}</dd></div>
                </dl>
              </section>
              <section className="panel account-card">
                <div className="section-heading">
                  <div><p className="eyebrow">WORKSPACE SHIPMENTS</p><h2>Available shipments</h2></div>
                  <span>{dashboard.shipments.length} {dashboard.shipments.length === 1 ? "shipment" : "shipments"}</span>
                </div>
                <p className="account-access-note">These shipments are currently available in this workspace.</p>
                {dashboard.shipments.length ? (
                  <ul className="shipment-access-list">
                    {dashboard.shipments.map((item) => (
                      <li key={item.shipment_id}>
                        <strong>{item.shipment_id}</strong>
                        <span>{item.origin?.name || "Origin"} <i aria-hidden="true">→</i> {item.destination?.name || "Destination"}</span>
                      </li>
                    ))}
                  </ul>
                ) : (
                  <p className="muted-copy">No shipments are currently available to this session.</p>
                )}
              </section>
            </div>
          ) : (
            <section className="panel sign-in-card">
              <div className="account-empty-mark" aria-hidden="true">◎</div>
              <div>
                <h2>Sign in to POLARIS</h2>
                <p>Your profile and shipment access will appear here after you sign in.</p>
              </div>
              <AuthControl
                user={dashboard.authUser}
                busy={dashboard.authBusy}
                error={dashboard.authError}
                onLogin={dashboard.login}
                onLogout={dashboard.logout}
              />
            </section>
          )}
          </section>
        )}

        {primaryView === "settings" && (
          <section className="settings-view" aria-labelledby="settings-heading">
          <div className="view-heading">
            <p className="eyebrow">PREFERENCES</p>
            <h2 id="settings-heading">Workspace settings</h2>
            <p>Changes here use the same controls and live state as the operations workspace.</p>
          </div>
          <div className="settings-grid">
            <section className="panel settings-card">
              <div className="settings-card-copy">
                <p className="eyebrow">APPEARANCE</p>
                <h2>Workspace theme</h2>
                <p>Choose a color palette and its ambient visual effect.</p>
              </div>
              <label className="settings-field">
                <span>Color theme</span>
                <select aria-label="Settings color theme" value={theme} onChange={(event) => setTheme(event.target.value)}>
                  {themes.map(([value, label]) => <option key={value} value={value}>{label}</option>)}
                </select>
              </label>
            </section>
            <section className="panel settings-card">
              <div className="settings-card-copy">
                <p className="eyebrow">OPERATIONS</p>
                <h2>Active shipment</h2>
                <p>Choose which shipment the dashboard monitors and controls.</p>
              </div>
              <label className="settings-field">
                <span>Shipment</span>
                <select
                  aria-label="Settings shipment"
                  value={dashboard.selectedId}
                  onChange={(event) => dashboard.setSelectedId(event.target.value)}
                  disabled={!dashboard.shipments.length}
                >
                  {!dashboard.shipments.length && <option value="">No shipments available</option>}
                  {dashboard.shipments.map((item) => (
                    <option key={item.shipment_id} value={item.shipment_id}>{item.shipment_id}</option>
                  ))}
                </select>
              </label>
            </section>
            <section className="panel settings-card">
              <div className="settings-card-copy">
                <p className="eyebrow">SIMULATION</p>
                <h2>Journey speed</h2>
                <p>Adjust the demo journey playback speed along the route.</p>
              </div>
              <label className="settings-field settings-speed">
                <span>Demo speed <strong>{dashboard.journeySpeed}×</strong></span>
                <input
                  type="range"
                  min="1"
                  max="1000"
                  step="1"
                  aria-label="Settings demo journey speed"
                  value={dashboard.journeySpeed}
                  onChange={(event) => dashboard.updateJourneySpeed(Number(event.target.value))}
                  disabled={!dashboard.selectedId || dashboard.busy}
                />
              </label>
            </section>
            <section className="panel settings-card">
              <div className="settings-card-copy">
                <p className="eyebrow">NAVIGATION</p>
                <h2>Sidebar visibility</h2>
                <p>Collapse the navigation to give the workspace more room.</p>
              </div>
              <button
                type="button"
                className="button button-subtle"
                aria-label={sidebarCollapsed ? "Expand sidebar from settings" : "Collapse sidebar from settings"}
                onClick={() => setSidebarCollapsed((collapsed) => !collapsed)}
              >
                {sidebarCollapsed ? "Expand navigation" : "Collapse navigation"}
              </button>
            </section>
          </div>
          </section>
        )}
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
