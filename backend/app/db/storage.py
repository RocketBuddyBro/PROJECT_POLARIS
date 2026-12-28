"""SQLite persistence for POLARIS runtime data."""

import json
import sqlite3
from datetime import datetime
from pathlib import Path
from typing import Any, Optional


class SQLiteStore:
    """Small repository that persists the demo's runtime entities."""

    def __init__(self, database_url: str):
        self.database_url = database_url
        self.database_path = self._database_path(database_url)

    @staticmethod
    def _database_path(database_url: str) -> str:
        prefix = "sqlite:///"
        if not database_url.startswith(prefix):
            raise ValueError("Only sqlite:/// database URLs are supported")

        path = database_url[len(prefix):]
        if path == ":memory:":
            return path

        database_path = Path(path)
        if not database_path.is_absolute():
            database_path = Path.cwd() / database_path
        database_path.parent.mkdir(parents=True, exist_ok=True)
        return str(database_path)

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.database_path)
        connection.row_factory = sqlite3.Row
        return connection

    def initialize(self) -> None:
        with self._connect() as connection:
            connection.executescript(
                """
                CREATE TABLE IF NOT EXISTS shipments (
                    shipment_id TEXT PRIMARY KEY,
                    data TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS readings (
                    reading_id TEXT PRIMARY KEY,
                    shipment_id TEXT NOT NULL,
                    timestamp TEXT NOT NULL,
                    data TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS alerts (
                    alert_id TEXT PRIMARY KEY,
                    shipment_id TEXT NOT NULL,
                    timestamp TEXT NOT NULL,
                    data TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS audit_entries (
                    sequence INTEGER PRIMARY KEY,
                    entry_id TEXT NOT NULL,
                    timestamp TEXT NOT NULL,
                    data TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS offline_queue (
                    queue_id INTEGER PRIMARY KEY AUTOINCREMENT,
                    shipment_id TEXT NOT NULL,
                    reading_id TEXT NOT NULL UNIQUE,
                    sequence_number INTEGER,
                    queued_at TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'queued',
                    flushed_at TEXT,
                    data TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_readings_shipment
                    ON readings(shipment_id, timestamp);
                CREATE INDEX IF NOT EXISTS idx_alerts_shipment
                    ON alerts(shipment_id, timestamp);
                CREATE UNIQUE INDEX IF NOT EXISTS idx_audit_entry_id
                    ON audit_entries(entry_id);
                CREATE INDEX IF NOT EXISTS idx_offline_queue_shipment
                    ON offline_queue(shipment_id, status);
                """
            )

    @staticmethod
    def _serialize(data: Any) -> str:
        return json.dumps(data, sort_keys=True, separators=(",", ":"))

    @staticmethod
    def _deserialize(value: str) -> Any:
        return json.loads(value)

    def save_shipment(self, shipment_data: dict) -> None:
        with self._connect() as connection:
            connection.execute(
                "INSERT OR REPLACE INTO shipments (shipment_id, data) VALUES (?, ?)",
                (shipment_data["shipment_id"], self._serialize(shipment_data)),
            )

    def list_shipments(self) -> list[dict]:
        with self._connect() as connection:
            rows = connection.execute(
                "SELECT data FROM shipments ORDER BY shipment_id"
            ).fetchall()
        return [self._deserialize(row["data"]) for row in rows]

    def get_shipment(self, shipment_id: str) -> Optional[dict]:
        with self._connect() as connection:
            row = connection.execute(
                "SELECT data FROM shipments WHERE shipment_id = ?", (shipment_id,)
            ).fetchone()
        return self._deserialize(row["data"]) if row else None

    def save_reading(self, reading_data: dict) -> None:
        with self._connect() as connection:
            connection.execute(
                """
                INSERT OR REPLACE INTO readings
                    (reading_id, shipment_id, timestamp, data)
                VALUES (?, ?, ?, ?)
                """,
                (
                    reading_data["reading_id"],
                    reading_data["shipment_id"],
                    reading_data["timestamp"],
                    self._serialize(reading_data),
                ),
            )

    def list_readings(self, shipment_id: str, limit: int = 100) -> list[dict]:
        with self._connect() as connection:
            rows = connection.execute(
                """
                SELECT data FROM readings
                WHERE shipment_id = ?
                ORDER BY timestamp DESC
                LIMIT ?
                """,
                (shipment_id, limit),
            ).fetchall()
        return [self._deserialize(row["data"]) for row in rows]

    def save_alert(self, alert_data: dict) -> None:
        with self._connect() as connection:
            connection.execute(
                """
                INSERT OR REPLACE INTO alerts
                    (alert_id, shipment_id, timestamp, data)
                VALUES (?, ?, ?, ?)
                """,
                (
                    alert_data["alert_id"],
                    alert_data["shipment_id"],
                    alert_data["timestamp"],
                    self._serialize(alert_data),
                ),
            )

    def list_alerts(self, shipment_id: Optional[str] = None) -> list[dict]:
        query = "SELECT data FROM alerts"
        parameters: tuple = ()
        if shipment_id:
            query += " WHERE shipment_id = ?"
            parameters = (shipment_id,)
        query += " ORDER BY timestamp DESC"

        with self._connect() as connection:
            rows = connection.execute(query, parameters).fetchall()
        return [self._deserialize(row["data"]) for row in rows]

    def save_audit_entry(self, entry_data: dict) -> None:
        with self._connect() as connection:
            sequence = connection.execute(
                "SELECT COALESCE(MAX(sequence), 0) + 1 FROM audit_entries"
            ).fetchone()[0]
            connection.execute(
                """
                INSERT INTO audit_entries
                    (sequence, entry_id, timestamp, data)
                VALUES (?, ?, ?, ?)
                """,
                (
                    sequence,
                    entry_data["entry_id"],
                    entry_data["timestamp"],
                    self._serialize(entry_data),
                ),
            )

    def list_audit_entries(self, limit: int = 50) -> list[dict]:
        with self._connect() as connection:
            rows = connection.execute(
                "SELECT data FROM audit_entries ORDER BY sequence DESC LIMIT ?",
                (limit,),
            ).fetchall()
        return [self._deserialize(row["data"]) for row in reversed(rows)]

    # ------------------------------------------------------------------
    # Phase 4: offline queue (signal-loss buffering + reconnect flush)
    # ------------------------------------------------------------------
    def enqueue_offline_reading(self, reading_data: dict) -> None:
        """Buffer a reading for delayed delivery while signal is lost.

        ``reading_id`` is unique, so re-enqueuing the same reading is
        idempotent (natural dedup at the persistence layer).
        """
        with self._connect() as connection:
            connection.execute(
                """
                INSERT OR REPLACE INTO offline_queue
                    (shipment_id, reading_id, sequence_number, queued_at,
                     status, data)
                VALUES (?, ?, ?, ?, 'queued', ?)
                """,
                (
                    reading_data["shipment_id"],
                    reading_data["reading_id"],
                    reading_data.get("sequence_number"),
                    reading_data.get("timestamp"),
                    self._serialize(reading_data),
                ),
            )

    def list_queued_readings(self, shipment_id: str) -> list[dict]:
        """Queued (not yet flushed) readings, oldest sequence first."""
        with self._connect() as connection:
            rows = connection.execute(
                """
                SELECT data FROM offline_queue
                WHERE shipment_id = ? AND status = 'queued'
                ORDER BY sequence_number IS NULL, sequence_number, queue_id
                """,
                (shipment_id,),
            ).fetchall()
        return [self._deserialize(row["data"]) for row in rows]

    def set_queue_status(self, reading_id: str, status: str) -> None:
        """Mark a queue entry ``flushed`` or ``discarded``."""
        with self._connect() as connection:
            connection.execute(
                """
                UPDATE offline_queue
                SET status = ?, flushed_at = ?
                WHERE reading_id = ?
                """,
                (
                    status,
                    datetime.utcnow().isoformat() if status == "flushed" else None,
                    reading_id,
                ),
            )

    def queue_depth(self, shipment_id: Optional[str] = None) -> int:
        """Number of readings waiting in the offline queue."""
        with self._connect() as connection:
            if shipment_id:
                row = connection.execute(
                    "SELECT COUNT(*) FROM offline_queue "
                    "WHERE shipment_id = ? AND status = 'queued'",
                    (shipment_id,),
                ).fetchone()
            else:
                row = connection.execute(
                    "SELECT COUNT(*) FROM offline_queue WHERE status = 'queued'"
                ).fetchone()
        return int(row[0])

    def reset_demo_data(self) -> None:
        """Wipe all runtime tables (destructive; demo reset only)."""
        with self._connect() as connection:
            connection.executescript(
                """
                DELETE FROM readings;
                DELETE FROM alerts;
                DELETE FROM audit_entries;
                DELETE FROM offline_queue;
                DELETE FROM shipments;
                """
            )
