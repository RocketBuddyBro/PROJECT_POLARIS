"""Tests for cross-sensor consistency rules and outbound webhook alerts."""

from datetime import datetime, timedelta

import httpx
import pytest

from app.core.notifications.webhook import WebhookNotifier, format_alert_message
from app.core.security.physics_validator import PhysicsValidator
from app.models.alert import Alert, AlertSeverity, AlertType
from app.models.sensor import CompressorStatus, DoorState, Location, SensorReading


def _reading(
    temp: float = 4.0,
    humidity: float = 65.0,
    door: DoorState = DoorState.CLOSED,
    compressor: CompressorStatus = CompressorStatus.WORKING,
    lat: float = 13.0827,
    lon: float = 80.2707,
    offset_s: int = 0,
    seq: int = 1,
) -> SensorReading:
    return SensorReading(
        reading_id=f"r-{seq}",
        shipment_id="VAC-TEST-001",
        timestamp=datetime(2026, 12, 28, 10, 0, 0) + timedelta(seconds=offset_s),
        temperature=temp,
        humidity=humidity,
        door_state=door,
        compressor_status=compressor,
        location=Location(lat=lat, lon=lon),
        sequence_number=seq,
    )


def _alert(
    alert_type: AlertType = AlertType.TAMPER_DETECTED,
    severity: AlertSeverity = AlertSeverity.CRITICAL,
    shipment_id: str = "VAC-TEST-001",
) -> Alert:
    return Alert(
        alert_id="a-1",
        shipment_id=shipment_id,
        type=alert_type,
        severity=severity,
        message="Sensor contradicted physics",
        timestamp=datetime(2026, 12, 28, 10, 0, 0),
        evidence={"trust_score": 32, "hmac_valid": True},
    )


def test_closed_door_working_compressor_steep_temp_rise_flagged():
    validator = PhysicsValidator()
    prev = _reading(temp=4.0, offset_s=0, seq=1)
    curr = _reading(temp=6.0, offset_s=10, seq=2)  # +2.0°C in 10s, door closed, compressor working

    result = validator.validate_reading(curr, previous=prev)
    names = {c["name"]: c for c in result.checks}
    assert names["compressor_thermal_consistency"]["passed"] is False
    assert any("Cross-sensor contradiction" in c for c in result.contradictions)


def test_closed_door_working_compressor_stable_temp_passes():
    validator = PhysicsValidator()
    prev = _reading(temp=4.0, offset_s=0, seq=1)
    curr = _reading(temp=4.1, offset_s=10, seq=2)

    result = validator.validate_reading(curr, previous=prev)
    names = {c["name"]: c for c in result.checks}
    assert names["compressor_thermal_consistency"]["passed"] is True


def test_gps_teleportation_flagged():
    validator = PhysicsValidator()
    prev = _reading(lat=13.0827, lon=80.2707, offset_s=0, seq=1)  # Chennai
    curr = _reading(lat=12.9716, lon=77.5946, offset_s=10, seq=2)  # Bengaluru in 10s!

    result = validator.validate_reading(curr, previous=prev)
    names = {c["name"]: c for c in result.checks}
    assert names["gps_movement"]["passed"] is False
    assert any("GPS consistency contradiction" in c for c in result.contradictions)


def test_stationary_truck_gps_passes():
    validator = PhysicsValidator()
    prev = _reading(lat=13.0827, lon=80.2707, offset_s=0, seq=1)
    curr = _reading(lat=13.0827, lon=80.2707, offset_s=10, seq=2)

    result = validator.validate_reading(curr, previous=prev)
    names = {c["name"]: c for c in result.checks}
    assert names["gps_movement"]["passed"] is True


@pytest.mark.asyncio
async def test_webhook_unconfigured_is_silent_noop():
    notifier = WebhookNotifier(
        discord_webhook_url="", telegram_bot_token="", telegram_chat_id=""
    )
    assert notifier.is_configured is False
    res = await notifier.notify(_alert())
    assert res == {"discord": False, "telegram": False}


@pytest.mark.asyncio
async def test_webhook_dispatches_discord_and_telegram_with_cooldown():
    calls = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(str(request.url))
        return httpx.Response(204)

    notifier = WebhookNotifier(
        discord_webhook_url="https://discord.example/hook",
        telegram_bot_token="tok123",
        telegram_chat_id="999",
        cooldown_seconds=60,
        transport=httpx.MockTransport(handler),
    )

    first = await notifier.notify(_alert(), now=100.0)
    assert first == {"discord": True, "telegram": True}
    assert len(calls) == 2

    # Within cooldown -> suppressed
    second = await notifier.notify(_alert(), now=120.0)
    assert second == {"discord": False, "telegram": False}
    assert len(calls) == 2

    # After cooldown -> sent again
    third = await notifier.notify(_alert(), now=165.0)
    assert third == {"discord": True, "telegram": True}
    assert len(calls) == 4


@pytest.mark.asyncio
async def test_webhook_ignores_non_critical_alert_types():
    called = False

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal called
        called = True
        return httpx.Response(204)

    notifier = WebhookNotifier(
        discord_webhook_url="https://discord.example/hook",
        transport=httpx.MockTransport(handler),
    )
    res = await notifier.notify(_alert(alert_type=AlertType.SPOILAGE_RISK))
    assert res == {"discord": False, "telegram": False}
    assert called is False


def test_format_alert_message_includes_evidence():
    msg = format_alert_message(_alert())
    assert "VAC-TEST-001" in msg
    assert "TAMPER DETECTED" in msg
    assert "32/100" in msg
    assert "True" in msg
