#!/usr/bin/env python3
"""US-19: Calibrate GreenLight physical parameters on a US-17 training period."""

from __future__ import annotations

import argparse
import copy
import csv
import json
import math
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
import yaml
from scipy.optimize import least_squares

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


def get_nested_value(cfg: Dict[str, Any], dotted_path: str) -> float:
    cur: Any = cfg
    for part in dotted_path.split("."):
        cur = cur[part]
    return float(cur)


def set_nested_value(cfg: Dict[str, Any], dotted_path: str, value: float) -> None:
    parts = dotted_path.split(".")
    cur: Any = cfg
    for part in parts[:-1]:
        cur = cur[part]
    cur[parts[-1]] = float(value)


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


def load_us17_train_split(dataset_dir: Path) -> Tuple[Dict[str, Any], List[Dict[str, Any]]]:
    """Load strictly the training split (train.csv) and metadata produced by US-17."""
    train_csv = dataset_dir / "train.csv"
    summary_json = dataset_dir / "summary.json"

    if not train_csv.exists():
        raise FileNotFoundError(f"US-17 train split not found: {train_csv}")

    meta: Dict[str, Any] = {"source": "unknown", "unit_id": "unknown", "sampling_interval_s": 600}
    if summary_json.exists():
        with summary_json.open("r", encoding="utf-8") as f:
            summary_data = json.load(f)
            meta["source"] = summary_data.get("source", "unknown")
            meta["unit_id"] = summary_data.get("unit_id", "unknown")
            meta["sampling_interval_s"] = int(summary_data.get("sampling_interval_s", 600))

    rows: List[Dict[str, Any]] = []
    with train_csv.open("r", encoding="utf-8", newline="") as f:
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


def build_contiguous_windows(
    train_rows: List[Dict[str, Any]],
    horizon_steps: int,
    stride_steps: int,
    step_s: int,
    target_vars: List[str],
) -> List[List[Dict[str, Any]]]:
    """Extract contiguous multi-step trajectory windows without crossing dropped gaps."""
    windows: List[List[Dict[str, Any]]] = []
    expected_delta = timedelta(seconds=step_s)
    n = len(train_rows)

    for start_idx in range(0, n - horizon_steps, stride_steps):
        window = train_rows[start_idx : start_idx + horizon_steps + 1]
        contiguous = True
        for k in range(horizon_steps):
            if window[k + 1]["dt"] - window[k]["dt"] != expected_delta:
                contiguous = False
                break
        if not contiguous:
            continue

        valid_values = all(
            row.get(v) is not None for row in window for v in target_vars
        )
        if not valid_values:
            continue

        windows.append(window)

    return windows


def simulate_windows(
    gh_cfg: Dict[str, Any],
    windows: List[List[Dict[str, Any]]],
    weather_lookup: Dict[str, Dict[str, float]],
    fallback_weather: Dict[str, float],
    step_s: int,
    target_vars: List[str],
    residual_scales: Dict[str, float],
) -> Tuple[np.ndarray, Dict[str, Dict[str, float]]]:
    """Roll out GreenLightModel across all training windows and return scaled residuals + MAE/RMSE."""
    model = GreenLightModel(gh_cfg)
    residuals: List[float] = []
    y_true_map: Dict[str, List[float]] = {v: [] for v in target_vars}
    y_pred_map: Dict[str, List[float]] = {v: [] for v in target_vars}

    for window in windows:
        state = row_to_state(window[0])
        for k in range(len(window) - 1):
            cur_row = window[k]
            next_row = window[k + 1]
            cur_ts = cur_row["timestamp"]

            weather = weather_lookup.get(cur_ts, fallback_weather)
            actuators = {
                act: int(cur_row.get(f"actuator_{act}", 0)) for act in ACTUATOR_IDS
            }
            state = model.step(state, weather, actuators, dt_seconds=step_s)

            for v in target_vars:
                pred = extract_model_value(state, v)
                obs = float(next_row[v])
                scale = float(residual_scales.get(v, 1.0))
                residuals.append((pred - obs) / scale)
                y_true_map[v].append(obs)
                y_pred_map[v].append(pred)

    metrics: Dict[str, Dict[str, float]] = {}
    for v in target_vars:
        diffs = [p - o for p, o in zip(y_pred_map[v], y_true_map[v])]
        mae = sum(abs(d) for d in diffs) / len(diffs)
        rmse = math.sqrt(sum(d * d for d in diffs) / len(diffs))
        metrics[v] = {"mae": round(mae, 5), "rmse": round(rmse, 5)}

    return np.asarray(residuals, dtype=float), metrics


def run_calibration(
    run_name: str,
    dataset_dir: Path,
    base_gh_config_path: Path,
    weather_csv: Path,
    calib_cfg: Dict[str, Any],
    output_dir: Path,
    ground_truth_gh_path: Optional[Path] = None,
) -> Dict[str, Any]:
    meta, train_rows = load_us17_train_split(dataset_dir)
    if len(train_rows) < 2:
        raise RuntimeError(f"Insufficient training rows in {dataset_dir / 'train.csv'}")

    base_gh_cfg = load_yaml(base_gh_config_path)
    weather_lookup = load_weather_lookup(weather_csv)
    fallback_weather = weather_lookup[sorted(weather_lookup.keys())[0]]

    cal_params_spec: List[Dict[str, Any]] = calib_cfg["calibration"]["parameters"]
    obj_cfg: Dict[str, Any] = calib_cfg["calibration"]["objective"]
    opt_cfg: Dict[str, Any] = calib_cfg["calibration"]["optimizer"]

    target_vars: List[str] = list(obj_cfg["target_variables"])
    residual_scales: Dict[str, float] = dict(obj_cfg["residual_scales"])
    horizon_steps = int(obj_cfg["rollout_horizon_steps"])
    stride_steps = int(obj_cfg["stride_steps"])
    step_s = int(meta["sampling_interval_s"])

    windows = build_contiguous_windows(
        train_rows=train_rows,
        horizon_steps=horizon_steps,
        stride_steps=stride_steps,
        step_s=step_s,
        target_vars=target_vars,
    )
    if not windows:
        raise RuntimeError(
            "No contiguous multi-step windows found in train.csv. "
            "Reduce rollout_horizon_steps or verify training data continuity."
        )

    param_paths = [p["path"] for p in cal_params_spec]
    lower_bounds = np.array([float(p["bounds"][0]) for p in cal_params_spec], dtype=float)
    upper_bounds = np.array([float(p["bounds"][1]) for p in cal_params_spec], dtype=float)
    x0 = np.array([get_nested_value(base_gh_cfg, path) for path in param_paths], dtype=float)
    x0_clipped = np.clip(x0, lower_bounds + 1e-12, upper_bounds - 1e-12)
    x_scale = np.maximum(np.abs(x0_clipped), 1e-12)

    init_res, init_metrics = simulate_windows(
        gh_cfg=base_gh_cfg,
        windows=windows,
        weather_lookup=weather_lookup,
        fallback_weather=fallback_weather,
        step_s=step_s,
        target_vars=target_vars,
        residual_scales=residual_scales,
    )
    initial_cost = float(0.5 * np.sum(init_res ** 2))

    def residual_fn(x_vec: np.ndarray) -> np.ndarray:
        candidate_cfg = copy.deepcopy(base_gh_cfg)
        for path, val in zip(param_paths, x_vec):
            set_nested_value(candidate_cfg, path, float(val))
        res, _ = simulate_windows(
            gh_cfg=candidate_cfg,
            windows=windows,
            weather_lookup=weather_lookup,
            fallback_weather=fallback_weather,
            step_s=step_s,
            target_vars=target_vars,
            residual_scales=residual_scales,
        )
        return res

    opt_result = least_squares(
        fun=residual_fn,
        x0=x0_clipped,
        bounds=(lower_bounds, upper_bounds),
        method=str(opt_cfg.get("method", "trf")),
        x_scale=x_scale,
        max_nfev=int(opt_cfg.get("max_nfev", 120)),
        ftol=float(opt_cfg.get("ftol", 1e-8)),
        xtol=float(opt_cfg.get("xtol", 1e-8)),
    )

    calibrated_gh_cfg = copy.deepcopy(base_gh_cfg)
    for path, val in zip(param_paths, opt_result.x):
        set_nested_value(calibrated_gh_cfg, path, float(val))

    final_res, final_metrics = simulate_windows(
        gh_cfg=calibrated_gh_cfg,
        windows=windows,
        weather_lookup=weather_lookup,
        fallback_weather=fallback_weather,
        step_s=step_s,
        target_vars=target_vars,
        residual_scales=residual_scales,
    )
    final_cost = float(0.5 * np.sum(final_res ** 2))

    gt_cfg = load_yaml(ground_truth_gh_path) if ground_truth_gh_path is not None else None
    param_records: List[Dict[str, Any]] = []
    all_within_tol = True

    for spec, init_val, cal_val in zip(cal_params_spec, x0_clipped, opt_result.x):
        path = spec["path"]
        rec: Dict[str, Any] = {
            "path": path,
            "description": spec.get("description", ""),
            "bounds": spec["bounds"],
            "initial_value": float(init_val),
            "calibrated_value": float(cal_val),
        }
        if gt_cfg is not None:
            true_val = get_nested_value(gt_cfg, path)
            abs_err = abs(float(cal_val) - true_val)
            rel_err = abs_err / max(abs(true_val), 1e-12)
            tol = float(spec.get("recovery_tolerance_rel", 0.05))
            passed = bool(rel_err <= tol)
            if not passed:
                all_within_tol = False
            rec["ground_truth_value"] = true_val
            rec["abs_error"] = round(abs_err, 10)
            rec["rel_error"] = round(rel_err, 6)
            rec["recovery_tolerance_rel"] = tol
            rec["within_tolerance"] = passed
        param_records.append(rec)

    run_dir = output_dir / run_name
    run_dir.mkdir(parents=True, exist_ok=True)

    calibrated_yaml_path = run_dir / "greenhouse_calibrated.yaml"
    with calibrated_yaml_path.open("w", encoding="utf-8") as f:
        yaml.safe_dump(calibrated_gh_cfg, f, sort_keys=False)

    report: Dict[str, Any] = {
        "run_name": run_name,
        "data_source": meta["source"],
        "unit_id": meta["unit_id"],
        "dataset_dir": str(dataset_dir),
        "base_gh_config": str(base_gh_config_path),
        "weather_csv": str(weather_csv),
        "calibrated_gh_config_output": str(calibrated_yaml_path),
        "training_period": {
            "split": "train",
            "start_utc": train_rows[0]["timestamp"],
            "end_utc": train_rows[-1]["timestamp"],
            "train_rows": len(train_rows),
            "sampling_interval_s": step_s,
            "rollout_horizon_steps": horizon_steps,
            "stride_steps": stride_steps,
            "evaluated_windows": len(windows),
        },
        "optimizer": {
            "method": str(opt_cfg.get("method", "trf")),
            "success": bool(opt_result.success),
            "status": int(opt_result.status),
            "message": str(opt_result.message),
            "nfev": int(opt_result.nfev),
            "initial_cost": round(initial_cost, 6),
            "final_cost": round(final_cost, 6),
        },
        "parameters": param_records,
        "training_metrics": {
            "before_calibration": init_metrics,
            "after_calibration": final_metrics,
        },
    }

    if gt_cfg is not None:
        report["twin_validation"] = {
            "ground_truth_gh_config": str(ground_truth_gh_path),
            "all_parameters_within_tolerance": all_within_tol,
        }

    report_path = run_dir / "calibration_report.json"
    with report_path.open("w", encoding="utf-8") as f:
        json.dump(report, f, indent=2)
        f.write("\n")

    return report


def main() -> None:
    parser = argparse.ArgumentParser(description="Calibrate GreenLight climate model on US-17 train split.")
    parser.add_argument("--config", default="ai-model/configs/calibration.yaml", help="Calibration config YAML")
    parser.add_argument("--run-name", required=True, help="Unique name for this calibration run")
    parser.add_argument("--dataset-dir", default=None, help="US-17 dataset directory containing train.csv")
    parser.add_argument("--base-gh-config", default=None, help="Starting greenhouse config YAML")
    parser.add_argument("--weather-csv", default=None, help="Weather CSV aligned with dataset period")
    parser.add_argument("--output-dir", default=None, help="Directory where calibrated artifacts are saved")
    parser.add_argument(
        "--ground-truth-gh-config",
        default=None,
        help="Optional known greenhouse YAML for twin-experiment parameter recovery verification",
    )
    args = parser.parse_args()

    calib_cfg = load_yaml(Path(args.config))
    io_cfg = calib_cfg["io"]

    dataset_dir = Path(args.dataset_dir or io_cfg["default_dataset_dir"])
    base_gh_config = Path(args.base_gh_config or io_cfg["default_base_gh_config"])
    weather_csv = Path(args.weather_csv or io_cfg["default_weather_csv"])
    output_dir = Path(args.output_dir or io_cfg["output_dir"])
    gt_path = Path(args.ground_truth_gh_config) if args.ground_truth_gh_config else None

    report = run_calibration(
        run_name=args.run_name,
        dataset_dir=dataset_dir,
        base_gh_config_path=base_gh_config,
        weather_csv=weather_csv,
        calib_cfg=calib_cfg,
        output_dir=output_dir,
        ground_truth_gh_path=gt_path,
    )

    print(f"Calibration completed: {output_dir / args.run_name}")
    print(f"Cost: {report['optimizer']['initial_cost']} -> {report['optimizer']['final_cost']} (nfev={report['optimizer']['nfev']})")
    for p in report["parameters"]:
        line = f"  {p['path']}: {p['initial_value']:.6g} -> {p['calibrated_value']:.6g}"
        if "ground_truth_value" in p:
            line += f" (true={p['ground_truth_value']:.6g}, rel_err={p['rel_error']*100:.2f}%, pass={p['within_tolerance']})"
        print(line)


if __name__ == "__main__":
    main()
