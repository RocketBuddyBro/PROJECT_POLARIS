"""Replay detection for telemetry streams.

Tracks per-shipment sequence numbers and timestamps to catch:

- **Replayed messages** — a sequence number already seen, or a timestamp
  older than the newest message accepted for that shipment.
- **Possible packet loss** — sequence gaps larger than a threshold
  (flagged, not rejected: gaps mean messages were lost, not forged).

In-memory per process; sufficient for the hackathon prototype. A
production deployment would persist seen sequences per shipment.
"""

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Dict, List, Optional, Set


@dataclass(frozen=True)
class ReplayCheckResult:
    """Outcome of a replay check."""

    is_replay: bool
    reason: Optional[str]
    possible_packet_loss: bool
    sequence_gap: Optional[int] = None


@dataclass
class _ShipmentReplayState:
    seen_sequences: Set[int] = field(default_factory=set)
    last_sequence: Optional[int] = None
    last_timestamp: Optional[datetime] = None


def _as_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


class ReplayDetector:
    """Per-shipment sequence/timestamp replay detection."""

    def __init__(self, gap_threshold: int = 10) -> None:
        self._gap_threshold = gap_threshold
        self._states: Dict[str, _ShipmentReplayState] = {}

    def _state(self, shipment_id: str) -> _ShipmentReplayState:
        return self._states.setdefault(shipment_id, _ShipmentReplayState())

    def check(
        self,
        shipment_id: str,
        sequence_number: Optional[int],
        timestamp: datetime,
    ) -> ReplayCheckResult:
        """Check a message without recording it (read-only)."""
        state = self._state(shipment_id)
        ts = _as_utc(timestamp)

        # 1. Duplicate sequence number → replay.
        if sequence_number is not None and sequence_number in state.seen_sequences:
            return ReplayCheckResult(
                is_replay=True,
                reason=f"Sequence number {sequence_number} already seen for "
                       f"shipment {shipment_id}.",
                possible_packet_loss=False,
            )

        # 2. Timestamp older than the newest accepted message → replay/stale.
        if state.last_timestamp is not None and ts < state.last_timestamp:
            return ReplayCheckResult(
                is_replay=True,
                reason=f"Timestamp {ts.isoformat()} is older than the last "
                       f"accepted message ({state.last_timestamp.isoformat()}).",
                possible_packet_loss=False,
            )

        # 3. Sequence gap → possible packet loss (informational).
        gap = None
        possible_loss = False
        if (
            sequence_number is not None
            and state.last_sequence is not None
            and sequence_number > state.last_sequence
        ):
            gap = sequence_number - state.last_sequence - 1
            if gap > self._gap_threshold:
                possible_loss = True

        return ReplayCheckResult(
            is_replay=False,
            reason=None,
            possible_packet_loss=possible_loss,
            sequence_gap=gap,
        )

    def record(
        self,
        shipment_id: str,
        sequence_number: Optional[int],
        timestamp: datetime,
    ) -> None:
        """Record an accepted message as the new baseline."""
        state = self._state(shipment_id)
        ts = _as_utc(timestamp)
        if sequence_number is not None:
            state.seen_sequences.add(sequence_number)
            if state.last_sequence is None or sequence_number > state.last_sequence:
                state.last_sequence = sequence_number
        if state.last_timestamp is None or ts > state.last_timestamp:
            state.last_timestamp = ts

    def process(
        self,
        shipment_id: str,
        sequence_number: Optional[int],
        timestamp: datetime,
        accept: bool = True,
    ) -> ReplayCheckResult:
        """Check then (optionally) record in one call."""
        result = self.check(shipment_id, sequence_number, timestamp)
        if accept and not result.is_replay:
            self.record(shipment_id, sequence_number, timestamp)
        return result

    def is_sequence_accepted(
        self, shipment_id: str, sequence_number: Optional[int]
    ) -> bool:
        """Whether this sequence was legitimately accepted for the shipment.

        Used by the Phase 4 offline-queue flush to reconcile buffered
        readings against replay-detection state: readings whose sequence
        is no longer known (e.g. the detector was reset, or the entry
        belongs to a dead simulation session) are not re-delivered.
        Readings without a sequence number cannot be reconciled this way
        and are considered acceptable (the queue table is the record).
        """
        if sequence_number is None:
            return True
        state = self._states.get(shipment_id)
        return state is not None and sequence_number in state.seen_sequences

    def reset(self, shipment_id: Optional[str] = None) -> None:
        """Forget state (all shipments, or one)."""
        if shipment_id is None:
            self._states.clear()
        else:
            self._states.pop(shipment_id, None)