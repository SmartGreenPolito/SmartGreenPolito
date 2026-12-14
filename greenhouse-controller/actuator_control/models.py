"""Data models for actuator control (Epic 5)."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from enum import Enum


class ActuatorState(str, Enum):
    """State of an actuator. ERROR means the state could not be determined."""

    ON = "ON"
    OFF = "OFF"
    ERROR = "ERROR"


@dataclass(frozen=True)
class Actuator:
    """An actuator registered in a greenhouse (US-03).

    It has no port on purpose: ports belong to the hardware layer, not to the application.
    """

    id: str  # e.g. "PUMP01"
    type: str  # e.g. "water_pump"
    greenhouse_id: str  # e.g. "GH001"


@dataclass(frozen=True)
class CommandResult:
    """Outcome of a turn_on / turn_off command (US-10)."""

    actuator_id: str
    requested_state: ActuatorState
    success: bool
    error: str | None = None


@dataclass(frozen=True)
class ActuatorEvent:
    """One actuator state change, as stored in the dataset (US-12)."""

    greenhouse_id: str
    actuator_id: str
    actuator_type: str
    timestamp: datetime  # timezone-aware, stored as UTC
    state: ActuatorState

    def to_record(self) -> dict:
        """Record format agreed with Team 3 (storage) and Team 5 (ML pipeline)."""
        ts = self.timestamp.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        return {
            "greenhouse_id": self.greenhouse_id,
            "actuator_id": self.actuator_id,
            "actuator_type": self.actuator_type,
            "timestamp": ts,
            "state": self.state.value,
        }
