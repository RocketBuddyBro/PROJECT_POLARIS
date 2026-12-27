"""Application runtime state and POLARIS event processing."""

import hashlib
import json
import uuid
from datetime import datetime
from pathlib import Path
from typing import Optional

from app.api.websocket import manager
from app.core.simulation.engine import SimulationEngine
from app.db.storage import SQLiteStore
from app.models.alert import Alert, AlertType, AlertSeverity
from app.models.audit import AuditEntry, AuditVerification
from app.models.sensor import SensorReading
from app.models.shipment import Shipment


class RuntimeState:
    """Coordinates persistence, simulation callbacks, alerts, and audit."""

    def __init__(self, store: SQLiteStore, engine: SimulationEngine):
        self.store = store
        self.engine = engine
        self._active_alert_keys: set[tuple[str, AlertType]] = set()
        self._last_audit_hash: Optional[str] = None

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

        data_path = next(
            (
                parent / "data" / "demo_shipments.json"
                for parent in Path(__file__).resolve().parents
                if (parent / "data" / "demo_shipments.json").exists()
            ),
            None,
        )
        if data_path is None:
            return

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

    async def handle_telemetry(self, reading: SensorReading) -> None:
        self.store.save_reading(reading.model_dump(mode="json"))
        await manager.broadcast_telemetry(reading.shipment_id, reading)

        alert = self._build_alert(reading)
        if alert:
            self.store.save_alert(alert.model_dump(mode="json"))
            self._active_alert_keys.add((alert.shipment_id, alert.type))
            await manager.broadcast_alert(alert.model_dump(mode="json"))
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

    def _build_alert(self, reading: SensorReading) -> Optional[Alert]:
        if reading.trust_score is not None and reading.trust_score < 50:
            alert_type = AlertType.TAMPER_DETECTED
            key = (reading.shipment_id, alert_type)
            if key in self._active_alert_keys:
                return None
            return Alert(
                alert_id=f"alert-{uuid.uuid4().hex}",
                shipment_id=reading.shipment_id,
                type=alert_type,
                severity=AlertSeverity.CRITICAL,
                message="Reported telemetry contradicts the expected physics state.",
                recommended_action="Quarantine the device and verify the physical cargo temperature.",
                timestamp=datetime.utcnow(),
                evidence={
                    "trust_score": reading.trust_score,
                    "temperature": reading.temperature,
                    "sequence_number": reading.sequence_number,
                },
            )

        shipment = self.get_shipment(reading.shipment_id)
        if not shipment:
            return None

        spec = shipment.holdover_spec
        outside_range = reading.temperature < spec.min_temp or reading.temperature > spec.max_temp
        alert_type = AlertType.SPOILAGE_RISK
        key = (reading.shipment_id, alert_type)
        if outside_range and key not in self._active_alert_keys:
            severity = (
                AlertSeverity.CRITICAL
                if reading.temperature > spec.max_temp + 2
                or reading.temperature < spec.min_temp - 2
                else AlertSeverity.HIGH
            )
            return Alert(
                alert_id=f"alert-{uuid.uuid4().hex}",
                shipment_id=reading.shipment_id,
                type=alert_type,
                severity=severity,
                message=f"Temperature {reading.temperature:.1f}°C is outside the safe range.",
                recommended_action="Reroute to the nearest verified cold depot.",
                timestamp=datetime.utcnow(),
                evidence={
                    "temperature": reading.temperature,
                    "safe_min": spec.min_temp,
                    "safe_max": spec.max_temp,
                },
            )
        return None

    async def broadcast_simulation_event(self, event_data: dict) -> None:
        await manager.broadcast_simulation_event(event_data)
