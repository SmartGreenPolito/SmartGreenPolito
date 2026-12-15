"""Persistence and lifecycle management for greenhouse & sensor configurations (US-01, US-02).

Provides atomic JSON-backed storage and validation guarantees (such as unique
greenhouse and sensor identifiers) for the configuration subsystem.
"""
from __future__ import annotations

import copy
import json
import os
import tempfile
from pathlib import Path
from typing import Any, Dict, List, Optional

from .models import Greenhouse, Sensor


class GreenhouseConfigManager:
    """Manages loading, validating, and persisting greenhouse configurations.

    Keeps an in-memory index keyed by `greenhouse_id` for fast lookup.
    Mutation methods (`create_greenhouse`, `configure_sensor`, `update_sensor`,
    `remove_sensor`) flush changes immediately to disk and roll back in-memory
    state if persistence fails.
    """

    def __init__(self, config_path: str | Path) -> None:
        self.config_path = Path(config_path)
        self._greenhouses: Dict[str, Greenhouse] = {}
        if self.config_path.exists():
            self.load()

    def load(self) -> None:
        """Reads and validates all greenhouses and sensors from the JSON configuration file."""
        try:
            raw_text = self.config_path.read_text(encoding="utf-8")
            raw = json.loads(raw_text)
        except json.JSONDecodeError as exc:
            raise ValueError(f"Malformed JSON configuration file: {exc}") from exc

        if not isinstance(raw, dict):
            raise ValueError("Invalid configuration format: root must be a JSON object")

        items = raw.get("greenhouses")
        if not isinstance(items, list):
            raise ValueError("Invalid configuration format: missing 'greenhouses' list")

        loaded: Dict[str, Greenhouse] = {}
        seen_sensor_ids: set[str] = set()

        for item in items:
            gh = Greenhouse.from_dict(item)
            if gh.greenhouse_id in loaded:
                raise ValueError(f"Duplicate greenhouse_id found: {gh.greenhouse_id}")

            for raw_sensor in gh.sensors:
                sensor = Sensor.from_dict(raw_sensor, default_greenhouse_id=gh.greenhouse_id)
                if sensor.greenhouse_id != gh.greenhouse_id:
                    raise ValueError(
                        f"Sensor {sensor.sensor_id} greenhouse_id ({sensor.greenhouse_id}) "
                        f"does not match parent greenhouse ({gh.greenhouse_id})"
                    )
                if sensor.sensor_id in seen_sensor_ids:
                    raise ValueError(f"Duplicate sensor_id found: {sensor.sensor_id}")
                seen_sensor_ids.add(sensor.sensor_id)

            loaded[gh.greenhouse_id] = gh

        self._greenhouses = loaded

    def save(self) -> None:
        """Atomically writes the current in-memory registry to the JSON file."""
        self.config_path.parent.mkdir(parents=True, exist_ok=True)
        payload = {"greenhouses": [gh.to_dict() for gh in self._greenhouses.values()]}
        serialized = json.dumps(payload, indent=2, ensure_ascii=False)

        tmp_path: Optional[Path] = None
        try:
            with tempfile.NamedTemporaryFile(
                mode="w",
                encoding="utf-8",
                dir=self.config_path.parent,
                prefix=f".{self.config_path.name}.",
                suffix=".tmp",
                delete=False,
            ) as tmp_file:
                tmp_path = Path(tmp_file.name)
                tmp_file.write(serialized)
                tmp_file.flush()
                os.fsync(tmp_file.fileno())

            os.replace(tmp_path, self.config_path)
        except Exception:
            if tmp_path is not None and tmp_path.exists():
                tmp_path.unlink(missing_ok=True)
            raise

    def _snapshot_state(self) -> Dict[str, Greenhouse]:
        """Creates a deep copy of the in-memory registry for rollback on save failure."""
        return {
            gh_id: Greenhouse.from_dict(copy.deepcopy(gh.to_dict()))
            for gh_id, gh in self._greenhouses.items()
        }

    # ------------------------------------------------------------------
    # US-01: Greenhouse management
    # ------------------------------------------------------------------
    def create_greenhouse(self, greenhouse_id: str, name: str = "") -> Greenhouse:
        """Creates, registers, and persists a new greenhouse with a unique ID."""
        gh = Greenhouse(greenhouse_id=greenhouse_id, name=name)
        if gh.greenhouse_id in self._greenhouses:
            raise ValueError(f"Greenhouse already exists: {gh.greenhouse_id}")

        self._greenhouses[gh.greenhouse_id] = gh
        try:
            self.save()
        except Exception:
            del self._greenhouses[gh.greenhouse_id]
            raise

        return gh

    def get_greenhouse(self, greenhouse_id: str) -> Optional[Greenhouse]:
        """Retrieves a registered greenhouse by ID, or None if not found."""
        if not isinstance(greenhouse_id, str):
            return None
        return self._greenhouses.get(greenhouse_id.strip())

    def list_greenhouses(self) -> List[Greenhouse]:
        """Returns all registered greenhouses in insertion order."""
        return list(self._greenhouses.values())

    # ------------------------------------------------------------------
    # US-02: Sensor configuration & lookup
    # ------------------------------------------------------------------
    def configure_sensor(
        self,
        greenhouse_id: str,
        sensor_id: str,
        sensor_type: str,
        unit: str,
        min_threshold: Optional[float] = None,
        max_threshold: Optional[float] = None,
        enabled: bool = True,
    ) -> Sensor:
        """Creates, attaches, and persists a new sensor on an existing greenhouse.

        Rolls back the in-memory state if persisting to disk fails.
        """
        sensor = Sensor(
            sensor_id=sensor_id,
            greenhouse_id=greenhouse_id,
            sensor_type=sensor_type,
            unit=unit,
            min_threshold=min_threshold,
            max_threshold=max_threshold,
            enabled=enabled,
        )

        gh = self.get_greenhouse(sensor.greenhouse_id)
        if gh is None:
            raise ValueError(f"Greenhouse not found: {sensor.greenhouse_id}")

        if self._find_sensor_location(sensor.sensor_id) is not None:
            raise ValueError(f"Sensor already exists: {sensor.sensor_id}")

        previous_state = self._snapshot_state()
        gh.sensors.append(sensor.to_dict())
        try:
            self.save()
        except Exception:
            self._greenhouses = previous_state
            raise

        return sensor

    def add_sensor(self, sensor: Sensor) -> Sensor:
        """Registers an already-constructed Sensor instance on its target greenhouse."""
        if not isinstance(sensor, Sensor):
            raise ValueError("sensor must be a Sensor instance")
        return self.configure_sensor(
            greenhouse_id=sensor.greenhouse_id,
            sensor_id=sensor.sensor_id,
            sensor_type=sensor.sensor_type,
            unit=sensor.unit,
            min_threshold=sensor.min_threshold,
            max_threshold=sensor.max_threshold,
            enabled=sensor.enabled,
        )

    def get_sensor(self, sensor_id: str) -> Optional[Sensor]:
        """Retrieves a registered Sensor by ID across all greenhouses, or None if not found."""
        location = self._find_sensor_location(sensor_id)
        if location is None:
            return None
        gh, idx = location
        return Sensor.from_dict(gh.sensors[idx], default_greenhouse_id=gh.greenhouse_id)

    def list_sensors(self, greenhouse_id: Optional[str] = None) -> List[Sensor]:
        """Returns all configured sensors, optionally filtered by greenhouse_id."""
        if greenhouse_id is not None:
            gh = self.get_greenhouse(greenhouse_id)
            if gh is None:
                raise ValueError(f"Greenhouse not found: {greenhouse_id}")
            return [
                Sensor.from_dict(s, default_greenhouse_id=gh.greenhouse_id)
                for s in gh.sensors
            ]

        result: List[Sensor] = []
        for gh in self._greenhouses.values():
            for s in gh.sensors:
                result.append(Sensor.from_dict(s, default_greenhouse_id=gh.greenhouse_id))
        return result

    def update_sensor(
        self,
        sensor_id: str,
        *,
        sensor_type: Optional[str] = None,
        unit: Optional[str] = None,
        min_threshold: Any = ...,
        max_threshold: Any = ...,
        enabled: Optional[bool] = None,
    ) -> Sensor:
        """Updates mutable attributes of an existing sensor and persists atomically."""
        location = self._find_sensor_location(sensor_id)
        if location is None:
            raise ValueError(f"Sensor not found: {sensor_id}")

        gh, idx = location
        current = Sensor.from_dict(gh.sensors[idx], default_greenhouse_id=gh.greenhouse_id)

        updated = Sensor(
            sensor_id=current.sensor_id,
            greenhouse_id=current.greenhouse_id,
            sensor_type=current.sensor_type if sensor_type is None else sensor_type,
            unit=current.unit if unit is None else unit,
            min_threshold=current.min_threshold if min_threshold is ... else min_threshold,
            max_threshold=current.max_threshold if max_threshold is ... else max_threshold,
            enabled=current.enabled if enabled is None else enabled,
        )

        previous_state = self._snapshot_state()
        gh.sensors[idx] = updated.to_dict()
        try:
            self.save()
        except Exception:
            self._greenhouses = previous_state
            raise

        return updated

    def remove_sensor(self, sensor_id: str) -> bool:
        """Removes a sensor by ID and persists atomically. Returns True if removed, False if absent."""
        location = self._find_sensor_location(sensor_id)
        if location is None:
            return False

        gh, idx = location
        previous_state = self._snapshot_state()
        del gh.sensors[idx]
        try:
            self.save()
        except Exception:
            self._greenhouses = previous_state
            raise

        return True

    def _find_sensor_location(self, sensor_id: str) -> Optional[tuple[Greenhouse, int]]:
        """Finds the (Greenhouse, index) pair for a given sensor_id, or None."""
        if not isinstance(sensor_id, str) or not sensor_id.strip():
            return None
        target = sensor_id.strip()
        for gh in self._greenhouses.values():
            for idx, entry in enumerate(gh.sensors):
                if entry.get("sensor_id") == target:
                    return gh, idx
        return None
