from __future__ import annotations

import math
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pandas as pd


def generate_weather_files(
    start_utc: str = "2026-12-07T00:00:00Z",
    duration_hours: int = 72,
    step_seconds: int = 600,
    output_dir: str = "ai-model/data",
) -> None:
    out_path = Path(output_dir)
    out_path.mkdir(parents=True, exist_ok=True)

    start_dt = datetime.fromisoformat(start_utc.replace("Z", "+00:00")).astimezone(timezone.utc)
    n_steps = (duration_hours * 3600) // step_seconds + 1

    outdoor_rows = []
    indoor_rows = []

    for i in range(n_steps):
        current_dt = start_dt + timedelta(seconds=i * step_seconds)
        ts_str = current_dt.strftime("%Y-%m-%dT%H:%M:%SZ")
        hour_of_day = current_dt.hour + current_dt.minute / 60.0

        # Scenario A: Outdoor invernale a Torino (ciclo giornaliero realistico)
        solar_angle = math.sin(math.pi * (hour_of_day - 7.5) / 9.5)
        solar_wm2 = max(0.0, 320.0 * solar_angle) if 7.5 <= hour_of_day <= 17.0 else 0.0
        temp_out = 5.5 + 4.5 * math.sin(2.0 * math.pi * (hour_of_day - 9.0) / 24.0)
        rh_out = min(95.0, max(45.0, 78.0 - 15.0 * math.sin(2.0 * math.pi * (hour_of_day - 9.0) / 24.0)))
        wind_ms = 1.2 + 0.6 * math.sin(2.0 * math.pi * hour_of_day / 12.0)

        outdoor_rows.append(
            {
                "timestamp": ts_str,
                "ext_temperature_c": round(temp_out, 2),
                "ext_humidity_pct": round(rh_out, 2),
                "solar_radiation_wm2": round(solar_wm2, 2),
                "wind_speed_ms": round(wind_ms, 2),
                "ext_co2_ppm": 420.0,
            }
        )

        # Scenario B: Indoor (stanza/laboratorio senza radiazione solare diretta né vento)
        temp_in = 20.0 + 0.5 * math.sin(2.0 * math.pi * (hour_of_day - 10.0) / 24.0)
        indoor_rows.append(
            {
                "timestamp": ts_str,
                "ext_temperature_c": round(temp_in, 2),
                "ext_humidity_pct": 50.0,
                "solar_radiation_wm2": 0.0,
                "wind_speed_ms": 0.0,
                "ext_co2_ppm": 450.0,
            }
        )

    pd.DataFrame(outdoor_rows).to_csv(out_path / "weather_outdoor_torino.csv", index=False)
    pd.DataFrame(indoor_rows).to_csv(out_path / "weather_indoor_room.csv", index=False)


if __name__ == "__main__":
    generate_weather_files()
    print("Generated weather_outdoor_torino.csv and weather_indoor_room.csv")