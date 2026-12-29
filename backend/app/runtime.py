"""Application runtime state and POLARIS event processing.

Coordinates persistence, simulation callbacks, alerts, audit, and the
Phase 3 security/intelligence pipeline:

1. Replay detection (sequence numbers + timestamps)
2. HMAC-SHA256 signing/verification of telemetry
3. Physics cross-validation (ThermalModel)
4. Anomaly detection + trust scoring (explainable, 4 dimensions)
5. Central intelligence assessment (cold chain, environmental, equipment,
   trust, route) with evidence-cited recommendations
"""

import hashlib
import json
import uuid
from datetime import datetime
from pathlib import Path
from typing import Optional

from pydantic import ValidationError

from app.api.websocket import manager
from app.config import settings
from app.core.simulation.engine import SimulationEngine
from app.core.intelligence.engine import POLARISIntelligenceEngine, ShipmentRiskAssessment
from app.core.notifications.webhook import WebhookNotifier
from app.core.security.physics_validator import PhysicsValidator
from app.core.security.replay import ReplayDetector
from app.core.security.signing import TelemetrySigner
from app.core.security.trust import TrustScorer, TrustScore
from app.db.storage import SQLiteStore
from app.models.alert import Alert, AlertType, AlertSeverity
from app.models.audit import AuditEntry, AuditVerification
from app.models.sensor import SensorReading
from app.models.shipment import Shipment

# Fields excluded from the signed payload: platform metadata added
# after the sensor payload is signed/verified.
_UNSIGNED_FIELDS = {"signature", "trust_score"}

# Default ambient temperature when no simulation state is available.
_DEFAULT_AMBIENT_TEMP = 32.0


class RuntimeState:
    """Coordinates persistence, simulation callbacks, alerts, and audit."""

    def __init__(
        self,
        store: SQLiteStore,
        engine: SimulationEngine,
        intelligence_engine: Optional[POLARISIntelligenceEngine] = None,
        signer: Optional[TelemetrySigner] = None,
        replay_detector: Optional[ReplayDetector] = None,
        physics_validator: Optional[PhysicsValidator] = None,
        trust_scorer: Optional[TrustScorer] = None,
        webhook_notifier: Optional[WebhookNotifier] = None,
    ):
        self.store = store
        self.engine = engine
        self.started_at = datetime.utcnow()
        self._active_alert_keys: set[tuple[str, AlertType]] = set()
        self._last_audit_hash: Optional[str] = None

        # Phase 3 pipeline (built with sane defaults when not injected).
        self.intelligence_engine = intelligence_engine or POLARISIntelligenceEngine()
        self.signer = signer if signer is not None else TelemetrySigner()
        self.replay_detector = (
            replay_detector
            if replay_detector is not None
            else ReplayDetector(gap_threshold=settings.replay_gap_threshold)
        )
        self.physics_validator = (
            physics_validator
            if physics_validator is not None
            else PhysicsValidator(
                thermal_model=self.intelligence_engine.thermal_model,
                temperature_tolerance=settings.physics_tolerance,
            )
        )
        self.trust_scorer = trust_scorer or TrustScorer()
        self.webhook_notifier = webhook_notifier or WebhookNotifier()

        # Latest intelligence assessment per shipment (for REST endpoints).
        self._latest_assessments: dict[str, ShipmentRiskAssessment] = {}

    def initialize(self) -> None:
        self.store.initialize()
        entries = self.store.list_audit_entries(limit=1)
        if entries:
            self._last_audit_hash = entries[-1]["hash"]

        for alert_data in self.store.list_alerts():
            if not alert_data["acknowledged"]:
                self._active_alert_keys.add(
                    (alert_data["shipment_id"], AlertType(alert_data["type"]))
                )

    def seed_demo_data(self) -> None:
        if self.store.list_shipments():
            return

        # Seed files are loaded additively: the original demo shipment
        # file plus any optional extra-shipment file (data/ is owned by
        # the data workstream; this only ever *reads* them).
        for file_name in ("demo_shipments.json", "demo_shipments_extra.json"):
            data_path = next(
                (
                    parent / "data" / file_name
                    for parent in Path(__file__).resolve().parents
                    if (parent / "data" / file_name).exists()
                ),
                None,
            )
            if data_path is None:
                continue

            for shipment_data in json.loads(data_path.read_text(encoding="utf-8")):
                self.store.save_shipment(shipment_data)

    def list_shipments(self) -> list[Shipment]:
        return [
            Shipment.model_validate(shipment_data)
            for shipment_data in self.store.list_shipments()
        ]

    def get_shipment(self, shipment_id: str) -> Optional[Shipment]:
        shipment_data = self.store.get_shipment(shipment_id)
        return Shipment.model_validate(shipment_data) if shipment_data else None

    def create_shipment(self, shipment: Shipment) -> Shipment:
        self.store.save_shipment(shipment.model_dump(mode="json"))
        return shipment

    def list_readings(self, shipment_id: str, limit: int = 100) -> list[SensorReading]:
        return [
            SensorReading.model_validate(reading)
            for reading in self.store.list_readings(shipment_id, limit)
        ]

    def list_alerts(self, shipment_id: Optional[str] = None) -> list[Alert]:
        return [
            Alert.model_validate(alert)
            for alert in self.store.list_alerts(shipment_id)
        ]

    def acknowledge_alert(self, alert_id: str, acknowledged_by: str) -> Alert:
        alert = next(
            (alert for alert in self.list_alerts() if alert.alert_id == alert_id),
            None,
        )
        if not alert:
            raise KeyError(alert_id)

        alert.acknowledged = True
        alert.acknowledged_at = datetime.utcnow()
        self.store.save_alert(alert.model_dump(mode="json"))
        self._active_alert_keys.discard((alert.shipment_id, alert.type))
        self.append_audit_entry(
            event_type="alert_acknowledged",
            shipment_id=alert.shipment_id,
            data={"alert_id": alert_id, "acknowledged_by": acknowledged_by},
        )
        return alert

    def list_audit_entries(self, limit: int = 50) -> list[AuditEntry]:
        return [
            AuditEntry.model_validate(entry)
            for entry in self.store.list_audit_entries(limit)
        ]

    def append_audit_entry(
        self,
        event_type: str,
        shipment_id: Optional[str],
        data: dict,
    ) -> AuditEntry:
        entry_id = f"audit-{datetime.utcnow().strftime('%Y%m%d%H%M%S')}-{uuid.uuid4().hex[:8]}"
        timestamp = datetime.utcnow()
        payload = {
            "entry_id": entry_id,
            "timestamp": timestamp.isoformat(),
            "event_type": event_type,
            "shipment_id": shipment_id,
            "data": data,
            "previous_hash": self._last_audit_hash,
        }
        canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"))
        entry_hash = hashlib.sha256(canonical.encode("utf-8")).hexdigest()

        entry = AuditEntry(
            **payload,
            hash=entry_hash,
        )
        self.store.save_audit_entry(entry.model_dump(mode="json"))
        self._last_audit_hash = entry_hash
        return entry

    def verify_audit_chain(self) -> AuditVerification:
        entries = self.list_audit_entries(limit=100000)
        previous_hash: Optional[str] = None

        for index, entry in enumerate(entries):
            if entry.previous_hash != previous_hash:
                return AuditVerification(
                    valid=False,
                    entries_checked=index,
                    broken_at=index,
                    reason="Previous hash does not match the preceding entry",
                )

            payload = {
                "entry_id": entry.entry_id,
                "timestamp": entry.timestamp.isoformat(),
                "event_type": entry.event_type,
                "shipment_id": entry.shipment_id,
                "data": entry.data,
                "previous_hash": entry.previous_hash,
            }
            canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"))
            calculated_hash = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
            if entry.hash != calculated_hash:
                return AuditVerification(
                    valid=False,
                    entries_checked=index + 1,
                    broken_at=index,
                    reason="Entry hash does not match its contents",
                )
            previous_hash = entry.hash

        return AuditVerification(
            valid=True,
            entries_checked=len(entries),
            broken_at=None,
            reason=None,
        )

    # ------------------------------------------------------------------
    # Phase 3: telemetry pipeline
    # ------------------------------------------------------------------
    @staticmethod
    def _telemetry_payload(reading: SensorReading) -> dict:
        """Canonical payload signed/verified for a reading.

        Excludes platform metadata (``signature``, ``trust_score``) which
        is attached after signing.
        """
        return reading.model_dump(mode="json", exclude=_UNSIGNED_FIELDS)

    def _ambient_temp(self, shipment_id: str) -> float:
        """Ambient temperature from active simulation state, if any."""
        state = self.engine.simulations.get(shipment_id)
        return getattr(state, "ambient_temp", _DEFAULT_AMBIENT_TEMP)

    async def handle_simulation_stopped(self, event: dict) -> None:
        """Announce an engine-originated stop (arrival auto-stop).

        Rides the shipment's own WebSocket channel right after its final
        reading: one socket guarantees clients process the arrival
        telemetry before the stop frame, so the dashboard can fall back
        to Start without racing a second connection.
        """
        shipment_id = event.get("shipment_id")
        if not shipment_id:
            return
        if event.get("event") == "depot_reached":
            await manager.broadcast_shipment_event(shipment_id, {
                "type": "depot_reached",
                "data": event,
                "timestamp": event.get("timestamp"),
            })
            return
        if event.get("event") == "truck_progress":
            await manager.broadcast_shipment_event(shipment_id, {
                "type": "truck_progress",
                "data": event,
                "timestamp": event.get("timestamp"),
            })
            return
        await manager.broadcast_shipment_event(shipment_id, {
            "type": "simulation_stopped",
            "data": event,
            "timestamp": event.get("timestamp"),
        })

    async def handle_telemetry(self, reading: SensorReading) -> None:
        # 0. Offline-queue reconciliation: if connectivity just recovered
        #    and readings were buffered during signal loss, flush them
        #    (in sequence order) before processing anything new.
        await self._reconcile_offline_queue(reading.shipment_id)

        # 1. Replay detection — rejected messages are never stored/broadcast.
        replay_result = None
        if reading.sequence_number is not None:
            replay_result = self.replay_detector.process(
                reading.shipment_id,
                reading.sequence_number,
                reading.timestamp,
            )
        if replay_result is not None and replay_result.is_replay:
            self.append_audit_entry(
                event_type="telemetry_rejected_replay",
                shipment_id=reading.shipment_id,
                data={
                    "reading_id": reading.reading_id,
                    "sequence_number": reading.sequence_number,
                    "reason": replay_result.reason,
                },
            )
            return

        if replay_result is not None and replay_result.possible_packet_loss:
            self.append_audit_entry(
                event_type="telemetry_sequence_gap",
                shipment_id=reading.shipment_id,
                data={
                    "reading_id": reading.reading_id,
                    "sequence_gap": replay_result.sequence_gap,
                    "sequence_number": reading.sequence_number,
                },
            )

        # 2. Recent history (before persisting the current reading).
        history = self._recent_readings(
            reading.shipment_id, exclude_id=reading.reading_id, limit=50
        )

        # 3. Sign / verify telemetry (HMAC-SHA256).
        payload = self._telemetry_payload(reading)
        hmac_valid: Optional[bool] = None
        if reading.signature:
            hmac_valid = self.signer.verify_telemetry(payload, reading.signature)
        else:
            # Platform relay signs the sensor payload (prototype trust
            # boundary; see docs/SECURITY_MODEL.md).
            reading.signature = self.signer.sign_telemetry(payload)
            hmac_valid = True

        if hmac_valid is False:
            self.append_audit_entry(
                event_type="telemetry_signature_invalid",
                shipment_id=reading.shipment_id,
                data={
                    "reading_id": reading.reading_id,
                    "sequence_number": reading.sequence_number,
                },
            )

        # 4. Physics cross-validation + anomaly detection.
        ambient = self._ambient_temp(reading.shipment_id)
        previous = history[-1] if history else None
        physics_result = self.physics_validator.validate_reading(
            reading,
            previous,
            ambient_temp=ambient,
            speed_multiplier=float(getattr(self.engine, "speed_multiplier", 1.0) or 1.0),
        )
        anomaly_result = self.intelligence_engine.anomaly_detector.detect_anomalies(
            current_reading=reading,
            history=history,
            physics_model=self.intelligence_engine.thermal_model,
            ambient_temp=ambient,
        )

        # 5. Explainable trust scoring.
        physics_anomalies = [
            a for a in anomaly_result.anomalies if a.type == "physics_contradiction"
        ]
        historical_anomalies = [
            a
            for a in anomaly_result.anomalies
            if a.type in ("statistical_outlier", "flat_reading", "sudden_jump")
        ]
        contradictions = physics_result.contradictions + [
            a.description for a in physics_anomalies
        ]
        trust = self.trust_scorer.calculate_trust_score(
            hmac_valid=hmac_valid,
            physics_consistent=physics_result.valid and not physics_anomalies,
            historical_consistent=not historical_anomalies,
            fresh=True,  # replays were rejected above
            contradictions=contradictions,
            has_signature=bool(reading.signature),
            severe_physics_contradiction=any(
                a.severity == "high" for a in physics_anomalies
            ),
        )

        # Preserve a device-reported trust score for backward compatibility;
        # the computed score is always available via the assessment.
        reported_trust = reading.trust_score
        if reported_trust is None:
            reading.trust_score = trust.score

        # 6. Persist + deliver. During signal loss the reading is still
        #    processed and persisted (the backend intelligence keeps
        #    working) but *not* broadcast live — it is buffered in the
        #    offline queue and flushed on reconnect.
        self.store.save_reading(reading.model_dump(mode="json"))
        if self._signal_loss_active(reading.shipment_id):
            self.store.enqueue_offline_reading(reading.model_dump(mode="json"))
            self.append_audit_entry(
                event_type="telemetry_queued_offline",
                shipment_id=reading.shipment_id,
                data={
                    "reading_id": reading.reading_id,
                    "sequence_number": reading.sequence_number,
                    "queue_depth": self.store.queue_depth(reading.shipment_id),
                },
            )
        else:
            await manager.broadcast_telemetry(reading.shipment_id, reading)

        # 7. Central intelligence assessment.
        shipment = self.get_shipment(reading.shipment_id)
        assessment: Optional[ShipmentRiskAssessment] = None
        if shipment is not None:
            assessment = self.intelligence_engine.assess(
                shipment=shipment,
                reading=reading,
                history=history,
                ambient_temp=ambient,
                active_scenarios=[
                    scenario.scenario_id
                    for scenario in self.engine.active_scenarios.get(
                        reading.shipment_id, []
                    )
                    if not scenario.completed
                ],
                trust_inputs={
                    "hmac_valid": hmac_valid,
                    "has_signature": bool(reading.signature),
                    "physics_consistent": physics_result.valid and not physics_anomalies,
                    "historical_consistent": not historical_anomalies,
                    "fresh": True,
                    "contradictions": contradictions,
                    "severe_physics_contradiction": any(
                        a.severity == "high" for a in physics_anomalies
                    ),
                },
                anomaly_result=anomaly_result,
            )
            self._latest_assessments[reading.shipment_id] = assessment

        # 8. Alert generation (legacy rules + pipeline-driven alerts).
        # Thermostat-aware expectation when the cargo spec is known (same
        # setpoint the intelligence engine uses), so healthy in-band
        # telemetry does not trip the unreported-failure rule.
        equipment_window = history[-10:]
        equipment_setpoint = None
        if shipment is not None:
            equipment_spec = shipment.holdover_spec
            equipment_setpoint = (
                equipment_spec.min_temp + equipment_spec.max_temp
            ) / 2.0
        equipment_alert = self.intelligence_engine.equipment_monitor.detect_failure(
            compressor_status=reading.compressor_status,
            temperature_history=[r.temperature for r in equipment_window]
            + [reading.temperature],
            timestamps=[r.timestamp.timestamp() for r in equipment_window]
            + [reading.timestamp.timestamp()],
            ambient_temp=ambient,
            door_open=reading.door_state.value == "open",
            setpoint_temp=equipment_setpoint,
        )
        alert = self._build_alert(
            reading,
            trust=trust,
            reported_trust=reported_trust,
            anomaly_result=anomaly_result,
            equipment_alert=equipment_alert,
            assessment=assessment,
        )
        if alert:
            self.store.save_alert(alert.model_dump(mode="json"))
            self._active_alert_keys.add((alert.shipment_id, alert.type))
            await manager.broadcast_alert(alert.model_dump(mode="json"))
            await self.webhook_notifier.notify(alert)
            self.append_audit_entry(
                event_type="alert_created",
                shipment_id=alert.shipment_id,
                data={"alert_id": alert.alert_id, "type": alert.type.value},
            )

        self.append_audit_entry(
            event_type="sensor_reading",
            shipment_id=reading.shipment_id,
            data={
                "reading_id": reading.reading_id,
                "temperature": reading.temperature,
                "humidity": reading.humidity,
                "trust_score": reading.trust_score,
                "sequence_number": reading.sequence_number,
            },
        )

    def _recent_readings(
        self, shipment_id: str, exclude_id: Optional[str] = None, limit: int = 50
    ) -> list[SensorReading]:
        """Recent readings ordered oldest → newest."""
        readings = self.list_readings(shipment_id, limit=limit + 5)
        readings = [r for r in readings if r.reading_id != exclude_id]
        readings.sort(key=lambda r: r.timestamp)
        return readings[-limit:]

    # ------------------------------------------------------------------
    # Phase 4: offline queue + reconnect reconciliation
    # ------------------------------------------------------------------
    def _signal_loss_active(self, shipment_id: str) -> bool:
        """Read-only peek at the simulation's connectivity flag.

        The simulation engine owns ``signal_loss``; the runtime only
        observes it (scenario effects set it, scenario expiry resets it).
        """
        state = self.engine.simulations.get(shipment_id)
        return bool(getattr(state, "signal_loss", False))

    async def _reconcile_offline_queue(self, shipment_id: str) -> None:
        """Flush buffered readings once connectivity is restored.

        Reconciliation runs through the replay detector: a queued reading
        is re-delivered only if its sequence number was legitimately
        accepted (defensive against detector resets or entries left over
        from a dead simulation session). Unreconcilable entries are
        marked ``discarded`` and audited, never silently dropped.
        """
        queued = self.store.list_queued_readings(shipment_id)
        if not queued:
            return
        if self._signal_loss_active(shipment_id):
            return  # still down — keep buffering

        flushed: list[str] = []
        discarded: list[str] = []
        for reading_data in queued:
            reading_id = reading_data.get("reading_id")
            sequence_number = reading_data.get("sequence_number")

            if not self.replay_detector.is_sequence_accepted(
                shipment_id, sequence_number
            ):
                self.store.set_queue_status(reading_id, "discarded")
                discarded.append(reading_id)
                continue

            try:
                reading = SensorReading.model_validate(reading_data)
            except ValidationError:
                # Malformed queue entry: quarantine, do not deliver.
                self.store.set_queue_status(reading_id, "discarded")
                discarded.append(reading_id)
                continue

            await manager.broadcast_telemetry(shipment_id, reading)
            self.store.set_queue_status(reading_id, "flushed")
            flushed.append(reading_id)

        self.append_audit_entry(
            event_type="telemetry_flushed",
            shipment_id=shipment_id,
            data={
                "flushed_count": len(flushed),
                "discarded_count": len(discarded),
                "reading_ids": (flushed + discarded)[:50],
            },
        )

    def get_queue_status(self, shipment_id: str) -> dict:
        """Offline-queue status for a shipment (REST ``/queue-status``)."""
        queued = self.store.list_queued_readings(shipment_id)
        timestamps = [r.get("timestamp") for r in queued if r.get("timestamp")]
        sequences = [
            r.get("sequence_number")
            for r in queued
            if r.get("sequence_number") is not None
        ]
        return {
            "shipment_id": shipment_id,
            "signal_loss_active": self._signal_loss_active(shipment_id),
            "queued_count": len(queued),
            "oldest_queued_at": min(timestamps) if timestamps else None,
            "newest_queued_at": max(timestamps) if timestamps else None,
            "next_sequence_number": min(sequences) if sequences else None,
            "total_queued_all_shipments": self.store.queue_depth(),
        }

    def reset_demo(self) -> dict:
        """Destructive demo reset (route-gated on ``DEMO_MODE``).

        Stops every simulation, wipes readings/alerts/audit/queue,
        re-seeds the demo shipments, and records a ``demo_reset`` audit
        entry as the first link of a fresh audit chain.
        """
        for shipment_id in list(self.engine.simulations.keys()):
            self.engine.stop_simulation(shipment_id)
        # The speed multiplier is engine-global, not per-simulation: a reset
        # must restore the default 1x or every post-reset run would inherit
        # whatever speed the last demo left behind.
        self.engine.speed_multiplier = 1.0

        # In-memory security/intelligence state.
        self._active_alert_keys.clear()
        self._latest_assessments.clear()
        self._last_audit_hash = None
        self.replay_detector.reset()

        # Persisted state: wipe, re-seed, then open a fresh audit chain.
        self.store.reset_demo_data()
        self.seed_demo_data()
        entry = self.append_audit_entry(
            event_type="demo_reset",
            shipment_id=None,
            data={"shipments_seeded": len(self.store.list_shipments())},
        )
        return {
            "status": "reset",
            "shipments_seeded": len(self.store.list_shipments()),
            "cleared": ["readings", "alerts", "audit_entries", "offline_queue", "shipments"],
            "audit_entry_id": entry.entry_id,
        }

    # ------------------------------------------------------------------
    # Phase 3: risk/recommendation accessors (REST endpoints)
    # ------------------------------------------------------------------
    def get_risk_assessment(self, shipment_id: str) -> Optional[ShipmentRiskAssessment]:
        """Latest intelligence assessment for a shipment (if computed)."""
        return self._latest_assessments.get(shipment_id)

    def get_recommendations(self, shipment_id: str) -> Optional[dict]:
        """Recommended action + cited evidence factors for a shipment."""
        assessment = self._latest_assessments.get(shipment_id)
        if assessment is None:
            return None
        return {
            "shipment_id": shipment_id,
            "recommended_action": assessment.recommended_action,
            "overall_risk": assessment.overall_risk,
            "risk_score": assessment.risk_score,
            "confidence": assessment.confidence,
            "cited_evidence": [
                {
                    "id": f.id,
                    "category": f.category,
                    "level": f.level,
                    "evidence": f.evidence,
                }
                for f in assessment.contributing_factors
            ],
        }

    def _build_alert(
        self,
        reading: SensorReading,
        *,
        trust: Optional[TrustScore] = None,
        reported_trust: Optional[int] = None,
        anomaly_result=None,
        equipment_alert=None,
        assessment=None,
    ) -> Optional[Alert]:
        # --- Tamper: legacy reported-score rule + computed untrusted rule ---
        effective_trust = (
            reported_trust if reported_trust is not None
            else (trust.score if trust is not None else reading.trust_score)
        )
        untrusted_computed = trust is not None and trust.level == "untrusted"
        if (effective_trust is not None and effective_trust < 50) or untrusted_computed:
            alert_type = AlertType.TAMPER_DETECTED
            key = (reading.shipment_id, alert_type)
            if key in self._active_alert_keys:
                pass  # fall through to other alert types below
            else:
                evidence: dict = {
                    "trust_score": effective_trust,
                    "temperature": reading.temperature,
                    "sequence_number": reading.sequence_number,
                }
                if trust is not None:
                    evidence["trust_breakdown"] = {
                        name: {
                            "points": dim.points,
                            "max_points": dim.max_points,
                            "detail": dim.detail,
                        }
                        for name, dim in trust.dimensions.items()
                    }
                    evidence["hmac_valid"] = trust.factors.get("hmac_valid")
                    evidence["caps_applied"] = trust.caps_applied
                if anomaly_result is not None and anomaly_result.anomalies:
                    evidence["anomalies"] = [
                        {"type": a.type, "severity": a.severity, "description": a.description}
                        for a in anomaly_result.anomalies
                    ]
                message = (
                    "Reported telemetry contradicts the expected physics state"
                    + (" (valid signature — physically inconsistent)."
                       if trust is not None and trust.factors.get("hmac_valid")
                       else ".")
                )
                return Alert(
                    alert_id=f"alert-{uuid.uuid4().hex}",
                    shipment_id=reading.shipment_id,
                    type=alert_type,
                    severity=AlertSeverity.CRITICAL,
                    message=message,
                    recommended_action=(
                        "Quarantine the device and verify the physical cargo temperature."
                    ),
                    timestamp=datetime.utcnow(),
                    evidence=evidence,
                    incident_location=reading.location,
                )

        shipment = self.get_shipment(reading.shipment_id)

        # --- Anomaly (statistical / pattern-based, not physics) ---
        if (
            anomaly_result is not None
            and anomaly_result.is_anomalous
            and (reading.shipment_id, AlertType.ANOMALY) not in self._active_alert_keys
        ):
            non_physics = [
                a
                for a in anomaly_result.anomalies
                if a.type != "physics_contradiction"
            ]
            if non_physics:
                return Alert(
                    alert_id=f"alert-{uuid.uuid4().hex}",
                    shipment_id=reading.shipment_id,
                    type=AlertType.ANOMALY,
                    severity=(
                        AlertSeverity.HIGH
                        if any(a.severity == "high" for a in non_physics)
                        else AlertSeverity.MEDIUM
                    ),
                    message=(
                        f"{len(non_physics)} sensor anomalie(s) detected: "
                        + "; ".join(a.description for a in non_physics[:2])
                    ),
                    recommended_action="Cross-check sensor readings against adjacent sensors.",
                    timestamp=datetime.utcnow(),
                    evidence={
                        "anomaly_score": anomaly_result.anomaly_score,
                        "anomalies": [
                            {"type": a.type, "severity": a.severity, "evidence": a.evidence}
                            for a in non_physics
                        ],
                    },
                    incident_location=reading.location,
                )

        # --- Equipment failure ---
        if (
            equipment_alert is not None
            and equipment_alert.has_alert
            and equipment_alert.severity in ("high", "critical")
            and (reading.shipment_id, AlertType.EQUIPMENT_FAILURE) not in self._active_alert_keys
        ):
            return Alert(
                alert_id=f"alert-{uuid.uuid4().hex}",
                shipment_id=reading.shipment_id,
                type=AlertType.EQUIPMENT_FAILURE,
                severity=(
                    AlertSeverity.CRITICAL
                    if equipment_alert.severity == "critical"
                    else AlertSeverity.HIGH
                ),
                message=equipment_alert.reason or "Equipment anomaly detected.",
                recommended_action="Dispatch maintenance / arrange backup cooling.",
                timestamp=datetime.utcnow(),
                evidence={
                    "alert_type": equipment_alert.alert_type,
                    "evidence": equipment_alert.evidence,
                },
                incident_location=reading.location,
            )

        if not shipment:
            return None

        # --- Spoilage: legacy outside-range rule + critical prediction ---
        spec = shipment.holdover_spec
        outside_range = reading.temperature < spec.min_temp or reading.temperature > spec.max_temp
        spoilage_critical = (
            assessment is not None
            and assessment.spoilage is not None
            and assessment.spoilage.level == "critical"
        )
        if outside_range or spoilage_critical:
            alert_type = AlertType.SPOILAGE_RISK
            key = (reading.shipment_id, alert_type)
            if key not in self._active_alert_keys:
                severity = (
                    AlertSeverity.CRITICAL
                    if reading.temperature > spec.max_temp + 2
                    or reading.temperature < spec.min_temp - 2
                    or spoilage_critical
                    else AlertSeverity.HIGH
                )
                evidence: dict = {
                    "temperature": reading.temperature,
                    "safe_min": spec.min_temp,
                    "safe_max": spec.max_temp,
                }
                if assessment is not None and assessment.spoilage is not None:
                    evidence["spoilage"] = {
                        "level": assessment.spoilage.level,
                        "probability": assessment.spoilage.probability,
                        "holdover_remaining": assessment.spoilage.holdover_remaining,
                        "reason": assessment.spoilage.reason,
                        "risk_factor_id": "cold_chain:1",
                    }
                return Alert(
                    alert_id=f"alert-{uuid.uuid4().hex}",
                    shipment_id=reading.shipment_id,
                    type=alert_type,
                    severity=severity,
                    message=f"Temperature {reading.temperature:.1f}°C is outside the safe range.",
                    recommended_action="Reroute to the nearest verified cold depot.",
                    timestamp=datetime.utcnow(),
                    evidence=evidence,
                    incident_location=reading.location,
                )
        return None

    async def broadcast_simulation_event(self, event_data: dict) -> None:
        await manager.broadcast_simulation_event(event_data)
