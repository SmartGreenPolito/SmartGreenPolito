from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict

import numpy as np
from scipy.integrate import solve_ivp


@dataclass
class GreenhouseState:
    air_temperature_c: float
    relative_humidity_pct: float
    co2_concentration_ppm: float
    soil_temperature_c: float
    soil_moisture_pct: float

    def to_array(self) -> np.ndarray:
        return np.array(
            [
                self.air_temperature_c,
                self.relative_humidity_pct,
                self.co2_concentration_ppm,
                self.soil_temperature_c,
                self.soil_moisture_pct,
            ],
            dtype=float,
        )

    @classmethod
    def from_array(cls, arr: np.ndarray) -> "GreenhouseState":
        return cls(
            air_temperature_c=float(arr[0]),
            relative_humidity_pct=float(np.clip(arr[1], 0.0, 100.0)),
            co2_concentration_ppm=float(max(150.0, arr[2])),
            soil_temperature_c=float(arr[3]),
            soil_moisture_pct=float(np.clip(arr[4], 0.0, 100.0)),
        )


class GreenLightModel:
    """Deterministic lumped-parameter greenhouse climate model (GreenLight-inspired)."""

    def __init__(self, config: Dict[str, Any]) -> None:
        self.cfg = config
        self.geom = config["geometry"]
        self.therm = config["thermal_properties"]
        self.bio = config["moisture_and_co2"]
        self.act = config["actuators"]

    def _derivatives(
        self,
        _t: float,
        y: np.ndarray,
        weather: Dict[str, float],
        actuators: Dict[str, int],
    ) -> np.ndarray:
        t_air, rh_air, co2, t_soil, theta_soil = y

        u_fan = 1.0 if (actuators.get("fan", 0) and self.act["fan"]["installed"]) else 0.0
        u_heater = 1.0 if (actuators.get("heater", 0) and self.act["heater"]["installed"]) else 0.0
        u_irrig = 1.0 if (actuators.get("irrigation", 0) and self.act["irrigation"]["installed"]) else 0.0
        u_light = 1.0 if (actuators.get("grow_light", 0) and self.act["grow_light"]["installed"]) else 0.0

        t_ext = weather["ext_temperature_c"]
        rh_ext = weather["ext_humidity_pct"]
        solar = weather["solar_radiation_wm2"]
        co2_ext = weather.get("ext_co2_ppm", self.bio["ambient_co2_ppm"])

        area_floor = self.geom["floor_area_m2"]
        volume = self.geom["volume_m3"]
        area_cover = self.geom["cover_area_m2"]
        soil_depth = self.geom["soil_depth_m"]

        # 1. Bilancio termico aria [°C/s]
        q_cover = self.therm["cover_u_value_w_m2k"] * area_cover * (t_ext - t_air)

        ach_fan = u_fan * (self.act["fan"]["max_airflow_m3_h"] / volume)
        total_ach = self.therm["infiltration_ach"] + ach_fan
        air_exchange_rate_s = total_ach / 3600.0

        q_vent = self.therm["air_heat_capacity_j_m3k"] * volume * air_exchange_rate_s * (t_ext - t_air)
        q_solar = self.therm["cover_transmittance"] * area_floor * solar
        q_light = u_light * self.act["grow_light"]["electrical_power_w"] * self.act["grow_light"]["heat_fraction"]
        q_heater = u_heater * self.act["heater"]["max_power_w"]
        q_soil_conv = self.therm["air_soil_exchange_w_m2k"] * area_floor * (t_soil - t_air)

        dt_air = (q_cover + q_vent + q_solar + q_light + q_heater + q_soil_conv) / (
            self.therm["air_heat_capacity_j_m3k"] * volume
        )

        # 2. Bilancio umidità relativa aria [%/s]
        et_gain = (
            self.bio["evapotranspiration_coeff"]
            * max(0.0, 100.0 - rh_air)
            * (1.0 + 0.005 * solar + 0.4 * u_light)
            * 20.0
        )
        vent_rh = air_exchange_rate_s * (rh_ext - rh_air)
        temp_coupling = -0.3 * dt_air
        drh_air = et_gain + vent_rh + temp_coupling

        # 3. Bilancio concentrazione CO2 [ppm/s]
        par_wm2 = (
            u_light * self.act["grow_light"]["electrical_power_w"] * self.act["grow_light"]["par_efficiency"] / area_floor
        )
        photosynthesis = self.bio["co2_uptake_coeff"] * (0.2 * par_wm2 + 0.1 * solar) * max(0.0, co2 - 150.0)
        vent_co2 = air_exchange_rate_s * (co2_ext - co2)
        dco2 = vent_co2 - photosynthesis

        # 4. Bilancio termico terreno [°C/s]
        soil_heat_cap_total = self.therm["soil_heat_capacity_j_m3k"] * area_floor * soil_depth
        dt_soil = -q_soil_conv / soil_heat_cap_total

        # 5. Bilancio umidità substrato [%/s]
        soil_volume_liters = area_floor * soil_depth * 1000.0
        irrig_flow_l_s = u_irrig * (self.act["irrigation"]["flow_rate_l_min"] / 60.0)
        irrig_gain = (irrig_flow_l_s / soil_volume_liters) * 100.0
        drying_loss = 1.0e-6 * max(0.0, theta_soil - 10.0) * (1.0 + 0.03 * max(0.0, t_air))
        dtheta_soil = irrig_gain - drying_loss

        return np.array([dt_air, drh_air, dco2, dt_soil, dtheta_soil], dtype=float)

    def step(
        self,
        state: GreenhouseState,
        weather: Dict[str, float],
        actuators: Dict[str, int],
        dt_seconds: int = 600,
    ) -> GreenhouseState:
        sol = solve_ivp(
            fun=self._derivatives,
            t_span=(0.0, float(dt_seconds)),
            y0=state.to_array(),
            args=(weather, actuators),
            method="RK45",
            rtol=1e-6,
            atol=1e-8,
        )
        if not sol.success:
            raise RuntimeError(f"ODE solver failed: {sol.message}")
        return GreenhouseState.from_array(sol.y[:, -1])