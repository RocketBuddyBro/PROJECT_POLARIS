"""Tests for HMAC-SHA256 telemetry signing."""

import hashlib
import hmac

import pytest

from app.core.security.signing import TelemetrySigner


@pytest.fixture()
def signer():
    return TelemetrySigner(secret_key="test-secret-key")


@pytest.fixture()
def payload():
    return {
        "reading_id": "read-001",
        "shipment_id": "VAC-CHN-BLR-001",
        "timestamp": "2026-12-28T10:00:00",
        "temperature": 4.2,
        "humidity": 65.0,
        "sequence_number": 1,
    }


def test_sign_produces_valid_hex_signature(signer, payload):
    signature = signer.sign_telemetry(payload)
    assert isinstance(signature, str)
    assert len(signature) == 64  # SHA-256 hex digest
    int(signature, 16)  # must be valid hex


def test_verify_accepts_valid_signature(signer, payload):
    signature = signer.sign_telemetry(payload)
    assert signer.verify_telemetry(payload, signature) is True


def test_verify_rejects_tampered_payload(signer, payload):
    signature = signer.sign_telemetry(payload)
    tampered = dict(payload)
    tampered["temperature"] = 25.0  # attacker changes the value
    assert signer.verify_telemetry(tampered, signature) is False


def test_verify_rejects_wrong_key(payload):
    signature = TelemetrySigner(secret_key="key-A").sign_telemetry(payload)
    other = TelemetrySigner(secret_key="key-B")
    assert other.verify_telemetry(payload, signature) is False


def test_verify_rejects_garbage_signature(signer, payload):
    assert signer.verify_telemetry(payload, "not-a-real-signature") is False
    assert signer.verify_telemetry(payload, "") is False
    assert signer.verify_telemetry(payload, None) is False


def test_signature_is_key_order_independent(signer):
    """Canonical sorted JSON must make dict order irrelevant."""
    a = {"b": 2, "a": 1, "c": {"y": 2, "x": 1}}
    b = {"a": 1, "c": {"x": 1, "y": 2}, "b": 2}
    assert signer.sign_telemetry(a) == signer.sign_telemetry(b)


def test_signature_field_excluded_from_payload(signer, payload):
    """The signature metadata field must not influence signing."""
    with_signature = dict(payload)
    with_signature["signature"] = "abc123"
    assert signer.sign_telemetry(with_signature) == signer.sign_telemetry(payload)


def test_matches_manual_hmac_computation(signer, payload):
    """Signature must equal a direct HMAC-SHA256 over canonical JSON."""
    import json

    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    expected = hmac.new(
        b"test-secret-key", canonical.encode("utf-8"), hashlib.sha256
    ).hexdigest()
    assert signer.sign_telemetry(payload) == expected


def test_uses_constant_time_comparison(monkeypatch, signer, payload):
    """verify must use hmac.compare_digest, not ==."""
    calls = []
    original = hmac.compare_digest

    def spy(a, b):
        calls.append((a, b))
        return original(a, b)

    monkeypatch.setattr(hmac, "compare_digest", spy)
    signature = signer.sign_telemetry(payload)
    signer.verify_telemetry(payload, signature)
    assert calls, "hmac.compare_digest was not used"


def test_custom_algorithm_supported():
    signer = TelemetrySigner(secret_key="k", algorithm="sha512")
    signature = signer.sign_telemetry({"a": 1})
    assert len(signature) == 128  # SHA-512 hex
    assert signer.verify_telemetry({"a": 1}, signature) is True


def test_invalid_algorithm_rejected():
    with pytest.raises(ValueError):
        TelemetrySigner(secret_key="k", algorithm="md5")