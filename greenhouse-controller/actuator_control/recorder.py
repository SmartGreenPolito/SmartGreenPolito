"""US-12: record every actuator state change."""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

from .interfaces import EventStore
from .models import Actuator, ActuatorEvent, ActuatorState


class InMemoryEventStore:
    """Append-only store used until Team 3's dataset storage (US-06) is available.

    It exposes no update or delete method, so historical events cannot be overwritten.
    """

    def __init__(self) -> None:
        self._records: list[dict] = []

    def append(self, record: dict) -> None:
        self._records.append(dict(record))

    def all(self) -> list[dict]:
        return [dict(r) for r in self._records]


class JsonLinesEventStore:
    """Append-only store that writes one JSON record per line to a file.

    Same on-disk style as Team 3's sensor measurement storage (SG2-5), so both
    datasets can be read the same way. Used until the final storage API (US-06)
    is agreed. Existing lines are never rewritten.
    """

    def __init__(self, file_path: str) -> None:
        self._path = Path(file_path)

    def append(self, record: dict) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        with self._path.open("a", encoding="utf-8") as file:
            file.write(json.dumps(record, ensure_ascii=False) + "\n")

    def all(self) -> list[dict]:
        if not self._path.exists():
            return []
        with self._path.open(encoding="utf-8") as file:
            return [json.loads(line) for line in file if line.strip()]


class ActuatorEventRecorder:
    """Writes one record per state change; repeating the current state is not a change."""

    def __init__(
        self,
        store: EventStore,
        clock: Callable[[], datetime] = lambda: datetime.now(timezone.utc),
    ) -> None:
        self._store = store
        self._clock = clock
        self._last_state: dict[tuple[str, str], ActuatorState] = {}

    def record(self, actuator: Actuator, state: ActuatorState) -> ActuatorEvent | None:
        """Record the new state. Return the event, or None if the state did not change."""
        key = (actuator.greenhouse_id, actuator.id)
        if self._last_state.get(key) == state:
            return None
        event = ActuatorEvent(
            greenhouse_id=actuator.greenhouse_id,
            actuator_id=actuator.id,
            actuator_type=actuator.type,
            timestamp=self._clock(),
            state=state,
        )
        self._store.append(event.to_record())
        self._last_state[key] = state
        return event
