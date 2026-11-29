from dataclasses import dataclass, field
from typing import Any, Dict, List


@dataclass
class Greenhouse:
    greenhouse_id: str
    name: str = ""
    sensors: List[Dict[str, Any]] = field(default_factory=list)
    actuators: List[Dict[str, Any]] = field(default_factory=list)

    def __post_init__(self) -> None:
        if not isinstance(self.greenhouse_id, str) or not self.greenhouse_id.strip():
            raise ValueError("greenhouse_id must be a non-empty string")
        self.greenhouse_id = self.greenhouse_id.strip()

        if not isinstance(self.sensors, list):
            raise ValueError("sensors must be a list")
        if not isinstance(self.actuators, list):
            raise ValueError("actuators must be a list")

    def to_dict(self) -> Dict[str, Any]:
        return {
            "greenhouse_id": self.greenhouse_id,
            "name": self.name,
            "sensors": self.sensors,
            "actuators": self.actuators,
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "Greenhouse":
        if "greenhouse_id" not in data:
            raise ValueError("Missing required field: greenhouse_id")
        return cls(
            greenhouse_id=data["greenhouse_id"],
            name=data.get("name", ""),
            sensors=data.get("sensors", []),
            actuators=data.get("actuators", []),
        )