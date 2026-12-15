#!/usr/bin/env python3
"""US-17: Build a clean, time-aligned, training-ready dataset from US-15 inputs."""

import argparse
import bisect
import csv
import json
import math
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import yaml


TIMESTAMP_CANDIDATES = ("timestamp", "timestamp_utc", "time", "datetime")
METRIC_CANDIDATES = ("metric", "variable", "sensor_type", "sensor_id", "sensor")
VALUE_CANDIDATES = ("value", "reading", "val")
ACTUATOR_CANDIDATES = ("actuator", "actuator_id", "device", "name")
STATE_CANDIDATES = ("state", "value", "status", "val")


def parse_utc(ts_str: str) -> datetime:
    cleaned = ts_str.strip().replace("Z", "+00:00")
    dt = datetime.fromisoformat(cleaned)
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def format_utc(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def resolve_column(headers: List[str], candidates: Tuple[str, ...], label: str) -> str:
    lower_map = {h.strip().lower(): h for h in headers}
    for cand in candidates:
        if cand in lower_map:
            return lower_map[cand]
    raise ValueError(f"Missing required {label} column. Found headers: {headers}")


def parse_bool_flag(raw: Any) -> bool:
    if raw is None:
        return True
    s = str(raw).strip().lower()
    if s in ("", "1", "true", "yes", "y"):
        return True
    if s in ("0", "false", "no", "n"):
        return False
    return True


def parse_actuator_state(raw: Any) -> Optional[int]:
    if raw is None:
        return None
    s = str(raw).strip().lower()
    if s in ("1", "1.0", "true", "on", "open", "active"):
        return 1
    if s in ("0", "0.0", "false", "off", "closed", "inactive"):
        return 0
    try:
        val = float(s)
        if math.isnan(val) or math.isinf(val):
            return None
        return 1 if val > 0.0 else 0
    except ValueError:
        return None


def load_us15_dataset(input_dir: Path) -> Dict[str, Any]:
    """Load US-15 sensors.csv, actuators.csv, and metadata.json identically for simulated or real data."""
    sensors_path = input_dir / "sensors.csv"
    actuators_path = input_dir / "actuators.csv"
    metadata_path = input_dir / "metadata.json"

    if not sensors_path.exists():
        raise FileNotFoundError(f"sensors.csv not found in {input_dir}")
    if not actuators_path.exists():
        raise FileNotFoundError(f"actuators.csv not found in {input_dir}")

    metadata: Dict[str, Any] = {"source": "unknown", "unit_id": "unknown"}
    if metadata_path.exists():
        with metadata_path.open("r", encoding="utf-8") as f:
            metadata.update(json.load(f))

    sensor_rows: List[Dict[str, Any]] = []
    with sensors_path.open("r", encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        headers = reader.fieldnames or []
        ts_col = resolve_column(headers, TIMESTAMP_CANDIDATES, "timestamp")
        metric_col = resolve_column(headers, METRIC_CANDIDATES, "metric/sensor")
        val_col = resolve_column(headers, VALUE_CANDIDATES, "value")
        unit_col = next((h for h in headers if h.strip().lower() == "unit_id"), None)
        valid_col = next((h for h in headers if h.strip().lower() == "is_valid"), None)

        for row in reader:
            if unit_col and row.get(unit_col) and metadata["unit_id"] == "unknown":
                metadata["unit_id"] = row[unit_col].strip()
            sensor_rows.append(
                {
                    "timestamp": parse_utc(row[ts_col]),
                    "metric": row[metric_col].strip(),
                    "raw_value": row[val_col],
                    "is_valid": parse_bool_flag(row[valid_col]) if valid_col else True,
                }
            )

    actuator_rows: List[Dict[str, Any]] = []
    with actuators_path.open("r", encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        headers = reader.fieldnames or []
        ts_col = resolve_column(headers, TIMESTAMP_CANDIDATES, "timestamp")
        act_col = resolve_column(headers, ACTUATOR_CANDIDATES, "actuator")
        state_col = resolve_column(headers, STATE_CANDIDATES, "state")

        for row in reader:
            parsed_state = parse_actuator_state(row[state_col])
            if parsed_state is None:
                continue
            actuator_rows.append(
                {
                    "timestamp": parse_utc(row[ts_col]),
                    "actuator": row[act_col].strip(),
                    "state": parsed_state,
                }
            )

    return {
        "metadata": metadata,
        "sensors": sensor_rows,
        "actuators": actuator_rows,
    }


def interpolate_bounded(series: List[Optional[float]], max_gap: int) -> Tuple[List[Optional[float]], int]:
    """Linearly interpolate internal None gaps of length <= max_gap."""
    out = list(series)
    n = len(out)
    interpolated_count = 0
    i = 0
    while i < n:
        if out[i] is not None:
            i += 1
            continue
        start = i
        while i < n and out[i] is None:
            i += 1
        end = i
        gap_len = end - start
        left_idx = start - 1
        right_idx = end
        if left_idx >= 0 and right_idx < n and gap_len <= max_gap:
            left_val = out[left_idx]
            right_val = out[right_idx]
            assert left_val is not None and right_val is not None
            for step in range(1, gap_len + 1):
                alpha = step / (gap_len + 1)
                out[left_idx + step] = left_val + alpha * (right_val - left_val)
                interpolated_count += 1
    return out, interpolated_count


def build_training_dataset(input_dir: Path, output_dir: Path, cfg: Dict[str, Any]) -> Dict[str, Any]:
    raw = load_us15_dataset(input_dir)
    metadata = raw["metadata"]
    sensor_rows = raw["sensors"]
    actuator_rows = raw["actuators"]

    interval_s = int(cfg["pipeline"]["sampling_interval_s"])
    bounds: Dict[str, List[float]] = cfg.get("validation_bounds", {})
    gap_cfg = cfg["gap_handling"]
    max_interp_steps = int(gap_cfg.get("max_interp_gap_steps", 3))
    long_gap_policy = str(gap_cfg.get("long_gap_policy", "drop")).lower()

    discovered_metrics = sorted({r["metric"] for r in sensor_rows})
    raw_counts = defaultdict(int)
    invalid_counts = defaultdict(int)
    valid_records: List[Tuple[datetime, str, float]] = []

    for r in sensor_rows:
        metric = r["metric"]
        raw_counts[metric] += 1
        if not r["is_valid"]:
            invalid_counts[metric] += 1
            continue

        try:
            val = float(r["raw_value"])
        except (TypeError, ValueError):
            invalid_counts[metric] += 1
            continue

        if math.isnan(val) or math.isinf(val):
            invalid_counts[metric] += 1
            continue

        if metric in bounds:
            low, high = float(bounds[metric][0]), float(bounds[metric][1])
            if val < low or val > high:
                invalid_counts[metric] += 1
                continue

        valid_records.append((r["timestamp"], metric, val))

    if not valid_records:
        raise RuntimeError("No valid sensor readings found after validation filtering.")

    min_ts = min(t for t, _, _ in valid_records)
    max_ts = max(t for t, _, _ in valid_records)
    start_epoch = (int(min_ts.timestamp()) // interval_s) * interval_s
    end_epoch = (int(max_ts.timestamp()) // interval_s) * interval_s
    grid_epochs = list(range(start_epoch, end_epoch + interval_s, interval_s))
    n_steps = len(grid_epochs)

    binned: Dict[str, List[List[float]]] = {m: [[] for _ in range(n_steps)] for m in discovered_metrics}
    for ts, metric, val in valid_records:
        idx = int((ts.timestamp() - start_epoch) // interval_s)
        if 0 <= idx < n_steps:
            binned[metric][idx].append(val)

    sensor_grid: Dict[str, List[Optional[float]]] = {}
    missing_before_fill: Dict[str, int] = {}
    interpolated_steps: Dict[str, int] = {}
    missing_after_fill: Dict[str, int] = {}

    for m in discovered_metrics:
        raw_series: List[Optional[float]] = [
            (sum(vals) / len(vals) if vals else None) for vals in binned[m]
        ]
        missing_before_fill[m] = sum(1 for v in raw_series if v is None)
        filled_series, n_interp = interpolate_bounded(raw_series, max_interp_steps)
        sensor_grid[m] = filled_series
        interpolated_steps[m] = n_interp
        missing_after_fill[m] = sum(1 for v in filled_series if v is None)

    act_cfg = cfg.get("actuators", {})
    default_states: Dict[str, int] = {k: int(v) for k, v in act_cfg.get("default_states", {}).items()}
    discovered_actuators = sorted(
        set(act_cfg.get("expected_ids", []))
        | {r["actuator"] for r in actuator_rows}
        | set(default_states.keys())
    )

    events_by_actuator: Dict[str, List[Tuple[float, int]]] = {a: [] for a in discovered_actuators}
    for r in sorted(actuator_rows, key=lambda x: (x["timestamp"].timestamp(), x["actuator"])):
        events_by_actuator[r["actuator"]].append((r["timestamp"].timestamp(), int(r["state"])))

    actuator_grid: Dict[str, List[int]] = {}
    for act in discovered_actuators:
        events = events_by_actuator[act]
        event_times = [e[0] for e in events]
        default_val = default_states.get(act, 0)
        aligned_states: List[int] = []
        for ep in grid_epochs:
            pos = bisect.bisect_right(event_times, float(ep)) - 1
            if pos >= 0:
                aligned_states.append(events[pos][1])
            else:
                aligned_states.append(default_val)
        actuator_grid[act] = aligned_states

    clean_rows: List[Dict[str, Any]] = []
    dropped_rows = 0
    for i, ep in enumerate(grid_epochs):
        has_missing = any(sensor_grid[m][i] is None for m in discovered_metrics)
        if has_missing and long_gap_policy == "drop":
            dropped_rows += 1
            continue

        row: Dict[str, Any] = {
            "timestamp": format_utc(datetime.fromtimestamp(ep, tz=timezone.utc)),
            "unit_id": metadata.get("unit_id", "side_a"),
        }
        for m in discovered_metrics:
            val = sensor_grid[m][i]
            row[m] = "" if val is None else f"{val:.6f}"
        for act in discovered_actuators:
            row[f"actuator_{act}"] = actuator_grid[act][i]
        clean_rows.append(row)

    split_cfg = cfg["split"]
    train_ratio = float(split_cfg["train_ratio"])
    val_ratio = float(split_cfg["val_ratio"])
    test_ratio = float(split_cfg["test_ratio"])
    if not math.isclose(train_ratio + val_ratio + test_ratio, 1.0, rel_tol=1e-5):
        raise ValueError("Split ratios (train_ratio + val_ratio + test_ratio) must sum to 1.0")

    n_clean = len(clean_rows)
    n_train = int(n_clean * train_ratio)
    n_val = int(n_clean * val_ratio)
    splits = {
        "train": clean_rows[:n_train],
        "val": clean_rows[n_train : n_train + n_val],
        "test": clean_rows[n_train + n_val :],
    }

    output_dir.mkdir(parents=True, exist_ok=True)
    fieldnames = (
        ["timestamp", "unit_id"]
        + discovered_metrics
        + [f"actuator_{a}" for a in discovered_actuators]
    )

    def write_csv(path: Path, rows: List[Dict[str, Any]]) -> None:
        with path.open("w", encoding="utf-8", newline="\n") as f:
            writer = csv.DictWriter(f, fieldnames=fieldnames, lineterminator="\n")
            writer.writeheader()
            writer.writerows(rows)

    write_csv(output_dir / "full_aligned.csv", clean_rows)
    for split_name, split_rows in splits.items():
        write_csv(output_dir / f"{split_name}.csv", split_rows)

    def split_time_range(rows: List[Dict[str, Any]]) -> Dict[str, Any]:
        if not rows:
            return {"start_utc": None, "end_utc": None, "rows": 0}
        return {
            "start_utc": rows[0]["timestamp"],
            "end_utc": rows[-1]["timestamp"],
            "rows": len(rows),
        }

    per_variable_summary: Dict[str, Any] = {}
    for m in discovered_metrics:
        miss_pct = (missing_before_fill[m] / n_steps * 100.0) if n_steps > 0 else 0.0
        per_variable_summary[m] = {
            "raw_readings": raw_counts[m],
            "invalid_excluded": invalid_counts[m],
            "missing_grid_steps_before_fill": missing_before_fill[m],
            "missing_pct_before_fill": round(miss_pct, 3),
            "interpolated_steps": interpolated_steps[m],
            "remaining_missing_after_fill": missing_after_fill[m],
        }

    summary = {
        "source": metadata.get("source", "unknown"),
        "unit_id": metadata.get("unit_id", "unknown"),
        "sampling_interval_s": interval_s,
        "time_range": {
            "start_utc": clean_rows[0]["timestamp"] if clean_rows else None,
            "end_utc": clean_rows[-1]["timestamp"] if clean_rows else None,
            "total_grid_steps": n_steps,
        },
        "row_counts": {
            "total_grid_steps": n_steps,
            "clean_rows": n_clean,
            "dropped_rows": dropped_rows,
            "train": len(splits["train"]),
            "val": len(splits["val"]),
            "test": len(splits["test"]),
        },
        "splits": {name: split_time_range(rows) for name, rows in splits.items()},
        "gap_handling_strategy": {
            "strategy_name": gap_cfg.get("strategy_name"),
            "max_interp_gap_steps": max_interp_steps,
            "long_gap_policy": long_gap_policy,
        },
        "missing_and_invalid_per_variable": per_variable_summary,
        "actuator_columns": [f"actuator_{a}" for a in discovered_actuators],
    }

    with (output_dir / "summary.json").open("w", encoding="utf-8") as f:
        json.dump(summary, f, indent=2)
        f.write("\n")

    return summary


def main() -> None:
    parser = argparse.ArgumentParser(description="Build training-ready dataset from US-15 logs.")
    parser.add_argument("--config", default="ai-model/configs/dataset_pipeline.yaml", help="Path to YAML config")
    parser.add_argument("--input", default=None, help="Input directory containing sensors.csv and actuators.csv")
    parser.add_argument("--output", default=None, help="Output directory for aligned dataset and summary")
    parser.add_argument("--interval", type=int, default=None, help="Override resampling interval in seconds")
    args = parser.parse_args()

    with Path(args.config).open("r", encoding="utf-8") as f:
        cfg = yaml.safe_load(f)

    if args.interval is not None:
        cfg["pipeline"]["sampling_interval_s"] = args.interval

    input_dir = Path(args.input or cfg["io"]["default_input_dir"])
    output_dir = Path(args.output or cfg["io"]["default_output_dir"])

    summary = build_training_dataset(input_dir, output_dir, cfg)
    print(f"Dataset built successfully in: {output_dir}")
    print(f"Source: {summary['source']} | Clean rows: {summary['row_counts']['clean_rows']} "
          f"(train={summary['row_counts']['train']}, val={summary['row_counts']['val']}, test={summary['row_counts']['test']})")


if __name__ == "__main__":
    main()
