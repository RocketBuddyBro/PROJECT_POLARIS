"""POLARIS central intelligence engine.

Correlates five risk domains into one explainable shipment assessment:

1. **cold_chain** — spoilage risk + holdover estimation (physics-based)
2. **environmental** — weather + space weather + solar load
3. **equipment** — compressor health + warming behaviour
4. **trust** — HMAC + physics cross-validation + replay + statistics
5. **route** — routing data availability/quality

Every contributing factor carries evidence, and the recommended action
cites the factor it derives from. Domains without data are omitted and
weights renormalised, so a missing feed never silently lowers risk.
"""

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from app.config import settings
from app.core.intelligence.anomaly import AnomalyDetector, AnomalyResult
from app.core.intelligence.cargo_profiles import CargoProfileManager
from app.core.intelligence.environmental import EnvironmentalRiskAssessor
from app.core.intelligence.equipment import EquipmentHealthMonitor
from app.core.intelligence.holdover import HoldoverEstimator
from app.core.intelligence.spoilage import SpoilagePredictor, SpoilageRisk
from app.core.security.trust import TrustScore, TrustScorer
from app.core.simulation.thermal import ThermalModel
from app.models.sensor import SensorReading
from app.models.shipment import Location, Shipment


@dataclass(frozen=True)
class RiskFactor:
    """One contributing risk domain with evidence."""

    id: str  # e.g. "cold_chain:1" — citable in recommendations
    category: str  # cold_chain | environmental | equipment | trust | route
    level: str  # low | medium | high | critical
    evidence: Dict[str, Any]
    weight: float


@dataclass(frozen=True)
class ShipmentRiskAssessment:
    """Correlated shipment risk assessment."""

    overall_risk: str  # low | medium | high | critical
    risk_score: float  # 0-1 weighted domain score plus active-incident uplift
    contributing_factors: List[RiskFactor]
    recommended_action: str
    confidence: float  # 0-1
    spoilage: Optional[SpoilageRisk] = None
    trust: Optional[TrustScore] = None
    anomaly: Optional[AnomalyResult] = None

    def to_dict(self) -> Dict[str, Any]:
        return {
            "overall_risk": self.overall_risk,
            "risk_score": self.risk_score,
            "confidence": self.confidence,
            "recommended_action": self.recommended_action,
            "contributing_factors": [
                {
                    "id": f.id,
                    "category": f.category,
                    "level": f.level,
                    "evidence": f.evidence,
                    "weight": f.weight,
                }
                for f in self.contributing_factors
            ],
            "spoilage": (
                {
                    "level": self.spoilage.level,
                    "probability": self.spoilage.probability,
                    "holdover_remaining": self.spoilage.holdover_remaining,
                    "reason": self.spoilage.reason,
                    "predicted_temp_1hr": self.spoilage.predicted_temp_1hr,
                    "temperature_trend": self.spoilage.temperature_trend,
                }
                if self.spoilage
                else None
            ),
            "trust": self.trust.to_dict() if self.trust else None,
        }


_LEVEL_SCORE = {"low": 0.15, "medium": 0.45, "high": 0.75, "critical": 1.0}
_LEVEL_RANK = {"low": 0, "medium": 1, "high": 2, "critical": 3}

# Domain weights (renormalised over domains with data).
_WEIGHTS = {
    "cold_chain": 0.35,
    "trust": 0.25,
    "equipment": 0.20,
    "environmental": 0.15,
    "route": 0.05,
}

# Demo and operational incidents contribute to the combined score even when
# they do not change a sensor domain directly (for example signal loss).
# The issue factor is intentionally lighter than a measured risk domain so
# the same incident is represented without overwhelming sensor evidence.
_SCENARIO_RISK = {
    "compressor_failure": ("critical", "Refrigeration capacity is unavailable."),
    "door_open": ("high", "An open cargo door adds heat and humidity exposure."),
    "weather_stress": ("high", "Extreme ambient heat increases the cargo heat load."),
    "sensor_tamper": ("critical", "Sensor readings may not reflect the cargo condition."),
    "signal_loss": ("high", "Live telemetry is unavailable during the dead zone."),
}
_SCENARIO_FACTOR_WEIGHT = 0.08
_SCENARIO_SCORE_UPLIFT = 0.08

_TRUST_LEVEL_TO_RISK = {"trusted": "low", "suspicious": "medium", "untrusted": "critical"}
_EQUIPMENT_SEVERITY_TO_RISK = {
    None: "low",
    "low": "low",
    "medium": "medium",
    "high": "high",
    "critical": "critical",
}


class POLARISIntelligenceEngine:
    """Correlate all risk domains into one explainable assessment."""

    def __init__(
        self,
        thermal_model: Optional[ThermalModel] = None,
        profile_manager: Optional[CargoProfileManager] = None,
        ambient_temp_default: float = 30.0,
    ) -> None:
        self.thermal_model = thermal_model or ThermalModel()
        self.profiles = profile_manager or CargoProfileManager()
        self.spoilage_predictor = SpoilagePredictor(
            thermal_model=self.thermal_model, profile_manager=self.profiles
        )
        self.holdover_estimator = HoldoverEstimator(
            thermal_model=self.thermal_model, profile_manager=self.profiles
        )
        self.anomaly_detector = AnomalyDetector(
            thermal_model=self.thermal_model,
            outlier_window=settings.anomaly_window,
        )
        self.environmental_assessor = EnvironmentalRiskAssessor()
        self.equipment_monitor = EquipmentHealthMonitor(
            thermal_model=self.thermal_model, ambient_temp=ambient_temp_default
        )
        self.trust_scorer = TrustScorer()
        self.ambient_temp_default = ambient_temp_default

    # ------------------------------------------------------------------
    # Main entry point
    # ------------------------------------------------------------------
    def assess(
        self,
        shipment: Shipment,
        reading: SensorReading,
        history: Optional[List[SensorReading]] = None,
        ambient_temp: Optional[float] = None,
        weather: Optional[Dict[str, Any]] = None,
        space_weather: Optional[Dict[str, Any]] = None,
        route: Optional[List[Location]] = None,
        route_quality: Optional[Dict[str, Any]] = None,
        active_scenarios: Optional[List[str]] = None,
        trust_inputs: Optional[Dict[str, Any]] = None,
        anomaly_result: Optional[AnomalyResult] = None,
    ) -> ShipmentRiskAssessment:
        """Full correlation assessment for one reading.

        Args:
            shipment: the shipment being assessed (cargo type, holdover spec).
            reading: current sensor reading.
            history: prior readings (oldest → newest), excluding ``reading``.
            ambient_temp: overrides the default ambient for physics checks.
            weather: WeatherClient payload (optional).
            space_weather: SpaceWeatherClient payload (optional).
            route: shipment route waypoints (optional, for env assessment).
            route_quality: routing payload metadata, e.g. {"source": "live"} (optional).
            trust_inputs: dict with hmac_valid / physics_consistent /
                historical_consistent / fresh / contradictions / has_signature.
                When omitted, trust is derived from anomaly + physics checks.
            anomaly_result: precomputed anomaly result (optional).
        """
        history = history or []
        ambient = ambient_temp if ambient_temp is not None else self.ambient_temp_default
        cargo_type = shipment.cargo_type.value

        factors: List[RiskFactor] = []

        # 1. Cold chain -------------------------------------------------
        from app.core.simulation.thermal import (
            CompressorState as _ThermalCompressorState,
            DoorState as _ThermalDoorState,
        )
        from app.models.sensor import CompressorStatus as _CompressorStatus
        from app.models.sensor import DoorState as _SensorDoorState

        compressor_state = {
            _CompressorStatus.WORKING: _ThermalCompressorState.WORKING,
            _CompressorStatus.DEGRADED: _ThermalCompressorState.DEGRADED,
            _CompressorStatus.FAILED: _ThermalCompressorState.FAILED,
            _CompressorStatus.OFF: _ThermalCompressorState.OFF,
        }.get(reading.compressor_status, _ThermalCompressorState.WORKING)
        door_state = {
            _SensorDoorState.OPEN: _ThermalDoorState.OPEN,
            _SensorDoorState.CLOSED: _ThermalDoorState.CLOSED,
        }.get(reading.door_state, _ThermalDoorState.CLOSED)

        temps = [r.temperature for r in history[-50:]] + [reading.temperature]
        spoilage = self.spoilage_predictor.predict_risk(
            temperature_history=temps,
            cargo_type=cargo_type,
            time_in_transit=self._transit_seconds(history, reading),
            ambient_temp=ambient,
            compressor_state=compressor_state,
            door_state=door_state,
        )
        factors.append(
            RiskFactor(
                id="cold_chain:1",
                category="cold_chain",
                level=spoilage.level,
                weight=_WEIGHTS["cold_chain"],
                evidence={
                    "reason": spoilage.reason,
                    "probability": spoilage.probability,
                    "holdover_remaining_seconds": spoilage.holdover_remaining,
                    "predicted_temp_1hr": spoilage.predicted_temp_1hr,
                    "temperature_trend": spoilage.temperature_trend,
                    "excursion_seconds": spoilage.excursion_seconds,
                    "excursion_budget_seconds": spoilage.excursion_budget,
                    "current_temp": reading.temperature,
                },
            )
        )

        # 2. Anomalies + trust ------------------------------------------
        if anomaly_result is None:
            anomaly_result = self.anomaly_detector.detect_anomalies(
                current_reading=reading,
                history=history,
                physics_model=self.thermal_model,
                ambient_temp=ambient,
            )

        if trust_inputs is None:
            trust_inputs = self._derive_trust_inputs(
                reading=reading,
                anomaly_result=anomaly_result,
                history=history,
            )
        trust = self.trust_scorer.calculate_trust_score(**trust_inputs)
        trust_level = _TRUST_LEVEL_TO_RISK[trust.level]
        factors.append(
            RiskFactor(
                id="trust:1",
                category="trust",
                level=trust_level,
                weight=_WEIGHTS["trust"],
                evidence={
                    "trust_score": trust.score,
                    "trust_level": trust.level,
                    "recommendation": trust.recommendation,
                    "caps_applied": trust.caps_applied,
                    "anomalies": [
                        {"type": a.type, "severity": a.severity, "description": a.description}
                        for a in anomaly_result.anomalies
                    ],
                    "anomaly_score": anomaly_result.anomaly_score,
                },
            )
        )

        # 3. Equipment ---------------------------------------------------
        # The expectation is thermostat-aware: a working compressor cycles
        # around the cargo setpoint, so healthy telemetry holding the band
        # is not mistaken for an unreported failure.
        equipment_window = history[-10:]
        spec = shipment.holdover_spec
        equipment_alert = self.equipment_monitor.detect_failure(
            compressor_status=reading.compressor_status,
            temperature_history=[r.temperature for r in equipment_window]
            + [reading.temperature],
            timestamps=[r.timestamp.timestamp() for r in equipment_window]
            + [reading.timestamp.timestamp()],
            ambient_temp=ambient,
            door_open=reading.door_state.value == "open",
            setpoint_temp=(spec.min_temp + spec.max_temp) / 2.0,
        )
        equipment_level = (
            _EQUIPMENT_SEVERITY_TO_RISK[equipment_alert.severity]
            if equipment_alert.has_alert
            else "low"
        )
        factors.append(
            RiskFactor(
                id="equipment:1",
                category="equipment",
                level=equipment_level,
                weight=_WEIGHTS["equipment"],
                evidence={
                    "compressor_status": reading.compressor_status.value,
                    "alert_type": equipment_alert.alert_type,
                    "reason": equipment_alert.reason,
                    "evidence": equipment_alert.evidence,
                },
            )
        )

        # 4. Environmental (only when weather data exists) ---------------
        if weather or space_weather:
            env_risk = self.environmental_assessor.assess_route_risk(
                route=route or [reading.location],
                route_weather=weather,
                space_weather=space_weather,
            )
            factors.append(
                RiskFactor(
                    id="environmental:1",
                    category="environmental",
                    level=env_risk.level,
                    weight=_WEIGHTS["environmental"],
                    evidence={
                        "factors": env_risk.factors,
                        "recommendations": env_risk.recommendations,
                        "confidence": env_risk.confidence,
                        "weather_source": (weather or {}).get("source"),
                    },
                )
            )

        # 5. Route quality (only when routing data exists) ---------------
        if route_quality:
            source = route_quality.get("source", "fallback")
            route_level = "low" if source in ("live", "cached") else "medium"
            factors.append(
                RiskFactor(
                    id="route:1",
                    category="route",
                    level=route_level,
                    weight=_WEIGHTS["route"],
                    evidence={
                        "routing_source": source,
                        "detail": "Routing data degraded; distances are estimates."
                        if route_level != "low"
                        else "Routing data available.",
                    },
                )
            )

        # Include every active issue in the score, including disruptions
        # such as signal loss that do not directly alter a measured domain.
        # These factors make stacked incidents raise the composite while
        # retaining a lower weight than measured telemetry domains.
        for scenario_id in dict.fromkeys(active_scenarios or []):
            scenario_risk = _SCENARIO_RISK.get(scenario_id)
            if scenario_risk is None:
                continue
            level, reason = scenario_risk
            factors.append(
                RiskFactor(
                    id=f"scenario:{scenario_id}",
                    category="scenario",
                    level=level,
                    weight=_SCENARIO_FACTOR_WEIGHT,
                    evidence={"scenario_id": scenario_id, "reason": reason},
                )
            )

        # ---- Correlate ----
        domain_factors = [f for f in factors if f.category != "scenario"]
        domain_weight = sum(f.weight for f in domain_factors)
        risk_score = (
            sum(_LEVEL_SCORE.get(f.level, 0.15) * f.weight for f in domain_factors) / domain_weight
            if domain_weight > 0
            else 0.15
        )
        # Each active issue adds severity-scaled risk on top of the domain
        # score. A weighted mean alone can make an added issue lower the
        # score when its severity is below an already severe domain, which
        # is misleading for stacked incidents. Cap the accumulated uplift
        # at 100% while keeping each incident visible as its own factor.
        scenario_uplift = sum(
            _SCENARIO_SCORE_UPLIFT
            * max(0.0, _LEVEL_SCORE.get(f.level, 0.15) - _LEVEL_SCORE["low"])
            for f in factors
            if f.category == "scenario"
        )
        risk_score = min(1.0, risk_score + scenario_uplift)

        active_weight = sum(f.weight for f in factors)
        # Renormalise factor weights over the domains that have data so the
        # evidence weights always sum to 1.0.
        if active_weight > 0:
            factors = [
                RiskFactor(
                    id=f.id,
                    category=f.category,
                    level=f.level,
                    evidence=f.evidence,
                    weight=round(f.weight / active_weight, 4),
                )
                for f in factors
            ]

        # Conservative escalation: worst domain sets a floor.
        worst_level = max((f.level for f in factors), key=lambda l: _LEVEL_RANK.get(l, 0), default="low")
        overall = worst_level if _LEVEL_RANK[worst_level] >= 2 else self._score_to_level(risk_score)
        # But a single medium domain shouldn't drag an otherwise-low
        # shipment to medium unless the weighted score agrees.
        if overall == "medium" and self._score_to_level(risk_score) == "low":
            overall = "low"

        confidence = self._confidence(factors, weather, space_weather, trust)
        recommended_action = self._recommendation(factors, overall)

        # Phase 4: at elevated risk, surface the reroute decision point —
        # the recommendation cites the cold-chain/environmental evidence
        # already assembled above. Operator-facing copy: no raw endpoint
        # URLs on the dashboard (the UI offers the alternatives stepper).
        if overall in ("high", "critical"):
            recommended_action = (
                f"{recommended_action} Reroute decision: compare the suggested "
                f"alternative routes against the cited cold-chain evidence "
                f"before diverting."
            )

        return ShipmentRiskAssessment(
            overall_risk=overall,
            risk_score=round(risk_score, 3),
            contributing_factors=factors,
            recommended_action=recommended_action,
            confidence=round(confidence, 2),
            spoilage=spoilage,
            trust=trust,
            anomaly=anomaly_result,
        )

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------
    def _derive_trust_inputs(
        self,
        reading: SensorReading,
        anomaly_result: AnomalyResult,
        history: List[SensorReading],
    ) -> Dict[str, Any]:
        """Build trust inputs from anomaly results when none are supplied.

        Signature status is taken from the reading itself: a reading with
        no signature cannot establish authenticity.
        """
        has_signature = bool(reading.signature)
        physics_contradictions = [
            a for a in anomaly_result.anomalies if a.type == "physics_contradiction"
        ]
        historical_inconsistencies = [
            a for a in anomaly_result.anomalies
            if a.type in ("statistical_outlier", "flat_reading", "sudden_jump")
        ]
        return {
            "hmac_valid": None,  # verification happens in the runtime layer
            "has_signature": has_signature,
            "physics_consistent": not physics_contradictions,
            "historical_consistent": not historical_inconsistencies,
            "fresh": True,  # replay detection happens in the runtime layer
            "contradictions": [a.description for a in physics_contradictions],
            "severe_physics_contradiction": any(
                a.severity == "high" for a in physics_contradictions
            ),
        }

    @staticmethod
    def _transit_seconds(history: List[SensorReading], reading: SensorReading) -> float:
        if not history:
            return 0.0
        try:
            return max(0.0, (reading.timestamp - history[0].timestamp).total_seconds())
        except TypeError:
            return 0.0

    @staticmethod
    def _score_to_level(score: float) -> str:
        if score >= 0.75:
            return "critical"
        if score >= 0.5:
            return "high"
        if score >= 0.3:
            return "medium"
        return "low"

    @staticmethod
    def _confidence(
        factors: List[RiskFactor],
        weather: Optional[Dict],
        space_weather: Optional[Dict],
        trust: TrustScore,
    ) -> float:
        """Confidence reflects evidence coverage and trust in inputs."""
        confidence = 0.5  # base: cold chain + equipment always computed
        if weather:
            source = (weather or {}).get("source", "fallback")
            confidence += {"live": 0.2, "cached": 0.15, "stale": 0.05}.get(source, 0.0)
        if space_weather:
            confidence += 0.05
        # Untrusted inputs reduce confidence in the whole assessment.
        if trust.level == "untrusted":
            confidence -= 0.2
        elif trust.level == "suspicious":
            confidence -= 0.1
        return max(0.1, min(1.0, confidence))

    @staticmethod
    def _recommendation(factors: List[RiskFactor], overall: str) -> str:
        """Recommended action citing the highest-severity factor(s)."""
        if overall == "low":
            top = next((f for f in factors if f.category == "cold_chain"), factors[0] if factors else None)
            if top and top.level == "low":
                return (
                    f"Continue monitoring. {top.evidence.get('reason', 'All domains nominal.')} "
                    f"[evidence: {top.id}]"
                )
            return "Continue monitoring; no intervention required."

        # Rank factors by severity, cite the top one(s).
        ranked = sorted(factors, key=lambda f: _LEVEL_RANK.get(f.level, 0), reverse=True)
        cited = [f for f in ranked if _LEVEL_RANK.get(f.level, 0) >= _LEVEL_RANK[overall]]
        if not cited:
            cited = ranked[:1]

        actions = {
            "cold_chain": (
                "Expedite delivery or arrange interim refrigeration; verify holdover margin."
            ),
            "trust": (
                "Quarantine untrusted readings; verify sender signing key and inspect sensor."
            ),
            "equipment": (
                "Dispatch maintenance / arrange backup cooling; compressor anomaly detected."
            ),
            "environmental": "Adjust route or timing around environmental hazards.",
            "route": "Recalculate route with reliable routing data.",
        }
        citations = ", ".join(
            f"{f.id} ({f.level}: {f.evidence.get('reason') or f.evidence.get('alert_type') or f.evidence.get('routing_source', 'see evidence')})"
            for f in cited[:3]
        )
        primary = cited[0]
        return f"{actions.get(primary.category, 'Investigate.')} [evidence: {citations}]"
