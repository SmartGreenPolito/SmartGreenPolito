"""Unit tests for sensor configuration models and persistence (US-02)."""
import os
import pytest

from src.config.manager import GreenhouseConfigManager
from src.config.models import Sensor


def test_configure_and_reload_sensors_across_greenhouses(tmp_path):
    cfg_file = tmp_path / "greenhouses.json"
    manager = GreenhouseConfigManager(cfg_file)
    manager.create_greenhouse("GH-01", name="Main Unit")
    manager.create_greenhouse("GH-02", name="Propagation Unit")

    temp = manager.configure_sensor(
        greenhouse_id="GH-01",
        sensor_id="TEMP01",
        sensor_type="temperature",
        unit="°C",
        min_threshold=15.0,
        max_threshold=32.0,
    )
    moisture = manager.configure_sensor(
        greenhouse_id="GH-02",
        sensor_id="SOIL01",
        sensor_type="soil_moisture",
        unit="%",
    )

    assert temp.sensor_id == "TEMP01"
    assert temp.id == "TEMP01"
    assert temp.type == "temperature"
    assert moisture.enabled is True

    # Reload from disk to verify JSON persistence
    reloaded = GreenhouseConfigManager(cfg_file)
    fetched_temp = reloaded.get_sensor("TEMP01")
    assert fetched_temp is not None
    assert fetched_temp.greenhouse_id == "GH-01"
    assert fetched_temp.sensor_type == "temperature"
    assert fetched_temp.unit == "°C"
    assert fetched_temp.min_threshold == 15.0
    assert fetched_temp.max_threshold == 32.0

    assert len(reloaded.list_sensors()) == 2
    assert [s.sensor_id for s in reloaded.list_sensors("GH-01")] == ["TEMP01"]
    assert [s.sensor_id for s in reloaded.list_sensors("GH-02")] == ["SOIL01"]


def test_add_sensor_instance_and_immutability(tmp_path):
    manager = GreenhouseConfigManager(tmp_path / "greenhouses.json")
    manager.create_greenhouse("GH-01")

    sensor = Sensor(
        sensor_id="LUX01",
        greenhouse_id="GH-01",
        sensor_type="light",
        unit="lux",
    )
    saved = manager.add_sensor(sensor)
    assert saved.sensor_id == "LUX01"

    with pytest.raises(AttributeError):
        saved.sensor_id = "LUX02"


def test_reject_unknown_greenhouse(tmp_path):
    manager = GreenhouseConfigManager(tmp_path / "greenhouses.json")
    with pytest.raises(ValueError, match="Greenhouse not found"):
        manager.configure_sensor("GH-99", "TEMP01", "temperature", "°C")


def test_reject_duplicate_sensor_id_globally(tmp_path):
    manager = GreenhouseConfigManager(tmp_path / "greenhouses.json")
    manager.create_greenhouse("GH-01")
    manager.create_greenhouse("GH-02")

    manager.configure_sensor("GH-01", "TEMP01", "temperature", "°C")

    # Duplicate in same greenhouse
    with pytest.raises(ValueError, match="Sensor already exists"):
        manager.configure_sensor("GH-01", "TEMP01", "temperature", "°C")

    # Duplicate across different greenhouse
    with pytest.raises(ValueError, match="Sensor already exists"):
        manager.configure_sensor("GH-02", "TEMP01", "humidity", "%")


@pytest.mark.parametrize(
    "kwargs",
    [
        {"sensor_id": "", "greenhouse_id": "GH-01", "sensor_type": "temperature", "unit": "°C"},
        {"sensor_id": "   ", "greenhouse_id": "GH-01", "sensor_type": "temperature", "unit": "°C"},
        {"sensor_id": "S-1", "greenhouse_id": "", "sensor_type": "temperature", "unit": "°C"},
        {"sensor_id": "S-1", "greenhouse_id": "GH-01", "sensor_type": "  ", "unit": "°C"},
        {"sensor_id": "S-1", "greenhouse_id": "GH-01", "sensor_type": "temperature", "unit": ""},
        {
            "sensor_id": "S-1",
            "greenhouse_id": "GH-01",
            "sensor_type": "temperature",
            "unit": "°C",
            "min_threshold": 30.0,
            "max_threshold": 20.0,
        },
        {
            "sensor_id": "S-1",
            "greenhouse_id": "GH-01",
            "sensor_type": "temperature",
            "unit": "°C",
            "min_threshold": 25.0,
            "max_threshold": 25.0,
        },
        {
            "sensor_id": "S-1",
            "greenhouse_id": "GH-01",
            "sensor_type": "temperature",
            "unit": "°C",
            "min_threshold": float("nan"),
        },
        {
            "sensor_id": "S-1",
            "greenhouse_id": "GH-01",
            "sensor_type": "temperature",
            "unit": "°C",
            "enabled": "yes",
        },
    ],
)
def test_reject_invalid_sensor_fields(kwargs):
    with pytest.raises(ValueError):
        Sensor(**kwargs)


def test_update_and_remove_sensor(tmp_path):
    cfg_file = tmp_path / "greenhouses.json"
    manager = GreenhouseConfigManager(cfg_file)
    manager.create_greenhouse("GH-01")
    manager.configure_sensor("GH-01", "TEMP01", "temperature", "°C", min_threshold=10.0, max_threshold=30.0)

    updated = manager.update_sensor("TEMP01", min_threshold=12.0, enabled=False)
    assert updated.min_threshold == 12.0
    assert updated.max_threshold == 30.0
    assert updated.enabled is False

    reloaded = GreenhouseConfigManager(cfg_file)
    assert reloaded.get_sensor("TEMP01").enabled is False

    assert reloaded.remove_sensor("TEMP01") is True
    assert reloaded.remove_sensor("TEMP01") is False
    assert reloaded.get_sensor("TEMP01") is None


def test_failed_save_rolls_back_sensor_mutation(tmp_path, monkeypatch):
    cfg_file = tmp_path / "greenhouses.json"
    manager = GreenhouseConfigManager(cfg_file)
    manager.create_greenhouse("GH-01")

    def failing_replace(src, dst):
        raise OSError("Simulated disk failure")

    monkeypatch.setattr(os, "replace", failing_replace)

    with pytest.raises(OSError):
        manager.configure_sensor("GH-01", "TEMP01", "temperature", "°C")

    assert manager.get_sensor("TEMP01") is None
    assert manager.list_sensors("GH-01") == []
