# ML & Climate Model Data Requirements (US-15)

| Field | Value |
| :--- | :--- |
| **GitHub Issue** | `SmartGreenPolito/SmartGreenPolito#25` |
| **Epic** | Epic 7 — ML Data Pipeline |
| **Owner** | Team 5 (AI: ML Data Pipeline and Climate Model) |
| **Reviewers** | Team 2 (US-07), Team 3 (US-06 / US-08 / US-09), Team 4 (US-12) |
| **Target Path** | `ai-model/data-requirements.md` |
| **Status** | Draft for Cross-Team Review |

---

## 1. General Rules, Scope & Timestamps

* **Scope (Single Autonomous Unit):** Although the physical greenhouse has two sides, each side operates **autonomously** with its own sensors and actuators. Therefore, this specification defines the schema for a **single autonomous greenhouse unit**. Export filenames or metadata should include a `unit_id` (e.g., `side_a`, `side_b`) so datasets from the two sides are never mixed.
* **Time Reference:** All timestamps (`timestamp`) **must be in UTC**, formatted according to ISO 8601 (`YYYY-MM-DDTHH:MM:SSZ`, e.g., `2026-12-07T17:00:00Z`). Local timezones (CET/CEST) are not allowed in stored records or exports.
* **Upstream Schema Alignment:** Field names and types below are designed to match the sensor measurement record (**US-06**) and actuator event record (**US-12**). Any discrepancy or missing field must be agreed with Team 2, Team 3, and Team 4 before Phase 1 data collection.

---

## 2. Internal Greenhouse Variables (Sensors — US-06)

All internal sensors are sampled with a **target sampling interval of `600 s` (10 minutes)** (maximum `600 s` between readings), matching the hardware acquisition rate.

| Variable | Field Name (`metric`) | Display Unit | Export `unit` String | Sampling Interval | Notes / Expected Range |
| :--- | :--- | :--- | :--- | :--- | :--- |
| Air Temperature | `air_temperature` | °C | `C` | `600 s` (10 min) | Internal greenhouse air temperature. Plausible range: `-10` to `60 °C` |
| Air Relative Humidity | `relative_humidity` | % | `%` | `600 s` (10 min) | Valid range: `0–100%` |
| CO₂ Concentration | `co2_concentration` | ppm | `ppm` | `600 s` (10 min) | Internal air CO₂ concentration. Plausible range: `300–5000 ppm` |
| Soil Temperature | `soil_temperature` | °C | `C` | `600 s` (10 min) | Substrate/soil temperature. Plausible range: `-5` to `50 °C` |
| Soil Moisture | `soil_moisture` | % | `%` | `600 s` (10 min) | Valid range: `0–100%` |

---

## 3. Actuator State Variables (Actuators — US-12)

The climate model requires the state of each actuator over time. Events should be logged **on every state change** (with an optional periodic heartbeat).

| Actuator | Field Name (`actuator_id`) | Allowed Values (`state`) | Type | Hardware Status | Notes |
| :--- | :--- | :--- | :--- | :--- | :--- |
| Ventilation Fan | `fan` | `0` / `1` (or `0.0–1.0` if PWM) | Boolean / Ratio | Installed | `0` = OFF, `1` = ON |
| Heater | `heater` | `0` / `1` (or `0.0–1.0`) | Boolean / Ratio | **Planned (not yet mounted)** | Hardware predisposed; treat as `0` (OFF) until installed |
| Irrigation / Pump | `irrigation` *(or `pump`)* | `0` / `1` (or flow `L/min`) | Boolean / Float | Installed | Confirm final field name with Team 4 (US-12) |
| Grow Light | `grow_light` | `0` / `1` (or `0.0–1.0` if dimmed) | Boolean / Ratio | Installed | `0` = OFF, `1` = ON |

> **Note for Team 4 (US-12):** If actuators only support binary ON/OFF in Phase 1, integer values `0` and `1` are sufficient. The downstream dataset builder (**US-17**) will forward-fill the last known state onto the common time grid.

---

## 4. External Inputs for the Climate Model (No Cloud Dependencies)

The GreenLight climate model (**US-16**) requires external boundary conditions (at least **outdoor/ambient temperature** and **solar radiation**) to simulate heat transfer and energy balance.

At the moment:
1. **No external sensors are currently installed** on the greenhouse.
2. **The final placement of the greenhouse (outdoor vs. indoor) is still pending confirmation** from the electronics/hardware team.

To keep the pipeline (**US-16**, **US-17**) consistent without cloud dependencies, the **same schema fields** are preserved (`ext_temperature`, `solar_radiation`, plus optional `ext_humidity` and `wind_speed` at `600 s` intervals), while their acquisition differs across the two theoretical scenarios below.

### Scenario A — Greenhouse Placed Outdoors (`environment = outdoor`)

| External Variable | Field Name | Export `unit` String | Sampling Interval | Proposed Local Acquisition (No Cloud) |
| :--- | :--- | :--- | :--- | :--- |
| Outdoor Temperature | `ext_temperature` | `C` | `600 s` (10 min) | **Preferred:** dedicated local weatherproof external sensor shielded from direct sun.<br>**Fallback (no sensor):** local offline historical weather CSV (e.g., TMY/EPW for Torino) stored on disk. |
| Global Solar Radiation | `solar_radiation` | `W/m2` | `600 s` (10 min) | **Preferred:** local pyranometer / photodiode sensor mounted outside.<br>**Fallback (no sensor):** local offline historical solar radiation profile (CSV) for simulations. |
| Outdoor Humidity *(opt.)* | `ext_humidity` | `%` | `600 s` (10 min) | Local external sensor if available; otherwise offline historical CSV or documented default. |
| Wind Speed *(opt.)* | `wind_speed` | `m/s` | `600 s` (10 min) | Local anemometer if available; otherwise constant conservative default (e.g., `1.5 m/s`). |

### Scenario B — Greenhouse Placed Indoors (`environment = indoor`)

If the greenhouse is located inside a room, laboratory, or closed facility, there is no real outdoor weather acting on it; the boundary condition is the **surrounding room environment**.

| External Variable | Field Name | Export `unit` String | Sampling Interval | Proposed Local Acquisition (No Cloud) |
| :--- | :--- | :--- | :--- | :--- |
| Ambient Room Temperature | `ext_temperature` | `C` | `600 s` (10 min) | **Preferred:** dedicated local ambient sensor placed outside the greenhouse inside the room.<br>**Fallback (no sensor):** documented constant room temperature (e.g., `20.0 °C`) or synthetic local daily profile. |
| External Solar Radiation | `solar_radiation` | `W/m2` | `600 s` (10 min) | Set to **`0 W/m2`** (assuming no direct sunlight reaches the greenhouse). Internal lighting contribution is driven by `grow_light`. For theoretical offline tests, a synthetic local profile can be used. |
| Ambient Room Humidity *(opt.)* | `ext_humidity` | `%` | `600 s` (10 min) | Local room sensor if available; otherwise documented constant default (e.g., `50%`). |
| Wind Speed *(opt.)* | `wind_speed` | `m/s` | `600 s` (10 min) | Set to **`0 m/s`** (no outdoor wind). |

> **Configuration Metadata:** Each dataset export or simulation run should record `environment: "outdoor" | "indoor"` in its metadata/config so that runs are never mixed up during evaluation (**US-18**) or calibration (**US-19**).

---

## 5. Invalid & Missing Data Handling (US-07)

To avoid corrupting model training, evaluation, or calibration:

* **Explicit Quality Flag:** Every sensor measurement record must include a boolean flag `is_valid` (or an agreed enum `quality_flag` such as `VALID`, `OUT_OF_RANGE`, `SENSOR_ERROR`, `MISSING`) aligned with **US-07**.
* **Missing / Failed Reads:** If a sensor fails to respond, either store `value` as empty/`null` with `is_valid: false`, or omit the row so that the gap can be detected via timestamp delta (`> 2 * 600 s`, i.e., `> 20 min`).
* **No Zero Imputation:** A failed or missing reading must **never** be replaced with `0` (e.g., `0 °C` or `0 ppm`).

---

## 6. Data Access Method & File Format (US-08 / US-09)

* **Access Method:**
  * **Batch Retrieval (Training / Calibration):** Local CLI export script or local HTTP `GET` endpoint (**US-09** — *Retrieve All Greenhouse Data*) filtered by `[start_utc, end_utc]`.
  * **Latest / Single Query (Future Live Use):** Local endpoint (**US-08**).
* **File Format:**
  * **CSV** (UTF-8, comma-separated, header row) or **Parquet** for batch exports.
  * **JSON** for local REST API responses.
* **Stream Separation:** Sensor readings (`sensors.csv`) and actuator events (`actuators.csv`) are exported as two separate streams (periodic vs. event-driven) and merged onto a common time grid in **US-17**.

### Example: `sensors.csv` (10-minute sampling, UTC)

```csv
timestamp,metric,value,unit,is_valid
2026-12-07T17:00:00Z,air_temperature,21.4,C,true
2026-12-07T17:00:00Z,relative_humidity,64.2,%,true
2026-12-07T17:00:00Z,co2_concentration,485.0,ppm,true
2026-12-07T17:00:00Z,soil_temperature,19.1,C,true
2026-12-07T17:00:00Z,soil_moisture,52.0,%,true
2026-12-07T17:10:00Z,air_temperature,,C,false
2026-12-07T17:10:00Z,relative_humidity,64.5,%,true
2026-12-07T17:10:00Z,co2_concentration,490.0,ppm,true
2026-12-07T17:10:00Z,soil_temperature,19.1,C,true
2026-12-07T17:10:00Z,soil_moisture,51.8,%,true
```

### Example: `actuators.csv` (event-driven, UTC)

```csv
timestamp,actuator_id,state
2026-12-07T17:00:00Z,fan,0
2026-12-07T17:00:00Z,heater,0
2026-12-07T17:00:00Z,grow_light,1
2026-12-07T17:14:22Z,irrigation,1
```

---

## 7. Open Questions for Reviewers

* **Team 2 (US-07):** Do you use a boolean `is_valid` flag or an enum `quality_flag` for invalid/missing readings?
* **Team 3 (US-06 / US-08 / US-09):** Do the `metric` and `unit` strings above match your stored sensor schema? Can US-09 export directly to CSV or JSON?
* **Team 4 (US-12):** Should the pump actuator be named `irrigation` or `pump`? Are states strictly binary (`0`/`1`) in Phase 1?
* **Hardware / Electronics:**
  * Confirm whether the greenhouse placement is **outdoor** or **indoor**, and whether external/ambient sensors (including a calibrated irradiance sensor in `W/m2`, if outdoor) will be added.
  * Share model numbers or rated specs (`grow_light` wattage, `fan` maximum airflow in `m³/h`, and planned `heater` wattage) so the GreenLight physics model can be parameterized.
  * Confirm whether `soil_moisture` (`0–100%`) is calibrated Volumetric Water Content (VWC) or a raw ADC percentage, and whether the controller uses a battery-backed RTC / local NTP to maintain UTC timestamps offline.