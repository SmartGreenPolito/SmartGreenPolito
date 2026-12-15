"""Test doubles for the other teams' modules (US-03, US-13, US-14) and for a hardware layer."""
from __future__ import annotations

from actuator_control import Actuator, ActuatorNotFoundError, ActuatorState, HardwareError


class FakeRegistry:
    def __init__(self, *actuators: Actuator) -> None:
        self._by_id = {a.id: a for a in actuators}

    def get_actuator(self, actuator_id: str) -> Actuator:
        try:
            return self._by_id[actuator_id]
        except KeyError:
            raise ActuatorNotFoundError(f"unknown actuator {actuator_id}") from None


class FakePortMapping:
    def __init__(self, ports: dict[str, str]) -> None:
        self._ports = ports

    def get_port(self, actuator_id: str) -> str:
        try:
            return self._ports[actuator_id]
        except KeyError:
            raise ActuatorNotFoundError(f"no port mapped for {actuator_id}") from None


class FakeLink:
    """Simulated microcontroller: remembers the level of each port."""

    def __init__(self) -> None:
        self.levels: dict[str, bool] = {}
        self.writes: list[tuple[str, bool]] = []
        self.fail = False

    def write_port(self, port: str, high: bool) -> None:
        if self.fail:
            raise HardwareError("link down")
        self.writes.append((port, high))
        self.levels[port] = high

    def read_port(self, port: str) -> bool:
        if self.fail:
            raise HardwareError("link down")
        return self.levels.get(port, False)


class FakeHardware:
    """A completely different hardware layer: proves the service does not depend on ports."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, str]] = []
        self.states: dict[str, ActuatorState] = {}

    def turn_on(self, actuator_id: str) -> None:
        self.calls.append(("on", actuator_id))
        self.states[actuator_id] = ActuatorState.ON

    def turn_off(self, actuator_id: str) -> None:
        self.calls.append(("off", actuator_id))
        self.states[actuator_id] = ActuatorState.OFF

    def get_state(self, actuator_id: str) -> ActuatorState:
        return self.states.get(actuator_id, ActuatorState.OFF)
