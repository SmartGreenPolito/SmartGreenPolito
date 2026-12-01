"""Unit tests for greenhouse configuration models and persistence (US-01)."""

import json
import os
import pytest

from src.config.manager import GreenhouseConfigManager
from src.config.models import Greenhouse


def test_create_and_reload_multiple_greenhouses_with_hardware(tmp_path):
    cfg_file = tmp_path / "greenhouses.json"
    manager = GreenhouseConfigManager(cfg_file)

    gh1 = manager.create_greenhouse("GH-01", name="Main Unit")
    gh1.sensors.append({"sensor_id": "S-01", "type": "temperature"})
    gh1.actuators.append({"actuator_id": "A-01", "type": "water_pump"})

    gh2 = manager.create_greenhouse("GH-02", name="Propagation Unit")
    gh2.sensors.append({"sensor_id": "S-02", "type": "soil_moisture"})
    gh2.actuators.append({"actuator_id": "A-02", "type": "fan"})

    manager.save()

    reloaded = GreenhouseConfigManager(cfg_file)
    all_gh = reloaded.list_greenhouses()
    assert len(all_gh) == 2

    fetched_1 = reloaded.get_greenhouse("  GH-01 ")
    assert fetched_1 is not None
    assert fetched_1.name == "Main Unit"
    assert fetched_1.sensors == [{"sensor_id": "S-01", "type": "temperature"}]
    assert fetched_1.actuators == [{"actuator_id": "A-01", "type": "water_pump"}]

    fetched_2 = reloaded.get_greenhouse("GH-02")
    assert fetched_2 is not None
    assert fetched_2.name == "Propagation Unit"
    assert fetched_2.sensors == [{"sensor_id": "S-02", "type": "soil_moisture"}]
    assert fetched_2.actuators == [{"actuator_id": "A-02", "type": "fan"}]


def test_interrupted_save_preserves_existing_file(tmp_path, monkeypatch):
    cfg_file = tmp_path / "greenhouses.json"
    manager = GreenhouseConfigManager(cfg_file)
    manager.create_greenhouse("GH-01", name="Original")
    original_content = cfg_file.read_text(encoding="utf-8")

    def failing_replace(src, dst):
        raise OSError("Simulated power loss during replace")

    monkeypatch.setattr(os, "replace", failing_replace)

    with pytest.raises(OSError):
        manager.create_greenhouse("GH-02", name="Interrupted")

    assert cfg_file.read_text(encoding="utf-8") == original_content
    assert list(tmp_path.glob("*.tmp")) == []


def test_failed_save_rolls_back_memory_state(tmp_path, monkeypatch):
    cfg_file = tmp_path / "greenhouses.json"
    manager = GreenhouseConfigManager(cfg_file)

    def failing_save():
        raise OSError("Disk full")

    monkeypatch.setattr(manager, "save", failing_save)

    with pytest.raises(OSError):
        manager.create_greenhouse("GH-01", name="Transient")

    assert manager.get_greenhouse("GH-01") is None
    assert manager.list_greenhouses() == []


def test_reject_invalid_model_fields():
    with pytest.raises(ValueError):
        Greenhouse(greenhouse_id="   ")

    with pytest.raises(ValueError):
        Greenhouse(greenhouse_id="GH-01", name=5)  # type: ignore[arg-type]

    with pytest.raises(ValueError):
        Greenhouse(greenhouse_id="GH-01", sensors=["temp"])  # type: ignore[list-item]

    with pytest.raises(ValueError):
        Greenhouse(greenhouse_id="GH-01", actuators=["pump"])  # type: ignore[list-item]

    gh = Greenhouse(greenhouse_id="GH-01")
    with pytest.raises(AttributeError):
        gh.greenhouse_id = "GH-99"


def test_reject_duplicate_greenhouse_id(tmp_path):
    manager = GreenhouseConfigManager(tmp_path / "greenhouses.json")
    manager.create_greenhouse("GH-01")
    with pytest.raises(ValueError):
        manager.create_greenhouse(" GH-01 ")


@pytest.mark.parametrize(
    "raw_content",
    [
        "",
        "5",
        json.dumps({"not_greenhouses": []}),
        json.dumps({"greenhouses": [5]}),
        json.dumps({"greenhouses": [{"name": "No ID"}]}),
        json.dumps(
            {
                "greenhouses": [
                    {"greenhouse_id": "GH-01"},
                    {"greenhouse_id": "GH-01"},
                ]
            }
        ),
    ],
)
def test_reject_malformed_configuration_files(tmp_path, raw_content):
    cfg_file = tmp_path / "greenhouses.json"
    cfg_file.write_text(raw_content, encoding="utf-8")

    with pytest.raises(ValueError):
        GreenhouseConfigManager(cfg_file)