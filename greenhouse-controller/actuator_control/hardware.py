"""Hardware layer: turns generic commands into microcontroller port operations."""
from __future__ import annotations

from .interfaces import MicrocontrollerLink, PortMapping
from .models import ActuatorState


class PortBasedHardware:
    """ActuatorHardware built from the port mapping (US-14) and the microcontroller link (US-13).

    This is the only place that knows about ports: ON is port HIGH, OFF is port LOW
    (example: PUMP01 -> ON gives GPIO_17 -> HIGH).
    """

    def __init__(self, mapping: PortMapping, link: MicrocontrollerLink) -> None:
        self._mapping = mapping
        self._link = link

    def turn_on(self, actuator_id: str) -> None:
        self._link.write_port(self._mapping.get_port(actuator_id), True)

    def turn_off(self, actuator_id: str) -> None:
        self._link.write_port(self._mapping.get_port(actuator_id), False)

    def get_state(self, actuator_id: str) -> ActuatorState:
        high = self._link.read_port(self._mapping.get_port(actuator_id))
        return ActuatorState.ON if high else ActuatorState.OFF
