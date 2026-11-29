"""Persistence and lifecycle management for greenhouse configurations (US-01).

Provides JSON-backed storage and validation guarantees (such as unique
greenhouse identifiers) for the configuration subsystem.
"""

import json
from pathlib import Path
from typing import Dict, List, Optional

from .models import Greenhouse


class GreenhouseConfigManager:
    """Manages loading, validating, and persisting greenhouse configurations.

    Keeps an in-memory index keyed by `greenhouse_id` for fast lookup and
    flushes changes immediately to disk so the JSON file stays consistent
    across restarts.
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
            ValueError: If the top-level schema is malformed or duplicate IDs exist.
        """
        raw = json.loads(self.config_path.read_text(encoding="utf-8"))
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
        """Writes the current in-memory greenhouse registry to the JSON file."""
        self.config_path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "greenhouses": [gh.to_dict() for gh in self._greenhouses.values()]
        }
        self.config_path.write_text(
            json.dumps(payload, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )

    def create_greenhouse(self, greenhouse_id: str, name: str = "") -> Greenhouse:
        """Creates, registers, and persists a new greenhouse with a unique ID.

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
        self.save()
        return gh

    def get_greenhouse(self, greenhouse_id: str) -> Optional[Greenhouse]:
        """Retrieves a registered greenhouse by ID, or None if not found."""
        return self._greenhouses.get(greenhouse_id)

    def list_greenhouses(self) -> List[Greenhouse]:
        """Returns all registered greenhouses in insertion order."""
        return list(self._greenhouses.values())