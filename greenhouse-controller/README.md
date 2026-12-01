# Greenhouse Controller

Python service responsible for managing greenhouse hardware configurations, sensor/actuator registries, and control rules.

## Configuration Storage

- Runtime configuration is stored in `greenhouse-controller/config/greenhouses.json` (git-ignored).
- A starter template is tracked at `greenhouse-controller/config/greenhouses.example.json`.
- `GreenhouseConfigManager` assumes single-process ownership (one manager instance per file) and persists changes atomically using temporary files and `os.replace()`.

## Usage

```python
from pathlib import Path
from src.config.manager import GreenhouseConfigManager

manager = GreenhouseConfigManager(Path("config/greenhouses.json"))
gh = manager.create_greenhouse("GH-01", name="Main Unit")