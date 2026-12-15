"""Data models for actuator control (Epic 5)."""
from __future__ import annotations

from dataclasses import dataclass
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
