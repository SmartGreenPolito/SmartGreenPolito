import pytest
from src.config.manager import GreenhouseConfigManager


def test_create_and_retrieve_greenhouse(tmp_path):
    cfg_file = tmp_path / "greenhouses.json"
    manager = GreenhouseConfigManager(cfg_file)

    gh = manager.create_greenhouse("GH-01", name="Test Greenhouse")
    assert gh.greenhouse_id == "GH-01"
    assert gh.sensors == []
    assert gh.actuators == []

    # Ricarica da disco per verificare la persistenza
    reloaded = GreenhouseConfigManager(cfg_file)
    fetched = reloaded.get_greenhouse("GH-01")
    assert fetched is not None
    assert fetched.name == "Test Greenhouse"


def test_reject_empty_greenhouse_id(tmp_path):
    manager = GreenhouseConfigManager(tmp_path / "greenhouses.json")
    with pytest.raises(ValueError):
        manager.create_greenhouse("   ")


def test_reject_duplicate_greenhouse_id(tmp_path):
    manager = GreenhouseConfigManager(tmp_path / "greenhouses.json")
    manager.create_greenhouse("GH-01")
    with pytest.raises(ValueError):
        manager.create_greenhouse("GH-01")