#!/usr/bin/env python3
"""US-18: Evaluate climate forecasts on the US-17 test split against naive persistence."""

from __future__ import annotations

import argparse
import csv
import json
import math
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import yaml

from model import GreenLightModel, GreenhouseState


ACTUATOR_IDS = ("fan", "heater", "irrigation", "grow_light")


def parse_utc(ts_str: str) -> datetime:
    cleaned = ts_str.strip().replace("Z", "+00:00")
    dt = datetime.fromisoformat(cleaned)
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def format_utc(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def load_yaml(path: Path) -> Dict[str, Any]:
    with path.open("r", encoding="utf-8") as f:
        return yaml.safe_load(f)


def load_weather_lookup(weather_csv: Path) -> Dict[str, Dict[str, float]]:
    if not weather_csv.exists():
        raise FileNotFoundError(f"Weather file not found: {weather_csv}")
    lookup: Dict[str, Dict[str, float]] = {}
    with weather_csv.open("r", encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        for row in reader:
            ts = format_utc(parse_utc(row["timestamp"]))
            lookup[ts] = {
                k: float(v)
                for k, v in row.items()
                if k != "timestamp" and v is not None and v != ""
            }
    return lookup


def load_us17_test_split(dataset_dir: Path) -> Tuple[Dict[str, Any], List[Dict[str, Any]]]:
    """Load strictly the test split (test.csv) and dataset metadata produced by US-17."""
    test_csv = dataset_dir / "test.csv"
    summary_json = dataset_dir / "summary.json"

    if not test_csv.exists():
        raise FileNotFoundError(f"US-17 test split not found: {test_csv}")

    meta: Dict[str, Any] = {"source": "unknown", "unit_id": "unknown", "sampling_interval_s": 600}
    if summary_json.exists():
        with summary_json.open("r", encoding="utf-8") as f:
            summary_data = json.load(f)
            meta["source"] = summary_data.get("source", "unknown")
            meta["unit_id"] = summary_data.get("unit_id", "unknown")
            meta["sampling_interval_s"] = int(summary_data.get("sampling_interval_s", 600))

    rows: List[Dict[str, Any]] = []
    with test_csv.open("r", encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        for raw in reader:
            dt = parse_utc(raw["timestamp"])
            parsed: Dict[str, Any] = {
                "timestamp": format_utc(dt),
                "dt": dt,
                "unit_id": raw.get("unit_id", meta["unit_id"]),
            }
            for k, v in raw.items():
                if k in ("timestamp", "unit_id"):
                    continue
                if v is None or v == "":
                    parsed[k] = None
                elif k.startswith("actuator_"):
                    parsed[k] = int(float(v))
                else:
                    parsed[k] = float(v)
            rows.append(parsed)

    rows.sort(key=lambda r: r["dt"])
    return meta, rows


def compute_error_metrics(y_true: List[float], y_pred: List[float]) -> Dict[str, Optional[float]]:
    n = len(y_true)
    if n == 0:
        return {"mae": None, "rmse": None}
    abs_err = [abs(a - b) for a, b in zip(y_true, y_pred)]
    sq_err = [(a - b) ** 2 for a, b in zip(y_true, y_pred)]
    mae = sum(abs_err) / n
    rmse = math.sqrt(sum(sq_err) / n)
    return {"mae": round(mae, 4), "rmse": round(rmse, 4)}


def row_to_state(row: Dict[str, Any]) -> GreenhouseState:
    return GreenhouseState(
        air_temperature_c=float(row["air_temperature"]),
        relative_humidity_pct=float(row["relative_humidity"]),
        co2_concentration_ppm=float(row["co2_concentration"]),
        soil_temperature_c=float(row.get("soil_temperature") or row["air_temperature"]),
        soil_moisture_pct=float(row.get("soil_moisture") or 50.0),
    )


def extract_model_value(state: GreenhouseState, var_name: str) -> float:
    mapping = {
        "air_temperature": state.air_temperature_c,
        "relative_humidity": state.relative_humidity_pct,
        "co2_concentration": state.co2_concentration_ppm,
        "soil_temperature": state.soil_temperature_c,
        "soil_moisture": state.soil_moisture_pct,
    }
    if var_name not in mapping:
        raise KeyError(f"Unsupported target variable: {var_name}")
    return mapping[var_name]


def evaluate_run(
    run_name: str,
    model_label: str,
    dataset_dir: Path,
    gh_config_path: Path,
    weather_csv: Path,
    eval_cfg: Dict[str, Any],
) -> Dict[str, Any]:
    meta, test_rows = load_us17_test_split(dataset_dir)
    if not test_rows:
        raise RuntimeError(f"Test split in {dataset_dir / 'test.csv'} is empty.")

    gh_cfg = load_yaml(gh_config_path)
    weather_lookup = load_weather_lookup(weather_csv)
    model = GreenLightModel(gh_cfg)

    eval_params = eval_cfg["evaluation"]
    target_vars: List[str] = list(eval_params["target_variables"])
    horizons_min: List[int] = [int(h) for h in eval_params["horizons_minutes"]]
    step_s = int(eval_params.get("sampling_interval_s", meta["sampling_interval_s"]))

    row_by_ts: Dict[str, Dict[str, Any]] = {r["timestamp"]: r for r in test_rows}
    sorted_weather_keys = sorted(weather_lookup.keys())
    fallback_weather = weather_lookup[sorted_weather_keys[0]]

    # Pre-build step-by-step actuator lookup from test rows (last known state)
    actuators_by_ts: Dict[str, Dict[str, int]] = {}
    for r in test_rows:
        actuators_by_ts[r["timestamp"]] = {
            act: int(r.get(f"actuator_{act}", 0)) for act in ACTUATOR_IDS
        }

    results_by_horizon: Dict[str, Any] = {}

    for h_min in horizons_min:
        h_seconds = h_min * 60
        if h_seconds % step_s != 0:
            raise ValueError(f"Horizon {h_min}m ({h_seconds}s) is not divisible by step {step_s}s")
        n_steps = h_seconds // step_s
        h_key = f"{h_min}m"

        y_true_map: Dict[str, List[float]] = {v: [] for v in target_vars}
        y_model_map: Dict[str, List[float]] = {v: [] for v in target_vars}
        y_pers_map: Dict[str, List[float]] = {v: [] for v in target_vars}

        for start_row in test_rows:
            start_dt: datetime = start_row["dt"]
            target_dt = start_dt + timedelta(seconds=h_seconds)
            target_ts = format_utc(target_dt)

            if target_ts not in row_by_ts:
                continue
            target_row = row_by_ts[target_ts]

            if any(start_row.get(v) is None or target_row.get(v) is None for v in target_vars):
                continue

            # Roll out GreenLightModel for n_steps from t to t + h
            state = row_to_state(start_row)
            last_act = actuators_by_ts[start_row["timestamp"]]
            last_weather = weather_lookup.get(start_row["timestamp"], fallback_weather)

            for s_idx in range(n_steps):
                cur_ts = format_utc(start_dt + timedelta(seconds=s_idx * step_s))
                if cur_ts in actuators_by_ts:
                    last_act = actuators_by_ts[cur_ts]
                if cur_ts in weather_lookup:
                    last_weather = weather_lookup[cur_ts]
                state = model.step(state, last_weather, last_act, dt_seconds=step_s)

            for v in target_vars:
                y_true_map[v].append(float(target_row[v]))
                y_model_map[v].append(extract_model_value(state, v))
                y_pers_map[v].append(float(start_row[v]))

        n_samples = len(y_true_map[target_vars[0]]) if target_vars else 0
        var_metrics: Dict[str, Any] = {}
        for v in target_vars:
            m_err = compute_error_metrics(y_true_map[v], y_model_map[v])
            p_err = compute_error_metrics(y_true_map[v], y_pers_map[v])
            mae_diff = (
                round(m_err["mae"] - p_err["mae"], 4)
                if (m_err["mae"] is not None and p_err["mae"] is not None)
                else None
            )
            rmse_diff = (
                round(m_err["rmse"] - p_err["rmse"], 4)
                if (m_err["rmse"] is not None and p_err["rmse"] is not None)
                else None
            )
            var_metrics[v] = {
                "model": m_err,
                "naive_persistence": p_err,
                "delta_vs_persistence": {
                    "mae_diff": mae_diff,
                    "rmse_diff": rmse_diff,
                },
            }

        results_by_horizon[h_key] = {
            "horizon_minutes": h_min,
            "horizon_steps": n_steps,
            "evaluated_pairs": n_samples,
            "note": (
                None
                if n_samples > 0
                else "Test split duration is shorter than this forecast horizon."
            ),
            "variables": var_metrics,
        }

    return {
        "run_name": run_name,
        "model_label": model_label,
        "data_source": meta["source"],
        "unit_id": meta["unit_id"],
        "dataset_dir": str(dataset_dir),
        "test_split_only": True,
        "test_period": {
            "start_utc": test_rows[0]["timestamp"],
            "end_utc": test_rows[-1]["timestamp"],
            "test_rows": len(test_rows),
        },
        "sampling_interval_s": step_s,
        "horizons": results_by_horizon,
    }


def write_side_by_side_comparison(reports_dir: Path) -> Tuple[Path, Path]:
    """Aggregate all evaluated run reports in reports_dir into side-by-side JSON and Markdown."""
    run_reports: List[Dict[str, Any]] = []
    for p in sorted(reports_dir.glob("*.json")):
        if p.name == "comparison.json":
            continue
        with p.open("r", encoding="utf-8") as f:
            data = json.load(f)
            if "horizons" in data and "run_name" in data:
                run_reports.append(data)

    comparison_json = reports_dir / "comparison.json"
    with comparison_json.open("w", encoding="utf-8") as f:
        json.dump({"runs_compared": len(run_reports), "runs": run_reports}, f, indent=2)
        f.write("\n")

    lines: List[str] = [
        "# Forecast Evaluation — Side-by-Side Run Comparison (US-18)",
        "",
        "| Run | Model | Data Source | Test Rows | Horizon | Variable | Model MAE | Persistence MAE | Model RMSE | Persistence RMSE | Pairs |",
        "| :--- | :--- | :--- | ---: | ---: | :--- | ---: | ---: | ---: | ---: | ---: |",
    ]

    for rep in run_reports:
        for h_key, h_data in rep["horizons"].items():
            pairs = h_data["evaluated_pairs"]
            for var_name, m_data in h_data["variables"].items():
                m_mae = m_data["model"]["mae"]
                p_mae = m_data["naive_persistence"]["mae"]
                m_rmse = m_data["model"]["rmse"]
                p_rmse = m_data["naive_persistence"]["rmse"]
                lines.append(
                    f"| {rep['run_name']} | {rep['model_label']} | `{rep['data_source']}` | "
                    f"{rep['test_period']['test_rows']} | {h_key} | `{var_name}` | "
                    f"{m_mae if m_mae is not None else 'N/A'} | "
                    f"{p_mae if p_mae is not None else 'N/A'} | "
                    f"{m_rmse if m_rmse is not None else 'N/A'} | "
                    f"{p_rmse if p_rmse is not None else 'N/A'} | {pairs} |"
                )

    comparison_md = reports_dir / "comparison.md"
    with comparison_md.open("w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")

    return comparison_json, comparison_md


def main() -> None:
    parser = argparse.ArgumentParser(description="Evaluate climate forecasts on US-17 test split.")
    parser.add_argument("--config", default="ai-model/configs/forecast_eval.yaml", help="Eval config YAML")
    parser.add_argument("--run-name", required=True, help="Unique identifier for this evaluation run")
    parser.add_argument("--model-label", default="GreenLight-default", help="Human-readable model label")
    parser.add_argument("--dataset-dir", default=None, help="Directory produced by US-17 containing test.csv")
    parser.add_argument("--gh-config", default=None, help="Greenhouse physical config YAML")
    parser.add_argument("--weather-csv", default=None, help="Weather CSV used for rollout")
    parser.add_argument("--reports-dir", default=None, help="Output directory for evaluation reports")
    args = parser.parse_args()

    eval_cfg = load_yaml(Path(args.config))
    io_cfg = eval_cfg["io"]

    dataset_dir = Path(args.dataset_dir or io_cfg["default_dataset_dir"])
    gh_config = Path(args.gh_config or io_cfg["default_gh_config"])
    weather_csv = Path(args.weather_csv or io_cfg["default_weather_csv"])
    reports_dir = Path(args.reports_dir or io_cfg["reports_dir"])

    report = evaluate_run(
        run_name=args.run_name,
        model_label=args.model_label,
        dataset_dir=dataset_dir,
        gh_config_path=gh_config,
        weather_csv=weather_csv,
        eval_cfg=eval_cfg,
    )

    reports_dir.mkdir(parents=True, exist_ok=True)
    report_path = reports_dir / f"{args.run_name}.json"
    with report_path.open("w", encoding="utf-8") as f:
        json.dump(report, f, indent=2)
        f.write("\n")

    comp_json, comp_md = write_side_by_side_comparison(reports_dir)
    print(f"Evaluation report saved: {report_path}")
    print(f"Side-by-side comparison updated: {comp_md} ({comp_json})")


if __name__ == "__main__":
    main()
