"""Errors raised or reported by the actuator control layers."""
from __future__ import annotations


class ActuatorControlError(Exception):
    """Base class for actuator control errors."""


class ActuatorNotFoundError(ActuatorControlError):
    """The actuator is not registered, or has no port mapping (US-03, US-14)."""


class HardwareError(ActuatorControlError):
    """The hardware layer could not execute a command or answer a query (US-13)."""
