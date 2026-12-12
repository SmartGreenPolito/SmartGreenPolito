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