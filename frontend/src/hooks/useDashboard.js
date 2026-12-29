import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  fetchMe,
  getStoredToken,
  login as performLogin,
  logout as clearStoredToken,
  requestJson,
  resetDemo as performReset,
  rerouteShipment,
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

// The intelligence endpoints answer with {"status": "idle"} until the
// first telemetry tick (a normal state, not a failure). Treat that like
// "no data" so the UI falls back to the local estimate instead of
// rendering an empty service payload.
function unwrapIntelligence(value) {
  return value && value.status === "idle" ? null : value;
}

// Arrival-dismissal ledger (audit #2): the celebration modal is recorded in
// sessionStorage once per shipment so a page refresh after arrival never
// re-traps the operator behind the full-screen overlay. Cleared on a fresh
// Start and on demo reset. sessionStorage can throw in restricted
// environments, so every access is guarded like the token storage.
const ARRIVAL_DISMISSAL_KEY = "polaris_arrival_dismissed";

function readArrivalDismissals() {
  try {
    const raw = window.sessionStorage.getItem(ARRIVAL_DISMISSAL_KEY);
    const parsed = raw ? JSON.parse(raw) : null;
    return parsed && typeof parsed === "object" && !Array.isArray(parsed)
      ? parsed
      : {};
  } catch {
    return {};
  }
}

function writeArrivalDismissals(map) {
  try {
    window.sessionStorage.setItem(ARRIVAL_DISMISSAL_KEY, JSON.stringify(map));
  } catch {
    // Best effort: the celebration may repeat after a refresh.
  }
}

function clearArrivalDismissal(shipmentId) {
  const dismissals = readArrivalDismissals();
  if (dismissals[shipmentId] !== undefined) {
    delete dismissals[shipmentId];
    writeArrivalDismissals(dismissals);
  }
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
  // Plan B (Patch #7): the latest successful diversion response, used to
  // override the map's drawn route. Cleared on shipment switch, start,
  // stop, and demo reset.
  const [diversion, setDiversion] = useState(null);
  // Depot-checkpoint rule (hazard beacons): once the truck has reached its
  // diversion depot the cargo is safe — the refrigeration-failure sign stays
  // off for the rest of the journey. Cleared on a fresh start, demo reset,
  // or shipment switch.
  const [depotReached, setDepotReached] = useState(false);
  // Emergency Divert / Re-route (Patch #7 extension): corridor depots
  // sorted nearest → farthest from the truck's live position, and the
  // latest applied Re-route/Restore response (overrides the drawn route
  // on the map without the depot-diversion styling).
  const [nearbyDepots, setNearbyDepots] = useState([]);
  const [routeOverride, setRouteOverride] = useState(null);
  const [rerouteBusy, setRerouteBusy] = useState(false);
  const [auditStatus, setAuditStatus] = useState(null);
  const [arrivalNotice, setArrivalNotice] = useState(null);
  const [journeySpeed, setJourneySpeed] = useState(1);
  const [notice, setNotice] = useState("");
  // Load failures (initial shipment fetch) stay separate from action
  // failures (buttons/scenarios) so a single bad click never makes the
  // sidebar claim the shipment service is down (audit #4).
  const [loadError, setLoadError] = useState("");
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
  const selectedIdRef = useRef(selectedId);
  const speedDebounce = useRef(null);
  const lastSentSpeed = useRef(1);
  const intelligenceInFlight = useRef(false);
  const intelligenceRefreshQueued = useRef(false);
  const intelligenceRefreshTimer = useRef(null);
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
      arrivalNotified.current.has(selectedId) ||
      // Already celebrated-and-dismissed in this session (audit #2): a
      // refresh post-arrival must not re-open the blocking overlay.
      readArrivalDismissals()[selectedId]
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

  // Engine-originated stop (arrival auto-stop): the backend retires the
  // simulation itself once the truck reaches the destination and sends
  // this frame on the shipment's own channel, right after the final
  // reading. Mirror the manual-stop bookkeeping so the unified gate
  // (audit #1/#7) falls back to Start without a Stop round-trip. The
  // completed journey and any diversion overlay stay on screen; a fresh
  // Start clears them.
  const acceptSimulationStop = useCallback((data) => {
    if (data?.shipment_id !== selectedId) return;
    setSimulationRunning(false);
    setWsTelemetrySeen(false);
    setNotice(
      data?.reason === "arrival"
        ? "Journey complete — simulation stopped at destination"
        : "Simulation stopped",
    );
  }, [selectedId]);

  const acceptDepotReached = useCallback((data) => {
    if (data?.shipment_id !== selectedId) return;
    setDepotReached(true);
    setArrivalNotice({
      shipmentId: selectedId,
      destination: data.depot_name || "the cold depot",
      kind: "depot",
      timestamp: data.timestamp,
    });
    setNotice(`Cold depot reached — waiting to continue to ${data.destination}`);
  }, [selectedId]);

  const acceptTruckProgress = useCallback((data) => {
    if (data?.shipment_id !== selectedId || !data.location) return;
    setReadings((current) => {
      const latest = current.at(-1);
      const progressReading = {
        ...(latest || { shipment_id: selectedId }),
        reading_id: latest?.reading_id || `truck-progress-${selectedId}`,
        // Keep the sensor timestamp untouched: route position can be current
        // even when the sensor feed is offline.
        timestamp: latest?.timestamp || data.timestamp || new Date().toISOString(),
        route_updated_at: data.timestamp,
        location: data.location,
        route_progress: data.route_progress,
        ...(data.door_state ? { door_state: data.door_state } : {}),
      };
      return latest
        ? sortReadings([...current.slice(0, -1), progressReading])
        : [progressReading];
    });
  }, [selectedId]);

  // Intelligence refresh (audit #8): risk/recommendations otherwise move on
  // a 30 s poll, which lags behind live alerts by up to half a minute. A
  // new alert over the alerts WebSocket means the assessment just changed,
  // so pull it immediately instead of waiting for the timer.
  useEffect(() => {
    selectedIdRef.current = selectedId;
  }, [selectedId]);
  const refreshIntelligence = useCallback(async () => {
    const id = selectedIdRef.current;
    if (!id) return;
    if (intelligenceInFlight.current) {
      intelligenceRefreshQueued.current = true;
      return;
    }
    intelligenceInFlight.current = true;
    try {
      const [riskResult, recommendationResult, environmentalResult, rerouteResult, depotsResult] =
        await Promise.allSettled([
          requestJson(shipmentPath(id, "/risk")),
          requestJson(shipmentPath(id, "/recommendations")),
          requestJson(`/api/environmental/route/${encodeURIComponent(id)}`),
          requestJson(shipmentPath(id, "/reroute-options?max_alternatives=2")),
          requestJson(shipmentPath(id, "/nearby-depots")),
        ]);
      if (selectedIdRef.current !== id) return;
      const riskValue =
        riskResult.status === "fulfilled" ? unwrapIntelligence(riskResult.value) : null;
      setRiskService(riskValue);
      const recValue =
        recommendationResult.status === "fulfilled" ? unwrapIntelligence(recommendationResult.value) : null;
      setRecommendations(recValue === null ? null : unwrapList(recValue));
      setEnvironmental(
        environmentalResult.status === "fulfilled" ? environmentalResult.value : null,
      );
      setRerouteOptions(
        rerouteResult.status === "fulfilled" ? rerouteResult.value : null,
      );
      setNearbyDepots(
        depotsResult.status === "fulfilled" ? (depotsResult.value?.depots || []) : [],
      );
    } finally {
      intelligenceInFlight.current = false;
      if (intelligenceRefreshQueued.current) {
        intelligenceRefreshQueued.current = false;
        window.setTimeout(() => refreshIntelligence(), 0);
      }
    }
  }, []);

  useEffect(() => () => {
    if (intelligenceRefreshTimer.current) {
      window.clearTimeout(intelligenceRefreshTimer.current);
    }
  }, []);

  const acceptAlert = useCallback((payload) => {
    if (payload?.type !== "new_alert" || !payload.data) return;
    if (payload.data.shipment_id !== selectedId) return;
    setAlerts((current) => [
      payload.data,
      ...current.filter((item) => item.alert_id !== payload.data.alert_id),
    ]);
    // The alert is a fresh signal from the intelligence pipeline: refetch
    // the assessment now rather than on the next 30 s tick (audit #8).
    refreshIntelligence();
  }, [selectedId, refreshIntelligence]);

  const telemetryStatus = useReconnectSocket(
    selectedId ? websocketUrl(`/ws/shipments/${encodeURIComponent(selectedId)}`) : "",
    (payload) => {
      if (payload?.type === "sensor_update") acceptReading(payload.data);
      else if (payload?.type === "simulation_stopped") acceptSimulationStop(payload.data);
      else if (payload?.type === "depot_reached") acceptDepotReached(payload.data);
      else if (payload?.type === "truck_progress") acceptTruckProgress(payload.data);
    },
  );
  const alertsSocketStatus = useReconnectSocket(websocketUrl("/ws/alerts"), acceptAlert);

  useEffect(() => {
    let active = true;
    requestJson("/api/shipments")
      .then((items) => {
        if (!active) return;
        setShipments(items);
        // Default to the vaccine corridor when seeded (audit #23): the demo
        // narrative and the e2e suite both centre on VAC-CHN-BLR-001; fall
        // back to the first seeded shipment for other seed sets.
        setSelectedId((current) => current
          || items.find((item) => item.shipment_id === "VAC-CHN-BLR-001")?.shipment_id
          || items[0]?.shipment_id
          || "");
        setLoadError("");
      })
      .catch((cause) => {
        if (active) setLoadError(`Unable to load shipments: ${cause.message}`);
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

  const prevSelectedIdRef = useRef("");
  useEffect(() => {
    if (!selectedId) return;
    if (prevSelectedIdRef.current && prevSelectedIdRef.current !== selectedId) {
      setArrivalNotice(null);
      setNotice("");
      setDepotReached(false);
    }
    prevSelectedIdRef.current = selectedId;
  }, [selectedId]);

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
    setDiversion(null);
    setNearbyDepots([]);
    setRouteOverride(null);
    setRerouteBusy(false);
    excursionStartedAt.current = null;

    const loadShipmentData = async () => {
      const results = await Promise.allSettled([
        requestJson(shipmentPath(selectedId, "/history?limit=100")),
        requestJson(`/api/alerts?shipment_id=${encodeURIComponent(selectedId)}`),
        requestJson(`${shipmentPath(selectedId, "/risk")}`),
        requestJson(`${shipmentPath(selectedId, "/recommendations")}`),
        requestJson(`/api/environmental/route/${encodeURIComponent(selectedId)}`),
        requestJson(shipmentPath(selectedId, "/reroute-options?max_alternatives=2")),
        requestJson(shipmentPath(selectedId, "/nearby-depots")),
        requestJson(`/api/simulation/status?shipment_id=${encodeURIComponent(selectedId)}`),
      ]);
      if (!active) return;
      if (results[7].status === "fulfilled" && results[7].value) {
        const status = results[7].value;
        setSimulationRunning(Boolean(status.running));
        if (Number.isFinite(Number(status.speed_multiplier))) {
          const serverSpeed = Math.max(1, Math.min(1000, Math.round(Number(status.speed_multiplier))));
          setJourneySpeed(serverSpeed);
          lastSentSpeed.current = serverSpeed;
        }
      }
      if (results[0].status === "fulfilled") {
        const history = results[0].value?.readings || [];
        setReadings(sortReadings(history));
      }
      if (results[1].status === "fulfilled") setAlerts(results[1].value || []);
      else setAlertError("Unable to load alerts; retrying automatically.");
      const riskValue =
        results[2].status === "fulfilled"
          ? unwrapIntelligence(results[2].value)
          : null;
      setRiskService(riskValue);
      // Idle maps to null (not an empty list) so the local-estimate
      // recommendation fallback still shows, exactly as before.
      const recValue =
        results[3].status === "fulfilled"
          ? unwrapIntelligence(results[3].value)
          : null;
      setRecommendations(recValue === null ? null : unwrapList(recValue));
      setEnvironmental(results[4].status === "fulfilled" ? results[4].value : null);
      setRerouteOptions(results[5].status === "fulfilled" ? results[5].value : null);
      setNearbyDepots(
        results[6].status === "fulfilled" ? (results[6].value?.depots || []) : [],
      );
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
    const intelligenceTimer = window.setInterval(() => {
      refreshIntelligence();
    }, 8000);

    return () => {
      active = false;
      window.clearInterval(alertsTimer);
      window.clearInterval(intelligenceTimer);
    };
  }, [selectedId, dataEpoch, refreshIntelligence]);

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
      try {
        const simStatus = await requestJson(`/api/simulation/status?shipment_id=${encodeURIComponent(selectedId)}`);
        if (active && simStatus && typeof simStatus.running === "boolean") {
          setSimulationRunning(simStatus.running);
          if (!simStatus.running) setWsTelemetrySeen(false);
          if (!speedDebounce.current && Number.isFinite(Number(simStatus.speed_multiplier))) {
            const serverSpeed = Math.max(1, Math.min(1000, Math.round(Number(simStatus.speed_multiplier))));
            if (serverSpeed !== lastSentSpeed.current) {
              setJourneySpeed(serverSpeed);
              lastSentSpeed.current = serverSpeed;
            }
          }
        }
      } catch {
        // Keep the last known simulation state on transient error.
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

  // Re-route stepper options: the primary road first, then the OSRM
  // alternatives from reroute-options. route_index matches the
  // POST /reroute contract (0 = primary, 1..n = alternatives).
  const routeOptions = useMemo(() => {
    if (!rerouteOptions?.current_route) return [];
    const primary = {
      route_index: 0,
      label: "Route 1 (Primary)",
      distance_km: rerouteOptions.current_route.distance_km ?? null,
      delta_km: 0,
      coordinates: rerouteOptions.current_route.coordinates,
    };
    const alternatives = Array.isArray(rerouteOptions.alternatives)
      ? rerouteOptions.alternatives
      : [];
    return [
      primary,
      ...alternatives.map((alt, index) => ({
        route_index: alt.index ?? index + 1,
        label: `Alt ${index + 1}`,
        distance_km: alt.distance_km ?? null,
        delta_km: alt.distance_delta_km ?? null,
        coordinates: alt.coordinates,
      })),
    ];
  }, [rerouteOptions]);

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
    let result = null;
    const started = await runSimulationAction(async () => {
      result = await requestJson(`/api/simulation/start?shipment_id=${encodeURIComponent(selectedId)}`, { method: "POST" });
      return result;
    }, "Simulation started", true);
    if (!started) return;
    if (result?.status === "already_running") {
      // The server preserved the live journey (double-click / refresh while
      // running). Keep the map position, history, and any diversion on
      // screen — nothing was rewound.
      setNotice("Simulation already running — journey preserved");
      return;
    }
    // A fresh start rebuilds the original route server-side; any stale
    // diversion override must not survive into the new run.
    setDiversion(null);
    setRouteOverride(null);
    setDepotReached(false);
    // A fresh run starts at the origin. Drop the completed run's history so
    // the progress bar and map immediately reflect the new journey.
    setReadings([]);
    arrivalNotified.current.delete(selectedId);
    setArrivalNotice(null);
    // A new journey may excursion again (audit #11): the stale countdown
    // origin from the previous run must not seed the next one.
    excursionStartedAt.current = null;
    clearArrivalDismissal(selectedId);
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
  const stopSimulation = async () => {
    const stopped = await runSimulationAction(
      () => requestJson(`/api/simulation/stop?shipment_id=${encodeURIComponent(selectedId)}`, { method: "POST" }),
      "Simulation stopped",
      false,
    );
    if (!stopped) return;
    // Only wipe the diverted/applied route overlays once the stop actually
    // landed (audit #12): a failed stop must keep the truck's live geometry
    // on screen.
    setDiversion(null);
    setRouteOverride(null);
    // The engine stopped emitting: drop the telemetry witness so the
    // unified running gate falls back to the explicit state.
    setWsTelemetrySeen(false);
  };
  const triggerScenario = async (scenarioId) => {
    const triggered = await runSimulationAction(
      () => requestJson("/api/simulation/scenario", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ shipment_id: selectedId, scenario_id: scenarioId }),
      }),
      `${scenarioId.replaceAll("_", " ")} triggered`,
    );
    if (!triggered) return;
    // Let the engine apply this issue on its next tick, then refresh the
    // combined score. Rapid triggers share one refresh after the last click.
    if (intelligenceRefreshTimer.current) {
      window.clearTimeout(intelligenceRefreshTimer.current);
    }
    intelligenceRefreshTimer.current = window.setTimeout(() => {
      intelligenceRefreshTimer.current = null;
      refreshIntelligence();
    }, 1200);
  };

  // Emergency Divert (Patch #7): reroute the live shipment to a cold
  // depot. Without a name the backend picks the depot nearest the
  // truck's live GPS position; the stepper may name a specific facility.
  const divertToDepot = useCallback(async (depotName) => {
    if (!selectedId) return;
    setRerouteBusy(true);
    setError("");
    setNotice("");
    try {
      const result = await rerouteShipment(selectedId, {
        target_type: "nearest_depot",
        ...(depotName ? { depot_name: depotName } : {}),
      });
      setDiversion(result);
      setRouteOverride(null);
      if (result?.from_location) {
        setReadings((current) => {
          if (!current.length) return current;
          const latest = current.at(-1);
          return [
            ...current.slice(0, -1),
            {
              ...latest,
              reading_id: `${latest.reading_id}-diverted`,
              location: result.from_location,
              route_progress: result.route_progress ?? latest.route_progress,
            },
          ];
        });
      }
      const kilometres = Number(result?.distance_km);
      // The stepper lists depots by straight-line distance from the live
      // GPS (nearby-depots), while this leg is the resolved routing leg;
      // qualify the metric so the two on-screen numbers never read as the
      // same distance (audit #9).
      const metric = result?.provenance?.source && result.provenance.source !== "fallback"
        ? "road"
        : "straight-line";
      setNotice(
        Number.isFinite(kilometres)
          ? `Emergency divert — rerouted to ${result?.diverted_to} (${kilometres.toFixed(1)} km ${metric})`
          : `Emergency divert — rerouted to ${result?.diverted_to}`,
      );
    } catch (cause) {
      recordAuthFailure(cause);
      setError(authFailureText(cause));
    } finally {
      setRerouteBusy(false);
    }
  }, [selectedId, recordAuthFailure, authFailureText]);

  // Emergency Divert → "Original destination": re-path from the current
  // GPS position back to the shipment's original destination.
  const restoreRoute = useCallback(async () => {
    if (!selectedId) return;
    setRerouteBusy(true);
    setError("");
    setNotice("");
    try {
      const result = await rerouteShipment(selectedId, {
        target_type: "restore_original",
      });
      setDiversion(null);
      setRouteOverride(result);
      setNotice(`Route restored — heading back to ${result?.diverted_to}`);
    } catch (cause) {
      recordAuthFailure(cause);
      setError(authFailureText(cause));
    } finally {
      setRerouteBusy(false);
    }
  }, [selectedId, recordAuthFailure, authFailureText]);

  // Re-route: move the truck onto a specific road (0 = primary,
  // 1..n = OSRM alternatives) toward the original destination.
  const applyRoute = useCallback(async (routeIndex, routeLabel) => {
    if (!selectedId) return;
    setRerouteBusy(true);
    setError("");
    setNotice("");
    try {
      const result = await rerouteShipment(selectedId, {
        target_type: "alternative_route",
        route_index: routeIndex,
      });
      setDiversion(null);
      setRouteOverride(result);
      setNotice(
        `Route applied — ${routeLabel || `Route ${routeIndex}`} toward ${result?.diverted_to}`,
      );
    } catch (cause) {
      recordAuthFailure(cause);
      setError(authFailureText(cause));
    } finally {
      setRerouteBusy(false);
    }
  }, [selectedId, recordAuthFailure, authFailureText]);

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
      setDepotReached(false);
      // The reseed puts the engine back at 1×: mirror that in the slider
      // and cancel any debounced commit still pending, so a delayed speed
      // POST can never re-accelerate the freshly reset engine.
      if (speedDebounce.current) {
        window.clearTimeout(speedDebounce.current);
        speedDebounce.current = null;
      }
      setJourneySpeed(1);
      lastSentSpeed.current = 1;
      const seeded = Number(result?.shipments_seeded);
      setNotice(Number.isFinite(seeded)
        ? `Demo reset — ${seeded} shipments seeded`
        : "Demo reset complete");
      setDataEpoch((current) => current + 1);
      try {
        const items = await requestJson("/api/shipments");
        setShipments(items);
        // Same preference as the initial load (audit #23): the vaccine
        // corridor first, then whatever the reseed produced.
        setSelectedId(
          items.find((item) => item.shipment_id === "VAC-CHN-BLR-001")?.shipment_id
          || items[0]?.shipment_id
          || "",
        );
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

  const dismissArrivalNotice = useCallback(() => {
    const current = arrivalNotice;
    if (!current) return;
    setArrivalNotice(null);
    if (current.kind === "depot") {
      setRerouteBusy(true);
      rerouteShipment(current.shipmentId, { target_type: "restore_original" })
        .then((result) => {
          setDiversion(null);
          setRouteOverride(result);
          setNotice(`Continuing journey to ${result?.diverted_to || "the destination"}`);
        })
        .catch((cause) => setError(cause.message))
        .finally(() => setRerouteBusy(false));
      return;
    }
    // Record the dismissal so a refresh post-arrival does not re-open
    // the blocking overlay (audit #2).
    writeArrivalDismissals({ ...readArrivalDismissals(), [current.shipmentId]: true });
  }, [arrivalNotice]);

  // Debounced speed commit (audit #5): dragging the slider fires an input
  // event per pixel, which used to mean one POST per tick. Flush once the
  // drag settles; revert the optimistic slider value if the commit fails
  // (audit #14) so the UI never claims a speed the server never took.
  const updateJourneySpeed = useCallback((nextSpeed) => {
    const clamped = Math.max(1, Math.min(1000, Math.round(Number(nextSpeed) || 1)));
    setJourneySpeed(clamped);
    if (speedDebounce.current) window.clearTimeout(speedDebounce.current);
    speedDebounce.current = window.setTimeout(() => {
      speedDebounce.current = null;
      requestJson(`/api/simulation/speed?multiplier=${clamped}`, { method: "POST" })
        .then(() => {
          lastSentSpeed.current = clamped;
          setNotice(`Demo journey speed set to ${clamped}×`);
        })
        .catch((cause) => {
          recordAuthFailure(cause);
          setJourneySpeed(lastSentSpeed.current);
          setError(authFailureText(cause));
        });
    }, 250);
  }, [recordAuthFailure, authFailureText]);

  // Drop a pending speed commit if the dashboard unmounts mid-drag.
  useEffect(() => () => {
    if (speedDebounce.current) window.clearTimeout(speedDebounce.current);
  }, []);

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
    routeOptions,
    diversion,
    depotReached,
    nearbyDepots,
    routeOverride,
    auditStatus,
    arrivalNotice,
    dismissArrivalNotice,
    journeySpeed,
    updateJourneySpeed,
    notice,
    error,
    loadError,
    alertError,
    busy,
    simulationRunning,
    telemetryLive: wsTelemetrySeen,
    rerouteBusy,
    auditBusy,
    acknowledging,
    holdoverRemaining,
    telemetryStatus,
    alertsSocketStatus,
    startSimulation,
    fastForwardJourney,
    stopSimulation,
    triggerScenario,
    divertToDepot,
    restoreRoute,
    applyRoute,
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
    dataEpoch,
  };
}
