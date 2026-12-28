"""Tests for replay detection."""

from datetime import datetime, timedelta, timezone

import pytest

from app.core.security.replay import ReplayDetector

T0 = datetime(2026, 12, 28, 10, 0, 0, tzinfo=timezone.utc)


@pytest.fixture()
def detector():
    return ReplayDetector(gap_threshold=10)


def test_first_message_accepted(detector):
    result = detector.process("S1", sequence_number=1, timestamp=T0)
    assert not result.is_replay
    assert not result.possible_packet_loss


def test_duplicate_sequence_is_replay(detector):
    detector.process("S1", sequence_number=1, timestamp=T0)
    result = detector.process("S1", sequence_number=1, timestamp=T0 + timedelta(seconds=5))
    assert result.is_replay
    assert "already seen" in result.reason


def test_old_timestamp_is_replay(detector):
    detector.process("S1", sequence_number=5, timestamp=T0 + timedelta(seconds=100))
    result = detector.process(
        "S1", sequence_number=6, timestamp=T0  # timestamp goes backwards
    )
    assert result.is_replay
    assert "older" in result.reason


def test_sequence_gap_below_threshold_not_flagged(detector):
    detector.process("S1", sequence_number=1, timestamp=T0)
    result = detector.process("S1", sequence_number=5, timestamp=T0 + timedelta(seconds=10))
    assert not result.is_replay
    assert not result.possible_packet_loss
    assert result.sequence_gap == 3


def test_sequence_gap_above_threshold_flags_packet_loss(detector):
    detector.process("S1", sequence_number=1, timestamp=T0)
    result = detector.process("S1", sequence_number=25, timestamp=T0 + timedelta(seconds=10))
    assert not result.is_replay  # gap ≠ replay
    assert result.possible_packet_loss
    assert result.sequence_gap == 23


def test_shipments_are_isolated(detector):
    detector.process("S1", sequence_number=1, timestamp=T0)
    result = detector.process("S2", sequence_number=1, timestamp=T0)
    assert not result.is_replay  # same sequence, different shipment


def test_rejected_message_does_not_update_state(detector):
    detector.process("S1", sequence_number=1, timestamp=T0)
    detector.process("S1", sequence_number=1, timestamp=T0 + timedelta(seconds=5))  # replay
    # The legitimate next message must still be accepted.
    result = detector.process("S1", sequence_number=2, timestamp=T0 + timedelta(seconds=10))
    assert not result.is_replay


def test_none_sequence_number_skips_sequence_checks(detector):
    result = detector.process("S1", sequence_number=None, timestamp=T0)
    assert not result.is_replay
    result2 = detector.process("S1", sequence_number=None, timestamp=T0 + timedelta(seconds=5))
    assert not result2.is_replay


def test_out_of_order_but_unseen_sequence_with_old_timestamp(detector):
    detector.process("S1", sequence_number=10, timestamp=T0 + timedelta(seconds=60))
    # Unseen sequence but timestamp older than baseline → replay/stale.
    result = detector.process("S1", sequence_number=7, timestamp=T0)
    assert result.is_replay


def test_reset_clears_state(detector):
    detector.process("S1", sequence_number=1, timestamp=T0)
    detector.reset("S1")
    result = detector.process("S1", sequence_number=1, timestamp=T0)
    assert not result.is_replay


def test_naive_and_aware_timestamps_comparable(detector):
    naive = datetime(2026, 12, 28, 10, 0, 0)  # naive, assumed UTC
    detector.process("S1", sequence_number=1, timestamp=naive)
    aware = datetime(2026, 12, 28, 10, 0, 5, tzinfo=timezone.utc)
    result = detector.process("S1", sequence_number=2, timestamp=aware)
    assert not result.is_replay