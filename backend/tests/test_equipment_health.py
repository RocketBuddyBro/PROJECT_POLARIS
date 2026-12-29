from app.core.intelligence.equipment import EquipmentHealthMonitor
from app.models.sensor import CompressorStatus


def test_off_compressor_skips_behavioural_failure_detection():
    monitor = EquipmentHealthMonitor()

    result = monitor.detect_failure(
        compressor_status=CompressorStatus.OFF,
        temperature_history=[4.0, 15.0],
        timestamps=[0.0, 60.0],
        ambient_temp=30.0,
    )

    assert result.has_alert is False
    assert result.evidence["compressor_status"] == "off"


def test_failed_compressor_still_triggers_critical_alert():
    monitor = EquipmentHealthMonitor()

    result = monitor.detect_failure(
        compressor_status=CompressorStatus.FAILED,
        temperature_history=[4.0],
    )

    assert result.has_alert is True
    assert result.alert_type == "compressor_failed"
    assert result.severity == "critical"


def test_degraded_compressor_still_triggers_medium_alert():
    monitor = EquipmentHealthMonitor()

    result = monitor.detect_failure(
        compressor_status=CompressorStatus.DEGRADED,
        temperature_history=[4.0],
    )

    assert result.has_alert is True
    assert result.alert_type == "compressor_degraded"
    assert result.severity == "medium"
