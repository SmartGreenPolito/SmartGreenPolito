# GreenLight Climate Simulation Model (`ai-model`)

Local, deterministic climate simulator for a single autonomous greenhouse unit (`unit_id`), aligned with the **US-15** data contract (`600 s` intervals, UTC timestamps, offline local inputs).

## Requirements

- Python 3.9+
- Local virtual environment (`.venv`)

## Setup

From the repository root:

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install --upgrade pip
pip install -r ai-model/requirements.txt
---

## US-17 — Training-Ready Dataset Pipeline

`ai-model/src/build_dataset.py` turns any **US-15** compliant directory (`sensors.csv`, `actuators.csv`, optional `metadata.json` — whether `source: "simulated"` from US-16 or `source: "real"`) into a clean, time-aligned dataset split chronologically with zero overlap.

### Run the Pipeline

```bash
python ai-model/src/build_dataset.py \
  --input ai-model/runs/latest/side_a_outdoor \
  --output ai-model/datasets/side_a_outdoor
```

### Data Cleaning & Gap-Handling Strategy
1. **Physical Validation**: Non-numeric, `NaN`/`Inf`, and out-of-bounds sensor readings (configured under `validation_bounds` in `ai-model/configs/dataset_pipeline.yaml`) are excluded prior to resampling.
2. **Time-Grid Alignment & Actuator Join**: Valid sensor readings are aggregated (bin mean) onto a uniform UTC grid (`sampling_interval_s`). Each actuator state is projected onto every grid step using **last-known-state** carry-forward (`0` before the first recorded event).
3. **Bounded Interpolation + Drop**: Internal sensor gaps up to `max_interp_gap_steps` (default: `3` steps = 30 min) are linearly interpolated; rows still containing missing values across longer outages are dropped (`long_gap_policy: "drop"`).
4. **Chronological Split & Summary**: Data is partitioned strictly by time (`70% train / 15% val / 15% test`) into `train.csv`, `val.csv`, `test.csv`, `full_aligned.csv`, and `summary.json`.
