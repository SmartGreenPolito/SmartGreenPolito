"""Domain models for greenhouse configuration (US-01).

Defines the core data structures used across the controller to represent a
greenhouse unit and its associated sensors and actuators.
"""

from dataclasses import dataclass, field
from typing import Any, Dict, List


@dataclass
class Greenhouse:
    """Represents a configured greenhouse unit and its attached hardware.

    Sensors and actuators are stored directly inside each greenhouse instance
    so ownership is unambiguous and cross-team consumers (e.g., hardware
    communication in US-13) can resolve components from a single lookup.

    Attributes:
        greenhouse_id: Unique non-empty immutable identifier for the greenhouse.
        name: Optional human-readable label for the unit.
        sensors: List of sensor configuration dictionaries belonging to this unit.
        actuators: List of actuator configuration dictionaries belonging to this unit.
    """

    greenhouse_id: str
    name: str = ""
    sensors: List[Dict[str, Any]] = field(default_factory=list)
    actuators: List[Dict[str, Any]] = field(default_factory=list)

    def __post_init__(self) -> None:
        if not isinstance(self.greenhouse_id, str) or not self.greenhouse_id.strip():
            raise ValueError("greenhouse_id must be a non-empty string")
        object.__setattr__(self, "_greenhouse_id", self.greenhouse_id.strip())

        if not isinstance(self.name, str):
            raise ValueError("name must be a string")

        if not isinstance(self.sensors, list) or not all(
            isinstance(sensor, dict) for sensor in self.sensors
        ):
            raise ValueError("sensors must be a list of dictionaries")

        if not isinstance(self.actuators, list) or not all(
            isinstance(actuator, dict) for actuator in self.actuators
        ):
            raise ValueError("actuators must be a list of dictionaries")

    @property
    def greenhouse_id(self) -> str:
        """Read-only unique identifier for the greenhouse."""
        return self._greenhouse_id

    @greenhouse_id.setter
    def greenhouse_id(self, value: str) -> None:
        if hasattr(self, "_greenhouse_id"):
            raise AttributeError("greenhouse_id is immutable once created")
        self._greenhouse_id = value

    def to_dict(self) -> Dict[str, Any]:
        """Serializes the greenhouse configuration into a JSON-compatible dictionary."""
        return {
            "greenhouse_id": self.greenhouse_id,
            "name": self.name,
            "sensors": [dict(sensor) for sensor in self.sensors],
            "actuators": [dict(actuator) for actuator in self.actuators],
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "Greenhouse":
        """Reconstructs a Greenhouse instance from a parsed JSON dictionary.

        Raises:
            ValueError: If data is not a dictionary or required fields are invalid.
        """
        if not isinstance(data, dict):
            raise ValueError("Greenhouse entry must be a JSON object")
        if "greenhouse_id" not in data:
            raise ValueError("Missing required field: greenhouse_id")
        return cls(
            greenhouse_id=data["greenhouse_id"],
            name=data.get("name", ""),
            sensors=data.get("sensors", []),
            actuators=data.get("actuators", []),
        )