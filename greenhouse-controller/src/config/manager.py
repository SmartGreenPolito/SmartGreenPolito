"""Persistence and lifecycle management for greenhouse configurations (US-01).

Provides atomic JSON-backed storage and validation guarantees (such as unique
greenhouse identifiers) for the configuration subsystem.
"""

import json
import os
import tempfile
from pathlib import Path
from typing import Dict, List, Optional

from .models import Greenhouse


class GreenhouseConfigManager:
    """Manages loading, validating, and persisting greenhouse configurations.

    Keeps an in-memory index keyed by `greenhouse_id` for fast lookup.
    `create_greenhouse()` flushes changes immediately to disk; any direct
    mutations to existing `Greenhouse` instances require an explicit `save()`.
    Designed for single-process ownership (one manager instance per file).
    """

    def __init__(self, config_path: Path) -> None:
        """Initializes the manager and loads existing records if the file exists.

        Args:
            config_path: Filesystem path to the JSON configuration file.
        """
        self.config_path = Path(config_path)
        self._greenhouses: Dict[str, Greenhouse] = {}
        if self.config_path.exists():
            self.load()

    def load(self) -> None:
        """Reads and validates all greenhouses from the JSON configuration file.

        Raises:
            ValueError: If the JSON root or entries are malformed, or duplicate IDs exist.
        """
        try:
            raw = json.loads(self.config_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            raise ValueError(f"Malformed JSON configuration file: {exc}") from exc

        if not isinstance(raw, dict):
            raise ValueError("Invalid configuration format: root must be a JSON object")
        if "greenhouses" not in raw or not isinstance(raw["greenhouses"], list):
            raise ValueError("Invalid configuration format: missing 'greenhouses' list")

        # Stage loaded entries in a temporary map so partial/corrupt files do
        # not overwrite a valid in-memory state.
        loaded: Dict[str, Greenhouse] = {}
        for item in raw["greenhouses"]:
            gh = Greenhouse.from_dict(item)
            if gh.greenhouse_id in loaded:
                raise ValueError(f"Duplicate greenhouse_id found: '{gh.greenhouse_id}'")
            loaded[gh.greenhouse_id] = gh

        self._greenhouses = loaded

    def save(self) -> None:
        """Atomically writes the current in-memory registry to the JSON file."""
        self.config_path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "greenhouses": [gh.to_dict() for gh in self._greenhouses.values()]
        }
        serialized = json.dumps(payload, indent=2, ensure_ascii=False) + "\n"

        tmp_path: Optional[Path] = None
        try:
            with tempfile.NamedTemporaryFile(
                mode="w",
                encoding="utf-8",
                dir=self.config_path.parent,
                prefix=f".{self.config_path.name}.",
                suffix=".tmp",
                delete=False,
            ) as tmp_file:
                tmp_path = Path(tmp_file.name)
                tmp_file.write(serialized)
                tmp_file.flush()
                os.fsync(tmp_file.fileno())

            os.replace(tmp_path, self.config_path)
        except Exception:
            if tmp_path is not None and tmp_path.exists():
                tmp_path.unlink(missing_ok=True)
            raise

    def create_greenhouse(self, greenhouse_id: str, name: str = "") -> Greenhouse:
        """Creates, registers, and persists a new greenhouse with a unique ID.

        Rolls back the in-memory registration if persisting to disk fails.

        Args:
            greenhouse_id: Unique identifier for the new greenhouse.
            name: Optional descriptive name for the unit.

        Returns:
            The newly created Greenhouse instance.

        Raises:
            ValueError: If the ID is empty or already registered.
        """
        gh = Greenhouse(greenhouse_id=greenhouse_id, name=name)
        if gh.greenhouse_id in self._greenhouses:
            raise ValueError(f"Greenhouse '{gh.greenhouse_id}' already exists")

        self._greenhouses[gh.greenhouse_id] = gh
        try:
            self.save()
        except Exception:
            del self._greenhouses[gh.greenhouse_id]
            raise
        return gh

    def get_greenhouse(self, greenhouse_id: str) -> Optional[Greenhouse]:
        """Retrieves a registered greenhouse by ID, or None if not found."""
        if not isinstance(greenhouse_id, str):
            return None
        return self._greenhouses.get(greenhouse_id.strip())

    def list_greenhouses(self) -> List[Greenhouse]:
        """Returns all registered greenhouses in insertion order."""
        return list(self._greenhouses.values())