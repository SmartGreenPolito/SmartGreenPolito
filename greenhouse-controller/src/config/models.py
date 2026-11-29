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
        greenhouse_id: Unique non-empty identifier for the greenhouse.
        name: Optional human-readable label for the unit.
        sensors: List of sensor configuration dictionaries belonging to this unit.
        actuators: List of actuator configuration dictionaries belonging to this unit.
    """

    greenhouse_id: str
    name: str = ""
    sensors: List[Dict[str, Any]] = field(default_factory=list)
    actuators: List[Dict[str, Any]] = field(default_factory=list)

    def __post_init__(self) -> None:
        # Enforce a clean, non-empty identifier before the instance is registered.
        if not isinstance(self.greenhouse_id, str) or not self.greenhouse_id.strip():
            raise ValueError("greenhouse_id must be a non-empty string")
        self.greenhouse_id = self.greenhouse_id.strip()

        if not isinstance(self.sensors, list):
            raise ValueError("sensors must be a list")
        if not isinstance(self.actuators, list):
            raise ValueError("actuators must be a list")

    def to_dict(self) -> Dict[str, Any]:
        """Serializes the greenhouse configuration into a JSON-compatible dictionary."""
        return {
            "greenhouse_id": self.greenhouse_id,
            "name": self.name,
            "sensors": self.sensors,
            "actuators": self.actuators,
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "Greenhouse":
        """Reconstructs a Greenhouse instance from a parsed JSON dictionary.

        Raises:
            ValueError: If the required 'greenhouse_id' key is missing or invalid.
        """
        if "greenhouse_id" not in data:
            raise ValueError("Missing required field: greenhouse_id")
        return cls(
            greenhouse_id=data["greenhouse_id"],
            name=data.get("name", ""),
            sensors=data.get("sensors", []),
            actuators=data.get("actuators", []),
        )