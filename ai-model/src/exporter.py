from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, List

import pandas as pd


SENSOR_UNITS = {
    "air_temperature": "C",
    "relative_humidity": "%",
    "co2_concentration": "ppm",
    "soil_temperature": "C",
    "soil_moisture": "%",
}


class US15Exporter:
    """Exports simulation results in the CSV schema defined by US-15."""

    def __init__(self, output_dir: str | Path) -> None:
        self.output_dir = Path(output_dir)
        self.output_dir.mkdir(parents=True, exist_ok=True)

    def export(
        self,
        sensor_rows: List[Dict[str, Any]],
        actuator_rows: List[Dict[str, Any]],
        metadata: Dict[str, Any],
    ) -> None:
        sensors_df = pd.DataFrame(
            sensor_rows,
            columns=["timestamp", "metric", "value", "unit", "is_valid"],
        )
        actuators_df = pd.DataFrame(
            actuator_rows,
            columns=["timestamp", "actuator_id", "state"],
        )

        sensors_path = self.output_dir / "sensors.csv"
        actuators_path = self.output_dir / "actuators.csv"
        metadata_path = self.output_dir / "metadata.json"

        sensors_df.to_csv(sensors_path, index=False)
        actuators_df.to_csv(actuators_path, index=False)

        with metadata_path.open("w", encoding="utf-8") as f:
            json.dump(metadata, f, indent=2, sort_keys=True)