import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  fetchMe,
  getStoredToken,
  login as performLogin,
  logout as clearStoredToken,
  requestJson,
  resetDemo as performReset,
  shipmentPath,
  websocketUrl,
} from "../services/api";
import { useReconnectSocket } from "./useReconnectSocket";

const HISTORY_LIMIT = 60;

function sortReadings(readings) {
  return [...readings].sort(
    (left, right) => new Date(left.timestamp) - new Date(right.timestamp),
  ).slice(-HISTORY_LIMIT);
}

function riskFallback(reading, safeRange) {
  if (!reading || !safeRange) {
    return { level: "UNKNOWN", score: null, factors: [], source: "fallback" };
  }
  const outside = reading.temperature < safeRange.min_temp || reading.temperature > safeRange.max_temp;
  const score = outside ? Math.min(95, 55 + Math.abs(reading.temperature - (reading.temperature < safeRange.min_temp ? safeRange.min_temp : safeRange.max_temp)) * 8) : 8;
  return {
    level: outside ? (score >= 75 ? "HIGH" : "ELEVATED") : "LOW",
    score: Math.round(score),
    factors: outside ? ["Temperature is outside the cargo safe range"] : ["Temperature is currently within the cargo safe range"],
    source: "local estimate",
  };
}

function distanceKm(from, to) {
  const radians = (degrees) => (degrees * Math.PI) / 180;
  const latDelta = radians(to.lat - from.lat);
  const lonDelta = radians(to.lon - from.lon);
  const latFrom = radians(from.lat);
  const latTo = radians(to.lat);
  const haversine = Math.sin(latDelta / 2) ** 2 +
    Math.cos(latFrom) * Math.cos(latTo) * Math.sin(lonDelta / 2) ** 2;
  return 6371 * 2 * Math.atan2(Math.sqrt(haversine), Math.sqrt(1 - haversine));
}

function unwrapList(value) {
  if (Array.isArray(value)) return value;
  if (Array.isArray(value?.recommendations)) return value.recommendations;
  if (Array.isArray(value?.items)) return value.items;
  if (typeof value?.recommended_action === "string") {
    return [{
      action: value.recommended_action,
      source: "recommendation service",
      rationale: value.cited_evidence?.length
        ? `Evidence: ${value.cited_evidence.map((item) => item.id || item.category).join(", ")}`
        : undefined,
    }];
  }
  return value ? [value] : [];
}

export function useDashboard() {
  const [shipments, setShipments] = useState([]);
  const [selectedId, setSelectedId] = useState("");
  const [readings, setReadings] = useState([]);
  const [alerts, setAlerts] = useState([]);
  const [riskService, setRiskService] = useState(null);
  const [recommendations, setRecommendations] = useState(null);
  const [environmental, setEnvironmental] = useState(null);
  const [queueStatus, setQueueStatus] = useState(null);
  const [rerouteOptions, setRerouteOptions] = useState(null);
  const [auditStatus, setAuditStatus] = useState(null);
  const [arrivalNotice, setArrivalNotice] = useState(null);
  const [notice, setNotice] = useState("");
  const [error, setError] = useState("");
  const [alertError, setAlertError] = useState("");
  const [busy, setBusy] = useState(false);
  const [simulationRunning, setSimulationRunning] = useState(false);
  // True once live WS telemetry has arrived for the selected shipment.
  // The engine only emits readings while its simulation ticks, so this
  // keeps Stop available after a reload even when the explicit
  // start/stop state is unknown (Start stays gated on the action).
  const [wsTelemetrySeen, setWsTelemetrySeen] = useState(false);
  const [auditBusy, setAuditBusy] = useState(false);
  const [acknowledging, setAcknowledging] = useState("");
  const [holdoverRemaining, setHoldoverRemaining] = useState(null);
  const [authUser, setAuthUser] = useState(null);
  const [authEnabled, setAuthEnabled] = useState(false);
  const [authBusy, setAuthBusy] = useState(false);
  const [authError, setAuthError] = useState("");
  const [resetBusy, setResetBusy] = useState(false);
  // Bumped after a demo reset so the per-shipment effects refetch even when
  // the selected shipment id does not change.
  const [dataEpoch, setDataEpoch] = useState(0);
  const excursionStartedAt = useRef(null);
  const arrivalNotified = useRef(new Set());
  const currentReading = readings.at(-1) || null;
  const shipment = useMemo(
    () => shipments.find((item) => item.shipment_id === selectedId),
    [shipments, selectedId],
  );

  useEffect(() => {
    const location = currentReading?.location;
    const destination = shipment?.destination;
    if (
      !shipment ||
      currentReading?.shipment_id !== selectedId ||
      !wsTelemetrySeen ||
      !location ||
      !destination ||
      arrivalNotified.current.has(selectedId)
    ) return;
    if (distanceKm(location, destination) <= 0.05) {
      arrivalNotified.current.add(selectedId);
      setArrivalNotice({
        shipmentId: selectedId,
        destination: destination.name || "destination",
        timestamp: currentReading.timestamp,
      });
    }
  }, [currentReading, selectedId, shipment, wsTelemetrySeen]);

  const acceptReading = useCallback((reading) => {
    if (reading?.shipment_id !== selectedId) return;
    setWsTelemetrySeen(true);
    setReadings((current) => {
      if (current.some((item) => item.reading_id === reading.reading_id)) return current;
      return sortReadings([...current, reading]);
    });
  }, [selectedId]);

  const acceptAlert = useCallback((payload) => {
    if (payload?.type !== "new_alert" || !payload.data) return;
    if (payload.data.shipment_id !== selectedId) return;
    setAlerts((current) => [
      payload.data,
      ...current.filter((item) => item.alert_id !== payload.data.alert_id),
    ]);
  }, [selectedId]);

  const telemetryStatus = useReconnectSocket(
    selectedId ? websocketUrl(`/ws/shipments/${encodeURIComponent(selectedId)}`) : "",
    (payload) => {
      if (payload?.type === "sensor_update") acceptReading(payload.data);
    },
  );
  const alertsSocketStatus = useReconnectSocket(websocketUrl("/ws/alerts"), acceptAlert);

  useEffect(() => {
    let active = true;
    requestJson("/api/shipments")
      .then((items) => {
        if (!active) return;
        setShipments(items);
        setSelectedId((current) => current || items[0]?.shipment_id || "");
        setError("");
      })
      .catch((cause) => {
        if (active) setError(`Unable to load shipments: ${cause.message}`);
      });
    return () => { active = false; };
  }, []);

  // Restore a stored session on mount. A stale/expired token (401) is
  // cleared cleanly without breaking the dashboard; network failures keep
  // the token and simply leave the user signed out.
  useEffect(() => {
    let active = true;
    if (!getStoredToken()) return undefined;
    (async () => {
      try {
        const me = await fetchMe();
        if (!active) return;
        setAuthUser({ username: me.username, role: me.role });
        setAuthEnabled(Boolean(me.auth_enabled));
      } catch (cause) {
        if (!active) return;
        if (cause?.status === 401) {
          clearStoredToken();
          setAuthUser(null);
          setNotice("Session expired — please sign in again.");
        }
      }
    })();
    return () => { active = false; };
  }, []);

  useEffect(() => {
    if (!selectedId) return undefined;
    let active = true;
    setReadings([]);
    setAlerts([]);
    setRiskService(null);
    setRecommendations(null);
    setEnvironmental(null);
    setRerouteOptions(null);
    setAuditStatus(null);
    setAlertError("");
    setSimulationRunning(false);
    setWsTelemetrySeen(false);
    excursionStartedAt.current = null;

    const loadShipmentData = async () => {
      const results = await Promise.allSettled([
        requestJson(shipmentPath(selectedId, "/history?limit=100")),
        requestJson(`/api/alerts?shipment_id=${encodeURIComponent(selectedId)}`),
        requestJson(`${shipmentPath(selectedId, "/risk")}`),
        requestJson(`${shipmentPath(selectedId, "/recommendations")}`),
        requestJson(`/api/environmental/route/${encodeURIComponent(selectedId)}`),
        requestJson(shipmentPath(selectedId, "/reroute-options?max_alternatives=2")),
      ]);
      if (!active) return;
      if (results[0].status === "fulfilled") {
        const history = results[0].value?.readings || [];
        setReadings(sortReadings(history));
      }
      if (results[1].status === "fulfilled") setAlerts(results[1].value || []);
      else setAlertError("Unable to load alerts; retrying automatically.");
      setRiskService(results[2].status === "fulfilled" ? results[2].value : null);
      setRecommendations(results[3].status === "fulfilled" ? unwrapList(results[3].value) : null);
      setEnvironmental(results[4].status === "fulfilled" ? results[4].value : null);
      setRerouteOptions(results[5].status === "fulfilled" ? results[5].value : null);
    };

    loadShipmentData();
    const alertsTimer = window.setInterval(async () => {
      try {
        const latestAlerts = await requestJson(`/api/alerts?shipment_id=${encodeURIComponent(selectedId)}`);
        if (active) {
          setAlerts(latestAlerts || []);
          setAlertError("");
        }
      } catch {
        if (active) setAlertError("Unable to refresh alerts; the live stream may still update them.");
      }
    }, 12000);
    const intelligenceTimer = window.setInterval(async () => {
      const [riskResult, recommendationResult, environmentalResult, rerouteResult] = await Promise.allSettled([
        requestJson(shipmentPath(selectedId, "/risk")),
        requestJson(shipmentPath(selectedId, "/recommendations")),
        requestJson(`/api/environmental/route/${encodeURIComponent(selectedId)}`),
        requestJson(shipmentPath(selectedId, "/reroute-options?max_alternatives=2")),
      ]);
      if (!active) return;
      setRiskService(riskResult.status === "fulfilled" ? riskResult.value : null);
      setRecommendations(recommendationResult.status === "fulfilled" ? unwrapList(recommendationResult.value) : null);
      setEnvironmental(environmentalResult.status === "fulfilled" ? environmentalResult.value : null);
      setRerouteOptions(rerouteResult.status === "fulfilled" ? rerouteResult.value : null);
    }, 30000);

    return () => {
      active = false;
      window.clearInterval(alertsTimer);
      window.clearInterval(intelligenceTimer);
    };
  }, [selectedId, dataEpoch]);

  // Offline-queue badge (Phase 4): poll alongside telemetry and clean up
  // on unmount / shipment switch. A transient failure keeps the last
  // known status instead of flickering the badge.
  useEffect(() => {
    if (!selectedId) return undefined;
    let active = true;
    setQueueStatus(null);
    const loadQueueStatus = async () => {
      try {
        const status = await requestJson(shipmentPath(selectedId, "/queue-status"));
        if (active) setQueueStatus(status);
      } catch {
        // Keep the last known status; the badge simply holds.
      }
    };
    loadQueueStatus();
    const timer = window.setInterval(loadQueueStatus, 5000);
    return () => {
      active = false;
      window.clearInterval(timer);
    };
  }, [selectedId, dataEpoch]);

  useEffect(() => {
    const safeRange = shipment?.holdover_spec;
    if (!currentReading || !safeRange) {
      setHoldoverRemaining(null);
      return undefined;
    }
    const outside = currentReading.temperature < safeRange.min_temp ||
      currentReading.temperature > safeRange.max_temp;
    if (!outside) {
      excursionStartedAt.current = null;
      setHoldoverRemaining(null);
      return undefined;
    }
    if (excursionStartedAt.current === null) {
      const lastInRangeIndex = readings.findLastIndex((item) =>
        item.temperature >= safeRange.min_temp && item.temperature <= safeRange.max_temp,
      );
      const excursionReadings = readings.slice(lastInRangeIndex + 1);
      const firstExcursion = excursionReadings.find((item) =>
        item.temperature < safeRange.min_temp || item.temperature > safeRange.max_temp,
      );
      const historicalStart = firstExcursion?.timestamp
        ? new Date(firstExcursion.timestamp).getTime()
        : NaN;
      excursionStartedAt.current = Number.isFinite(historicalStart) ? historicalStart : Date.now();
    }
    const updateRemaining = () => {
      const elapsed = Math.floor((Date.now() - excursionStartedAt.current) / 1000);
      setHoldoverRemaining(Math.max(0, safeRange.max_excursion_time - elapsed));
    };
    updateRemaining();
    const timer = window.setInterval(updateRemaining, 1000);
    return () => window.clearInterval(timer);
  }, [currentReading, readings, shipment]);

  const risk = useMemo(() => {
    if (!riskService) return riskFallback(currentReading, shipment?.holdover_spec);
    const rawScore = riskService.score ?? riskService.risk_score ?? null;
    return {
      ...riskService,
      level: riskService.level || riskService.risk_level || riskService.overall_risk || "UNKNOWN",
      score: riskService.score !== undefined
        ? riskService.score
        : rawScore === null
          ? null
          : Math.round(Number(rawScore) <= 1 ? Number(rawScore) * 100 : Number(rawScore)),
      factors: riskService.factors || riskService.contributing_factors || [],
      source: "risk service",
    };
  }, [riskService, currentReading, shipment]);

  const displayedRecommendations = recommendations ?? (
    risk.level === "UNKNOWN"
      ? []
      : [{
          action: risk.level === "LOW"
            ? "Continue monitoring; cargo is currently within its safe range."
            : "Investigate the temperature excursion and consider rerouting to a verified cold depot.",
          source: "local estimate",
        }]
  );

  // Auth failure mapping for control actions: 401 means the session is
  // missing/expired (clear it and ask to sign in); 403 means the signed-in
  // role is too low (keep the session, explain the refusal).
  const recordAuthFailure = useCallback((cause) => {
    if (cause?.status === 401) {
      clearStoredToken();
      setAuthUser(null);
      setAuthEnabled(true);
    } else if (cause?.status === 403) {
      setAuthEnabled(true);
    }
  }, []);

  const authFailureText = useCallback((cause) => {
    if (cause?.status === 401) return "Sign in required";
    if (cause?.status === 403) return "Insufficient role for this action";
    return cause?.message || "Request failed";
  }, []);

  const runSimulationAction = useCallback(async (action, message, running) => {
    if (!selectedId) return;
    setBusy(true);
    setError("");
    setNotice("");
    try {
      await action();
      if (running !== undefined) setSimulationRunning(running);
      setNotice(message);
      return true;
    } catch (cause) {
      recordAuthFailure(cause);
      setError(authFailureText(cause));
      return false;
    } finally {
      setBusy(false);
    }
  }, [selectedId, recordAuthFailure, authFailureText]);

  const startSimulation = async () => {
    const started = await runSimulationAction(
      () => requestJson(`/api/simulation/start?shipment_id=${encodeURIComponent(selectedId)}`, { method: "POST" }),
      "Simulation started",
      true,
    );
    if (started) {
      // A fresh run starts at the origin. Drop the completed run's history so
      // the progress bar and map immediately reflect the new journey.
      setReadings([]);
      arrivalNotified.current.delete(selectedId);
      setArrivalNotice(null);
    }
  };
  const fastForwardJourney = () => runSimulationAction(
    async () => {
      const result = await requestJson(`/api/simulation/fast-forward?shipment_id=${encodeURIComponent(selectedId)}`, { method: "POST" });
      if (shipment?.destination) {
        arrivalNotified.current.add(selectedId);
        setArrivalNotice({
          shipmentId: selectedId,
          destination: shipment.destination.name || "destination",
          timestamp: new Date().toISOString(),
        });
      }
      return result;
    },
    "Demo journey fast-forwarded to destination",
  );
  const stopSimulation = () => runSimulationAction(
    () => requestJson(`/api/simulation/stop?shipment_id=${encodeURIComponent(selectedId)}`, { method: "POST" }),
    "Simulation stopped",
    false,
  );
  const triggerScenario = (scenarioId) => runSimulationAction(
    () => requestJson("/api/simulation/scenario", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ shipment_id: selectedId, scenario_id: scenarioId }),
    }),
    `${scenarioId.replaceAll("_", " ")} triggered`,
  );

  const acknowledgeAlert = async (alertId) => {
    setAcknowledging(alertId);
    setAlertError("");
    try {
      await requestJson(`/api/alerts/${encodeURIComponent(alertId)}/acknowledge`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ acknowledged_by: "POLARIS operator" }),
      });
      setAlerts((current) => current.map((alert) =>
        alert.alert_id === alertId
          ? { ...alert, acknowledged: true, acknowledged_by: "POLARIS operator" }
          : alert,
      ));
    } catch (cause) {
      recordAuthFailure(cause);
      setAlertError(authFailureText(cause));
    } finally {
      setAcknowledging("");
    }
  };

  const login = useCallback(async (username, password) => {
    setAuthBusy(true);
    setAuthError("");
    try {
      const data = await performLogin(username, password);
      const account = data?.user || {};
      setAuthUser({
        username: account.username || username,
        role: account.role || "",
      });
      setNotice(`Signed in as ${account.username || username} (${account.role || "user"}).`);
      return data;
    } catch (cause) {
      setAuthError(
        cause?.status === 401
          ? "Invalid username or password."
          : cause?.message || "Sign-in failed.",
      );
      throw cause;
    } finally {
      setAuthBusy(false);
    }
  }, []);

  const logout = useCallback(() => {
    clearStoredToken();
    setAuthUser(null);
    setNotice("Signed out.");
  }, []);

  // Demo reset (Pass 4): destructive server-side reseed. On success the
  // client wipes stale state (via the epoch-bumped effects), reloads the
  // reseeded shipment list, and re-selects cleanly. The 403 branch keeps
  // demo-mode-disabled distinct from an RBAC refusal.
  const resetDemo = useCallback(async () => {
    setResetBusy(true);
    setError("");
    setNotice("");
    try {
      const result = await performReset();
      arrivalNotified.current.clear();
      setArrivalNotice(null);
      const seeded = Number(result?.shipments_seeded);
      setNotice(Number.isFinite(seeded)
        ? `Demo reset — ${seeded} shipments seeded`
        : "Demo reset complete");
      setDataEpoch((current) => current + 1);
      try {
        const items = await requestJson("/api/shipments");
        setShipments(items);
        setSelectedId(items[0]?.shipment_id || "");
      } catch {
        // The reseeded list will be picked up by the next refresh; the
        // epoch bump already refetches the per-shipment data.
      }
    } catch (cause) {
      const detail = String(cause?.message || "");
      if (cause?.status === 401) {
        recordAuthFailure(cause);
        setError("Sign in required");
      } else if (cause?.status === 403 && /demo[_\s-]*mode/i.test(detail)) {
        // Server-side demo mode is off — surface the backend's message
        // verbatim instead of the RBAC notice.
        setError(detail);
      } else if (cause?.status === 403) {
        recordAuthFailure(cause);
        setError("Insufficient role for this action");
      } else {
        setError(detail || "Demo reset failed");
      }
    } finally {
      setResetBusy(false);
    }
  }, [recordAuthFailure]);

  const verifyAudit = async () => {
    setAuditBusy(true);
    setError("");
    try {
      setAuditStatus(await requestJson("/api/audit/verify"));
    } catch (cause) {
      setAuditStatus({ valid: false, entries_checked: 0, reason: cause.message, unavailable: true });
    } finally {
      setAuditBusy(false);
    }
  };

  const dismissArrivalNotice = useCallback(() => setArrivalNotice(null), []);

  return {
    shipments,
    selectedId,
    setSelectedId,
    shipment,
    readings,
    reading: currentReading,
    alerts,
    risk,
    recommendations: displayedRecommendations,
    environmental,
    queueStatus,
    rerouteOptions,
    auditStatus,
    arrivalNotice,
    dismissArrivalNotice,
    notice,
    error,
    alertError,
    busy,
    simulationRunning,
    telemetryLive: wsTelemetrySeen,
    auditBusy,
    acknowledging,
    holdoverRemaining,
    telemetryStatus,
    alertsSocketStatus,
    startSimulation,
    fastForwardJourney,
    stopSimulation,
    triggerScenario,
    acknowledgeAlert,
    verifyAudit,
    authUser,
    authEnabled,
    authBusy,
    authError,
    login,
    logout,
    resetBusy,
    resetDemo,
  };
}
