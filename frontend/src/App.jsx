import { useEffect, useMemo, useState } from "react";
import { MapContainer, Marker, Polyline, Popup, TileLayer } from "react-leaflet";
import L from "leaflet";

const API_BASE = import.meta.env.VITE_API_BASE_URL || "";
const WS_BASE = import.meta.env.VITE_WS_BASE_URL ||
  `${window.location.protocol === "https:" ? "wss:" : "ws:"}//${window.location.host}`;

const scenarios = [
  ["compressor_failure", "Cooler failure"],
  ["weather_stress", "Weather stress"],
  ["sensor_tamper", "Sensor tamper"],
  ["signal_loss", "Signal loss"],
];

const truckIcon = L.divIcon({
  className: "truck-marker",
  html: "<span>TRUCK</span>",
  iconSize: [58, 30],
  iconAnchor: [29, 15],
});

function formatTemperature(value) {
  return value === undefined ? "--" : `${Number(value).toFixed(1)}°C`;
}

export default function App() {
  const [shipments, setShipments] = useState([]);
  const [selectedId, setSelectedId] = useState("");
  const [reading, setReading] = useState(null);
  const [alerts, setAlerts] = useState([]);
  const [auditStatus, setAuditStatus] = useState(null);
  const [message, setMessage] = useState("Loading dashboard...");

  useEffect(() => {
    fetch(`${API_BASE}/api/shipments`)
      .then((response) => {
        if (!response.ok) throw new Error("Unable to load shipments");
        return response.json();
      })
      .then((items) => {
        setShipments(items);
        setSelectedId(items[0]?.shipment_id || "");
        setMessage(items.length ? "Ready" : "No shipments available");
      })
      .catch((error) => setMessage(error.message));
  }, []);

  const shipment = useMemo(
    () => shipments.find((item) => item.shipment_id === selectedId),
    [shipments, selectedId],
  );

  useEffect(() => {
    if (!selectedId) return;

    fetch(`${API_BASE}/api/alerts?shipment_id=${selectedId}`)
      .then((response) => response.json())
      .then(setAlerts)
      .catch(() => setAlerts([]));

    const socket = new WebSocket(`${WS_BASE}/ws/shipments/${selectedId}`);
    socket.onopen = () => setMessage("Live telemetry connected");
    socket.onmessage = (event) => {
      const payload = JSON.parse(event.data);
      if (payload.type === "sensor_update") setReading(payload.data);
    };
    socket.onerror = () => setMessage("Telemetry connection unavailable");
    socket.onclose = () => setMessage("Telemetry connection closed");

    return () => socket.close();
  }, [selectedId]);

  async function startSimulation() {
    const response = await fetch(
      `${API_BASE}/api/simulation/start?shipment_id=${selectedId}`,
      { method: "POST" },
    );
    if (!response.ok) throw new Error("Unable to start simulation");
    setMessage("Simulation started");
  }

  async function triggerScenario(scenarioId) {
    const response = await fetch(`${API_BASE}/api/simulation/scenario`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ shipment_id: selectedId, scenario_id: scenarioId }),
    });
    if (!response.ok) throw new Error("Unable to trigger scenario");
    setMessage(`${scenarioId.replaceAll("_", " ")} triggered`);
  }

  async function verifyAudit() {
    const response = await fetch(`${API_BASE}/api/audit/verify`);
    const result = await response.json();
    setAuditStatus(result);
  }

  const route = shipment?.route?.length
    ? shipment.route
    : shipment
      ? [shipment.origin, shipment.destination]
      : [];
  const center = route[0] || { lat: 13.0827, lon: 80.2707 };

  return (
    <main>
      <header>
        <div>
          <p className="eyebrow">SPACE-CONNECTED COLD-CHAIN INTELLIGENCE</p>
          <h1>POLARIS Control Room</h1>
        </div>
        <span className={`status ${reading ? "live" : ""}`}>{message}</span>
      </header>

      <section className="toolbar">
        <label>
          Shipment
          <select value={selectedId} onChange={(event) => setSelectedId(event.target.value)}>
            {shipments.map((item) => (
              <option key={item.shipment_id} value={item.shipment_id}>
                {item.shipment_id}
              </option>
            ))}
          </select>
        </label>
        <button onClick={() => startSimulation().catch((error) => setMessage(error.message))}>
          Start simulation
        </button>
        <button onClick={verifyAudit}>Verify audit chain</button>
      </section>

      <section className="grid">
        <article className="map-panel">
          <MapContainer
            key={selectedId}
            center={[center.lat, center.lon]}
            zoom={6}
            scrollWheelZoom
          >
            <TileLayer
              attribution="&copy; OpenStreetMap contributors"
              url="https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png"
            />
            {route.length > 1 && (
              <Polyline
                positions={route.map((point) => [point.lat, point.lon])}
                pathOptions={{ color: "#4f46e5", weight: 5 }}
              />
            )}
            {reading?.location && (
              <Marker
                position={[reading.location.lat, reading.location.lon]}
                icon={truckIcon}
              >
                <Popup>Live truck position</Popup>
              </Marker>
            )}
          </MapContainer>
        </article>

        <aside>
          <article className="metric-card">
            <p>Internal temperature</p>
            <strong>{formatTemperature(reading?.temperature)}</strong>
            <span>Trust score: {reading?.trust_score ?? "--"} / 100</span>
          </article>
          <article className="metric-card">
            <p>Humidity</p>
            <strong>{reading ? `${reading.humidity.toFixed(1)}%` : "--"}</strong>
            <span>Sequence: {reading?.sequence_number ?? "--"}</span>
          </article>

          <article className="scenario-card">
            <h2>Demo scenarios</h2>
            {scenarios.map(([id, label]) => (
              <button key={id} onClick={() => triggerScenario(id).catch((error) => setMessage(error.message))}>
                {label}
              </button>
            ))}
          </article>

          <article className="alert-card">
            <h2>Active alerts</h2>
            {alerts.length === 0 && <p>No alerts recorded.</p>}
            {alerts.map((alert) => (
              <div key={alert.alert_id}>
                <strong>{alert.type.replaceAll("_", " ")}</strong>
                <p>{alert.message}</p>
              </div>
            ))}
          </article>

          {auditStatus && (
            <article className="audit-card">
              <h2>Audit verification</h2>
              <strong>{auditStatus.valid ? "VALID" : "BROKEN"}</strong>
              <p>{auditStatus.entries_checked} entries checked</p>
            </article>
          )}
        </aside>
      </section>
    </main>
  );
}
