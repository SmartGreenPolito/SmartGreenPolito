from __future__ import annotations

import argparse
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List

import numpy as np
import pandas as pd
import yaml

from exporter import SENSOR_UNITS, US15Exporter
from model import GreenLightModel, GreenhouseState


ACTUATOR_IDS = ("fan", "heater", "irrigation", "grow_light")


def load_yaml(path: str | Path) -> Dict[str, Any]:
    with Path(path).open("r", encoding="utf-8") as f:
        return yaml.safe_load(f)


def compute_baseline_actuators(
    current_dt: datetime,
    state: GreenhouseState,
    gh_cfg: Dict[str, Any],
    ctrl_cfg: Dict[str, Any],
) -> Dict[str, int]:
    hour = current_dt.hour + current_dt.minute / 60.0

    light_on = (
        1
        if ctrl_cfg["grow_light_on_hour_utc"] <= hour < ctrl_cfg["grow_light_off_hour_utc"]
        else 0
    )
    fan_on = (
        1
        if (
            state.air_temperature_c > ctrl_cfg["fan_temp_threshold_c"]
            or state.relative_humidity_pct > ctrl_cfg["fan_humidity_threshold_pct"]
        )
        else 0
    )
    irrig_on = (
        1
        if state.soil_moisture_pct < ctrl_cfg["irrigation_moisture_threshold_pct"]
        else 0
    )

    raw_states = {
        "fan": fan_on,
        "heater": 0,  # Forced OFF per US-15 until hardware is installed
        "irrigation": irrig_on,
        "grow_light": light_on,
    }

    return {
        act_id: (raw_states[act_id] if gh_cfg["actuators"][act_id]["installed"] else 0)
        for act_id in ACTUATOR_IDS
    }


def append_sensor_snapshot(
    rows: List[Dict[str, Any]],
    ts_str: str,
    state: GreenhouseState,
) -> None:
    metrics = {
        "air_temperature": round(state.air_temperature_c, 3),
        "relative_humidity": round(state.relative_humidity_pct, 3),
        "co2_concentration": round(state.co2_concentration_ppm, 2),
        "soil_temperature": round(state.soil_temperature_c, 3),
        "soil_moisture": round(state.soil_moisture_pct, 3),
    }
    for metric_name, val in metrics.items():
        rows.append(
            {
                "timestamp": ts_str,
                "metric": metric_name,
                "value": val,
                "unit": SENSOR_UNITS[metric_name],
                "is_valid": "true",
            }
        )


def run_simulation(
    gh_config_path: str,
    sim_config_path: str,
    env_override: str | None = None,
    output_override: str | None = None,
) -> Path:
    gh_cfg = load_yaml(gh_config_path)
    sim_cfg = load_yaml(sim_config_path)

    sim_params = sim_cfg["simulation"]
    np.random.seed(int(sim_params.get("random_seed", 42)))

    environment = env_override or sim_params["environment"]
    if environment not in ("outdoor", "indoor"):
        raise ValueError(f"Unsupported environment '{environment}'. Use 'outdoor' or 'indoor'.")

    weather_path = (
        sim_cfg["inputs"]["outdoor_weather_csv"]
        if environment == "outdoor"
        else sim_cfg["inputs"]["indoor_weather_csv"]
    )
    weather_df = pd.read_csv(weather_path).set_index("timestamp")

    step_seconds = int(sim_params["sampling_interval_s"])
    duration_hours = int(sim_params["duration_hours"])
    n_steps = (duration_hours * 3600) // step_seconds

    start_dt = datetime.fromisoformat(sim_params["start_utc"].replace("Z", "+00:00")).astimezone(
        timezone.utc
    )

    init_cfg = sim_cfg["initial_state"]
    state = GreenhouseState(
        air_temperature_c=float(init_cfg["air_temperature_c"]),
        relative_humidity_pct=float(init_cfg["relative_humidity_pct"]),
        co2_concentration_ppm=float(init_cfg["co2_concentration_ppm"]),
        soil_temperature_c=float(init_cfg["soil_temperature_c"]),
        soil_moisture_pct=float(init_cfg["soil_moisture_pct"]),
    )

    model = GreenLightModel(gh_cfg)
    ctrl_cfg = sim_cfg["baseline_control"]

    sensor_rows: List[Dict[str, Any]] = []
    actuator_rows: List[Dict[str, Any]] = []

    # Stato iniziale t = 0
    t0_str = start_dt.strftime("%Y-%m-%dT%H:%M:%SZ")
    append_sensor_snapshot(sensor_rows, t0_str, state)

    prev_actuators = compute_baseline_actuators(start_dt, state, gh_cfg, ctrl_cfg)
    for act_id in ACTUATOR_IDS:
        actuator_rows.append(
            {
                "timestamp": t0_str,
                "actuator_id": act_id,
                "state": prev_actuators[act_id],
            }
        )

    # Loop deterministico a passi da 600 s
    for step_idx in range(n_steps):
        step_dt = start_dt + timedelta(seconds=step_idx * step_seconds)
        next_dt = start_dt + timedelta(seconds=(step_idx + 1) * step_seconds)
        step_ts = step_dt.strftime("%Y-%m-%dT%H:%M:%SZ")
        next_ts = next_dt.strftime("%Y-%m-%dT%H:%M:%SZ")

        if step_ts not in weather_df.index:
            raise KeyError(f"Missing weather data for timestamp {step_ts} in {weather_path}")

        weather_row = weather_df.loc[step_ts].to_dict()
        current_actuators = compute_baseline_actuators(step_dt, state, gh_cfg, ctrl_cfg)

        # Registra eventuali cambi di stato degli attuatori
        for act_id in ACTUATOR_IDS:
            if current_actuators[act_id] != prev_actuators[act_id]:
                actuator_rows.append(
                    {
                        "timestamp": step_ts,
                        "actuator_id": act_id,
                        "state": current_actuators[act_id],
                    }
                )
        prev_actuators = current_actuators

        state = model.step(state, weather_row, current_actuators, dt_seconds=step_seconds)
        append_sensor_snapshot(sensor_rows, next_ts, state)

    base_out = Path(output_override or sim_cfg["output"]["directory"])
    run_out_dir = base_out / f"{gh_cfg['unit_id']}_{environment}"

    metadata = {
        "unit_id": gh_cfg["unit_id"],
        "source": sim_params["source"],
        "environment": environment,
        "start_utc": sim_params["start_utc"],
        "duration_hours": duration_hours,
        "sampling_interval_s": step_seconds,
        "weather_input": str(weather_path),
        "schema_reference": "US-15",
    }

    exporter = US15Exporter(run_out_dir)
    exporter.export(sensor_rows, actuator_rows, metadata)
    return run_out_dir


def main() -> None:
    parser = argparse.ArgumentParser(description="Run local GreenLight climate simulation (US-16).")
    parser.add_argument(
        "--gh-config",
        default="ai-model/configs/greenhouse_default.yaml",
        help="Path to greenhouse physical configuration YAML.",
    )
    parser.add_argument(
        "--sim-config",
        default="ai-model/configs/sim_scenario.yaml",
        help="Path to simulation scenario YAML.",
    )
    parser.add_argument(
        "--env",
        choices=["outdoor", "indoor"],
        default=None,
        help="Override environment scenario (outdoor or indoor).",
    )
    parser.add_argument(
        "--output-dir",
        default=None,
        help="Override base output directory.",
    )
    args = parser.parse_args()

    out_dir = run_simulation(
        gh_config_path=args.gh_config,
        sim_config_path=args.sim_config,
        env_override=args.env,
        output_override=args.output_dir,
    )
    print(f"Simulation completed successfully. Outputs saved to: {out_dir}")


if __name__ == "__main__":
    main()