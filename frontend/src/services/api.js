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
    throw error;
  }
  return response.json();
}

export function shipmentPath(shipmentId, suffix = "") {
  return `/api/shipments/${encodeURIComponent(shipmentId)}${suffix}`;
}
