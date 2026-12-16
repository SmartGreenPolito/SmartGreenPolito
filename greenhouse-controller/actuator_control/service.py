"""Actuator Control Service: US-10 (turn on/off) and US-11 (read state)."""
from __future__ import annotations

from .errors import ActuatorNotFoundError, HardwareError
from .interfaces import ActuatorHardware, ActuatorRegistry
from .models import ActuatorState, CommandResult
from .recorder import ActuatorEventRecorder


class ActuatorControlService:
    """Application logic. It only knows generic commands, never ports or protocols."""

    def __init__(
        self,
        registry: ActuatorRegistry,
        hardware: ActuatorHardware,
        recorder: ActuatorEventRecorder | None = None,
    ) -> None:
        self._registry = registry
        self._hardware = hardware
        self._recorder = recorder

    # --- US-10 -----------------------------------------------------------
    def turn_on(self, actuator_id: str) -> CommandResult:
        return self._command(actuator_id, ActuatorState.ON)

    def turn_off(self, actuator_id: str) -> CommandResult:
        return self._command(actuator_id, ActuatorState.OFF)

    def _command(self, actuator_id: str, state: ActuatorState) -> CommandResult:
        """Identify the actuator, send the command, report the result.

        Failures (unknown actuator, hardware error) are reported in the result, and nothing is recorded because no state change happened.
        """
        try:
            actuator = self._registry.get_actuator(actuator_id)
            if state is ActuatorState.ON:
                self._hardware.turn_on(actuator_id)
            else:
                self._hardware.turn_off(actuator_id)
        except ActuatorNotFoundError as exc:
            return CommandResult(actuator_id, state, False, str(exc) or "actuator not found")
        except HardwareError as exc:
            return CommandResult(actuator_id, state, False, f"command failed: {exc}")

        if self._recorder is not None:
            self._recorder.record(actuator, state)

        return CommandResult(actuator_id, state, True)

    # --- US-11 -----------------------------------------------------------
    def get_state(self, actuator_id: str) -> ActuatorState:
        """Return ON, OFF, or ERROR (the hardware could not be read).

        The value is what the hardware reports, not the last command sent. An unknown
        actuator raises ActuatorNotFoundError: that is a caller mistake, not a hardware error.
        """
        try:
            return self._hardware.get_state(actuator_id)
        except HardwareError:
            return ActuatorState.ERROR
