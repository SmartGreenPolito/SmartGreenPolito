"""Domain models for greenhouse and sensor configuration (US-01, US-02).

Defines the core data structures used across the controller to represent
a greenhouse unit and its associated sensors and actuators.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional


def _validate_non_empty_str(value: Any, field_name: str) -> str:
    """Ensure a field is a non-empty string and return its stripped value."""
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field_name} must be a non-empty string")
    return value.strip()


def _validate_optional_number(value: Any, field_name: str) -> Optional[float]:
    """Ensure an optional numeric threshold is a finite int/float (not bool)."""
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise ValueError(f"{field_name} must be a finite number")
    return float(value)


@dataclass(frozen=True)
class Sensor:
    """Represents a sensor configured inside a greenhouse unit (US-02).

    Note: Microcontroller port/pin mapping is intentionally excluded here and
    handled separately by US-14.
    """

    sensor_id: str
    greenhouse_id: str
    sensor_type: str
    unit: str
    min_threshold: Optional[float] = None
    max_threshold: Optional[float] = None
    enabled: bool = True

    def __post_init__(self) -> None:
        clean_id = _validate_non_empty_str(self.sensor_id, "sensor_id")
        clean_gh = _validate_non_empty_str(self.greenhouse_id, "greenhouse_id")
        clean_type = _validate_non_empty_str(self.sensor_type, "sensor_type")
        clean_unit = _validate_non_empty_str(self.unit, "unit")

        clean_min = _validate_optional_number(self.min_threshold, "min_threshold")
        clean_max = _validate_optional_number(self.max_threshold, "max_threshold")

        if clean_min is not None and clean_max is not None and clean_min >= clean_max:
            raise ValueError("min_threshold must be strictly less than max_threshold")

        if not isinstance(self.enabled, bool):
            raise ValueError("enabled must be a boolean")

        object.__setattr__(self, "sensor_id", clean_id)
        object.__setattr__(self, "greenhouse_id", clean_gh)
        object.__setattr__(self, "sensor_type", clean_type)
        object.__setattr__(self, "unit", clean_unit)
        object.__setattr__(self, "min_threshold", clean_min)
        object.__setattr__(self, "max_threshold", clean_max)

    @property
    def id(self) -> str:
        """Compatibility alias matching cross-team entity conventions."""
        return self.sensor_id

    @property
    def type(self) -> str:
        """Compatibility alias for sensor_type."""
        return self.sensor_type

    def to_dict(self) -> Dict[str, Any]:
        """Serializes the sensor configuration into a JSON-compatible dictionary."""
        return {
            "sensor_id": self.sensor_id,
            "greenhouse_id": self.greenhouse_id,
            "sensor_type": self.sensor_type,
            "unit": self.unit,
            "min_threshold": self.min_threshold,
            "max_threshold": self.max_threshold,
            "enabled": self.enabled,
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any], default_greenhouse_id: Optional[str] = None) -> "Sensor":
        """Reconstructs a Sensor instance from a parsed JSON dictionary."""
        if not isinstance(data, dict):
            raise ValueError("Sensor entry must be a JSON object")

        if "sensor_id" not in data:
            raise ValueError("Missing required field: sensor_id")

        gh_id = data.get("greenhouse_id", default_greenhouse_id)
        if gh_id is None:
            raise ValueError("Missing required field: greenhouse_id")

        raw_type = data.get("sensor_type") if "sensor_type" in data else data.get("type")
        if raw_type is None:
            raise ValueError("Missing required field: sensor_type")

        raw_unit = data.get("unit", "unknown")

        return cls(
            sensor_id=data["sensor_id"],
            greenhouse_id=gh_id,
            sensor_type=raw_type,
            unit=raw_unit,
            min_threshold=data.get("min_threshold"),
            max_threshold=data.get("max_threshold"),
            enabled=data.get("enabled", True),
        )


@dataclass
class Greenhouse:
    """Represents a configured greenhouse unit and its attached hardware (US-01)."""

    greenhouse_id: str
    name: str = ""
    sensors: List[Dict[str, Any]] = field(default_factory=list)
    actuators: List[Dict[str, Any]] = field(default_factory=list)

    def __post_init__(self) -> None:
        clean_id = _validate_non_empty_str(self.greenhouse_id, "greenhouse_id")
        object.__setattr__(self, "_greenhouse_id", clean_id)

        if not isinstance(self.name, str):
            raise ValueError("name must be a string")

        if not isinstance(self.sensors, list) or not all(isinstance(s, dict) for s in self.sensors):
            raise ValueError("sensors must be a list of dictionaries")

        if not isinstance(self.actuators, list) or not all(isinstance(a, dict) for a in self.actuators):
            raise ValueError("actuators must be a list of dictionaries")

    @property
    def greenhouse_id(self) -> str:
        """Read-only unique identifier for the greenhouse."""
        return self._greenhouse_id

    @greenhouse_id.setter
    def greenhouse_id(self, value: str) -> None:
        if hasattr(self, "_greenhouse_id"):
            raise AttributeError("greenhouse_id is immutable once created")
        object.__setattr__(self, "_greenhouse_id", value)

    def to_dict(self) -> Dict[str, Any]:
        """Serializes the greenhouse configuration into a JSON-compatible dictionary."""
        return {
            "greenhouse_id": self.greenhouse_id,
            "name": self.name,
            "sensors": list(self.sensors),
            "actuators": list(self.actuators),
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "Greenhouse":
        """Reconstructs a Greenhouse instance from a parsed JSON dictionary."""
        if not isinstance(data, dict):
            raise ValueError("Greenhouse entry must be a JSON object")

        if "greenhouse_id" not in data:
            raise ValueError("Missing required field: greenhouse_id")

        name = data.get("name", "")
        sensors = data.get("sensors", [])
        actuators = data.get("actuators", [])

        return cls(
            greenhouse_id=data["greenhouse_id"],
            name=name,
            sensors=list(sensors) if isinstance(sensors, list) else sensors,
            actuators=list(actuators) if isinstance(actuators, list) else actuators,
        )
