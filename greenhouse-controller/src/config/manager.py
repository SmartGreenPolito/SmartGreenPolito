import json
from pathlib import Path
from typing import Dict, List, Optional

from .models import Greenhouse


class GreenhouseConfigManager:
    def __init__(self, config_path: Path) -> None:
        self.config_path = Path(config_path)
        self._greenhouses: Dict[str, Greenhouse] = {}
        if self.config_path.exists():
            self.load()

    def load(self) -> None:
        raw = json.loads(self.config_path.read_text(encoding="utf-8"))
        if "greenhouses" not in raw or not isinstance(raw["greenhouses"], list):
            raise ValueError("Invalid configuration format: missing 'greenhouses' list")

        loaded: Dict[str, Greenhouse] = {}
        for item in raw["greenhouses"]:
            gh = Greenhouse.from_dict(item)
            if gh.greenhouse_id in loaded:
                raise ValueError(f"Duplicate greenhouse_id found: '{gh.greenhouse_id}'")
            loaded[gh.greenhouse_id] = gh

        self._greenhouses = loaded

    def save(self) -> None:
        self.config_path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "greenhouses": [gh.to_dict() for gh in self._greenhouses.values()]
        }
        self.config_path.write_text(
            json.dumps(payload, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )

    def create_greenhouse(self, greenhouse_id: str, name: str = "") -> Greenhouse:
        gh = Greenhouse(greenhouse_id=greenhouse_id, name=name)
        if gh.greenhouse_id in self._greenhouses:
            raise ValueError(f"Greenhouse '{gh.greenhouse_id}' already exists")
        self._greenhouses[gh.greenhouse_id] = gh
        self.save()
        return gh

    def get_greenhouse(self, greenhouse_id: str) -> Optional[Greenhouse]:
        return self._greenhouses.get(greenhouse_id)

    def list_greenhouses(self) -> List[Greenhouse]:
        return list(self._greenhouses.values())