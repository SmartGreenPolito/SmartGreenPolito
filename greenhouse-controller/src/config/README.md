# Greenhouse & Hardware Configuration (`src/config` — Team 1)

Implements persistent configuration and lookup for greenhouse units and attached hardware components:
- **US-01 (`SG2-9`)**: Configure a Greenhouse (`Greenhouse`, `GreenhouseConfigManager`)
- **US-02 (`SG2-2`)**: Configure a Sensor (`Sensor`, CRUD & validation in `GreenhouseConfigManager`)

---

## Architecture & Design

```text
greenhouse-controller/
├── src/
│   └── config/
│       ├── __init__.py    # Public exports (Greenhouse, Sensor, GreenhouseConfigManager)
│       ├── models.py      # Validated domain dataclasses & JSON serialization
│       ├── manager.py     # Atomic JSON persistence, uniqueness checks & rollback
│       └── README.md
└── tests/
    ├── test_greenhouse_config.py
    └── test_sensor_config.py
