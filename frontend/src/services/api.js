const API_BASE = import.meta.env.VITE_API_BASE_URL || "";
const WS_BASE = import.meta.env.VITE_WS_BASE_URL ||
  `${window.location.protocol === "https:" ? "wss:" : "ws:"}//${window.location.host}`;

export function apiUrl(path) {
  return `${API_BASE}${path}`;
}

export function websocketUrl(path) {
  return `${WS_BASE}${path}`;
}

export async function requestJson(path, options) {
  const response = await fetch(apiUrl(path), options);
  if (!response.ok) {
    const error = new Error(`Request failed (${response.status}): ${path}`);
    error.status = response.status;
    try {
      // FastAPI error bodies carry a human-readable `detail` string
      // (e.g. "Shipment not found"); surface it instead of the generic text.
      const body = await response.json();
      if (body && typeof body.detail === "string" && body.detail) {
        error.message = `${body.detail} (${response.status})`;
      }
    } catch {
      // Non-JSON error body: keep the generic message.
    }
    throw error;
  }
  return response.json();
}

export function shipmentPath(shipmentId, suffix = "") {
  return `/api/shipments/${encodeURIComponent(shipmentId)}${suffix}`;
}
