const API_BASE = import.meta.env.VITE_API_BASE_URL || "";
const WS_BASE = import.meta.env.VITE_WS_BASE_URL ||
  `${window.location.protocol === "https:" ? "wss:" : "ws:"}//${window.location.host}`;

// Bearer token for the Phase 4 auth layer. localStorage can throw in
// restricted environments (private mode, embedded webviews), so every
// access is guarded and degrades to a signed-out session.
const TOKEN_STORAGE_KEY = "polaris_auth_token";

export function getStoredToken() {
  try {
    return window.localStorage.getItem(TOKEN_STORAGE_KEY);
  } catch {
    return null;
  }
}

export function storeToken(token) {
  try {
    if (token) window.localStorage.setItem(TOKEN_STORAGE_KEY, token);
    else window.localStorage.removeItem(TOKEN_STORAGE_KEY);
  } catch {
    // Best effort: the session simply will not persist.
  }
}

export function logout() {
  storeToken(null);
}

export function apiUrl(path) {
  return `${API_BASE}${path}`;
}

export function websocketUrl(path) {
  return `${WS_BASE}${path}`;
}

export async function requestJson(path, options = {}) {
  // Attach the bearer token automatically when a session exists.
  const token = getStoredToken();
  const headers = new Headers(options.headers || undefined);
  if (token && !headers.has("Authorization")) {
    headers.set("Authorization", `Bearer ${token}`);
  }
  const response = await fetch(apiUrl(path), { ...options, headers });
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

// --- Phase 4 auth helpers ------------------------------------------------

// Exchange demo credentials for an HS256 JWT-compatible token and persist it.
export async function login(username, password) {
  const data = await requestJson("/api/auth/login", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ username, password }),
  });
  if (data?.access_token) storeToken(data.access_token);
  return data;
}

// Identify the caller from the stored token (works regardless of AUTH_ENABLED).
export async function fetchMe() {
  return requestJson("/api/auth/me");
}

// Destructive demo reset (Pass 4). Requires DEMO_MODE=true on the server
// and the admin role when AUTH_ENABLED=true; 403 covers both cases and the
// dashboard distinguishes them by the error detail.
export async function resetDemo() {
  return requestJson("/api/demo/reset", { method: "POST" });
}

// Plan B (Patch #7): divert the live shipment to the nearest cold depot
// (or re-path via alternative_route). Operator-gated like the other
// simulation control actions; 409 when the simulation is not running.
export async function rerouteShipment(shipmentId, payload = {}) {
  return requestJson(shipmentPath(shipmentId, "/reroute"), {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
}

export function shipmentPath(shipmentId, suffix = "") {
  return `/api/shipments/${encodeURIComponent(shipmentId)}${suffix}`;
}
