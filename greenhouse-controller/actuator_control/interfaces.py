"""Interfaces between the application logic and the other layers.

    application logic  ->  ActuatorControlService  (turn_on / turn_off / get_state)
                           ->  ActuatorHardware     <- agreed with the electronics team
                               ->  PortBasedHardware (hardware.py): PortMapping + MicrocontrollerLink

The application never sees ports, pins or protocols. Changing the electronics only
means providing another ActuatorHardware.

Who provides what (not all ready yet, so tests use fakes, see tests/fakes.py):
  - ActuatorRegistry    -> Team 1, US-03 (registered actuators)
  - PortMapping         -> Team 1, US-14 (actuator -> port)
  - MicrocontrollerLink -> Team 2, US-13 (communication with the microcontroller)
  - EventStore          -> Team 3, US-06 (dataset storage)
TODO: align method names with the real APIs once the teams publish them.
"""
from __future__ import annotations

from typing import Protocol

from .models import Actuator, ActuatorState


class ActuatorRegistry(Protocol):
    def get_actuator(self, actuator_id: str) -> Actuator:
        """Return the registered actuator. Raise ActuatorNotFoundError if unknown."""


class ActuatorHardware(Protocol):
    """Generic hardware layer: knows how to talk to the electronics, nothing else."""

    def turn_on(self, actuator_id: str) -> None:
        """Switch the actuator on. Raise HardwareError on failure."""

    def turn_off(self, actuator_id: str) -> None:
        """Switch the actuator off. Raise HardwareError on failure."""

    def get_state(self, actuator_id: str) -> ActuatorState:
        """Return ON or OFF as detected by the hardware. Raise HardwareError on failure."""


class PortMapping(Protocol):
    def get_port(self, actuator_id: str) -> str:
        """Return the microcontroller port of the actuator. Raise ActuatorNotFoundError if unmapped."""


class MicrocontrollerLink(Protocol):
    def write_port(self, port: str, high: bool) -> None:
        """Drive the port HIGH (True) or LOW (False). Raise HardwareError on failure."""

    def read_port(self, port: str) -> bool:
        """Return the level detected on the port. Raise HardwareError on failure."""


class EventStore(Protocol):
    def append(self, record: dict) -> None:
        """Store one actuator event record. Existing records are never modified."""
