"""Read Home Assistant inputs and resolve entity and device area assignments."""

import re
from collections import Counter
from dataclasses import dataclass

from homeassistant.const import ATTR_DEVICE_CLASS, ATTR_UNIT_OF_MEASUREMENT
from homeassistant.core import HomeAssistant
from homeassistant.helpers import area_registry as ar
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.util.dt import utcnow
from homeassistant.util import slugify

from .const import (
    BACKUP,
    BACKUP_METER_ROLES,
    BATTERIES,
    BATTERY_ROLES,
    BINDINGS,
    ENERGY_ROLES,
    FRESHNESS_DEFAULTS,
    PELLET_ROLES,
    PHASE_LIMITS,
    PHASE_METER_MAX_AGE,
    PHASE_METER_ROLES,
    PHASES,
    PRIMARY,
    RELAY,
    ROLES,
    SETTINGS,
    Role,
)
from .energy import QUARTER, battery_schedule, energy_snapshot, quarter_start_at_or_after
from .forecast_sources import entsoe_prices, tariff_binding
from .grid_meter import GridMeterFailover
from .model import active_temperature, numeric_value
from .shadow_plan import Battery, QuarterInput, forecast, phase_power
from .pellet import Pellet, stock_kg
from .thermal import HORIZON_QUARTERS, ThermalScenario

_INDOOR = {"indoor", "room", "living", "bedroom", "kitchen", "hall", "ambient", "lounge"}
_EQUIPMENT = {
    "battery", "batterij", "boiler", "water", "coolant", "flow", "return", "inlet",
    "outlet", "cpu", "device", "equipment", "inverter", "compressor", "tank", "outdoor",
    "outside", "buiten", "heatsink", "pellet", "bms",
}
_SOURCE_HINTS = {
    "grid_meter": ({"grid", "net", "p1", "slimmelezer"}, set()),
    "import_price": ({"import", "buy", "electricity", "energy", "tibber"}, {"export", "sell", "feed"}),
    "export_price": ({"export", "sell", "feed", "feedin", "teruglevering"}, {"import", "buy"}),
    "pv_power": ({"solar", "pv", "enphase"}, {"forecast", "predicted"}),
    "solar_forecast": ({"solar", "pv"}, set()),
}
_TARIFF_WORDS = {"price", "tariff", "rate", "prijs", "tarief", "cost"}


def input_bindings(profile: dict):
    """Yield role keys, display labels, bindings and the owning battery index."""
    bindings = profile.get(BINDINGS, {})
    for key, role in ROLES.items():
        if role.multiple:
            configured = bindings.get(key, [])
            for index, binding in enumerate(configured or [None], 1):
                label = f"{role.label} {index}" if configured else role.label
                yield key, label, role, binding, None
        else:
            yield key, role.label, role, bindings.get(key), None
    for index, battery in enumerate(profile.get(BATTERIES, []), 1):
        for key, role in BATTERY_ROLES.items():
            yield key, f"Battery {index} · {role.label}", role, battery[BINDINGS].get(key), index


@dataclass(frozen=True)
class Candidate:
    """A state or registry entity available for selection."""

    entity_id: str
    name: str
    area: str | None
    device_class: str | None
    disabled: bool

    @property
    def words(self) -> set[str]:
        """Return words used to rank suggestions."""
        return set(re.findall(r"[^\W_]+", f"{self.entity_id} {self.name}".lower()))


class Inputs:
    """Resolve configured input identities and take a read-only snapshot."""

    def __init__(self, hass: HomeAssistant) -> None:
        self.hass = hass
        self._meter_failover = GridMeterFailover()
        self.entities = er.async_get(hass)
        self.devices = dr.async_get(hass)
        self.areas = ar.async_get(hass)

    def effective_area(self, entry: er.RegistryEntry | None) -> str | None:
        if entry is None:
            return None
        if entry.area_id:
            return entry.area_id
        device = self.devices.async_get(entry.device_id) if entry.device_id else None
        return device.area_id if device else None

    def area_name(self, area_id: str | None) -> str:
        area = self.areas.async_get_area(area_id) if area_id else None
        return area.name if area else area_id or "Unassigned"

    def battery_names(self, batteries: list[dict]) -> list[str]:
        """Use the source device's name, disambiguating names that yield the same ID."""
        names = []
        for battery in batteries:
            bindings = battery[BINDINGS]
            source = self.entity_id(bindings["battery_power"])
            entries = (self.entities.async_get(self.entity_id(binding)) for binding in bindings.values())
            device = next((device for entry in entries if entry and entry.device_id
                           if (device := self.devices.async_get(entry.device_id))), None)
            candidate = self.candidate(source)
            name = (device.name_by_user or device.name) if device else None
            names.append(name or (candidate.name if candidate else source))
        counts = Counter(slugify(name) for name in names)
        used = set()
        unique = []
        for index, name in enumerate(names, 1):
            candidate = f"LAHEMS {name}"
            if counts[slugify(name)] > 1 or slugify(candidate) in used:
                candidate = f"{candidate} · {index}"
            while slugify(candidate) in used:
                candidate += f" · {index}"
            used.add(slugify(candidate))
            unique.append(candidate)
        return unique

    def candidate(self, entity_id: str) -> Candidate | None:
        entry = self.entities.async_get(entity_id)
        state = self.hass.states.get(entity_id)
        if entry is None and state is None:
            return None
        if not state or not state.attributes.get(ATTR_DEVICE_CLASS):
            device_class = (entry.device_class or entry.original_device_class) if entry else None
        else:
            device_class = state.attributes[ATTR_DEVICE_CLASS]
        return Candidate(
            entity_id,
            state.name if state else entry.name or entry.original_name or entity_id,
            self.effective_area(entry),
            device_class,
            bool(entry and entry.disabled_by),
        )

    def candidates(self, role: Role) -> list[Candidate]:
        domains = (role.domain,) if isinstance(role.domain, str) else role.domain
        entity_ids = set(self.hass.states.async_entity_ids(domains))
        entity_ids.update(
            entity_id for entity_id in self.entities.entities
            if entity_id.partition(".")[0] in domains
        )
        return [
            candidate for entity_id in sorted(entity_ids)
            if (candidate := self.candidate(entity_id))
            and not candidate.disabled
            and matches_role(candidate, role)
        ]

    def indoor_suggestions(self, area_id: str) -> list[Candidate]:
        """Rank room sensors first while keeping other temperature sensors selectable."""
        def rank(candidate: Candidate) -> tuple:
            words = candidate.words
            state = self.hass.states.get(candidate.entity_id)
            unavailable = state is None or numeric_value(state.state) is None
            return bool(words & _EQUIPMENT), unavailable, not bool(words & _INDOOR), candidate.entity_id

        return sorted(
            (candidate for candidate in self.candidates(ROLES[PRIMARY]) if candidate.area == area_id),
            key=rank,
        )

    def energy_suggestions(self) -> dict:
        """Offer conservative name and device-class matches for resident confirmation."""
        suggestions = {}
        for key, (wanted, unwanted) in _SOURCE_HINTS.items():
            role = ENERGY_ROLES[key]
            matches = []
            for candidate in self.candidates(role):
                words = candidate.words
                if not words & wanted or words & unwanted:
                    continue
                if key.endswith("_price") and not words & _TARIFF_WORDS:
                    continue
                if key == "solar_forecast" and not words & {"forecast", "predicted"}:
                    continue
                if key == "grid_meter" and words & (_TARIFF_WORDS | {"export", "solar", "pv"}):
                    continue
                matches.append(candidate.entity_id)
            if role.multiple and matches:
                suggestions[key] = matches
            elif len(matches) == 1:
                suggestions[key] = matches[0]
        if suggestions.get("import_price") == suggestions.get("export_price"):
            suggestions.pop("export_price", None)
        return suggestions

    def bind(self, entity_id: str, previous: dict | None = None) -> dict:
        """Capture the registry identity and current area."""
        candidate = self.candidate(entity_id)
        entry = self.entities.async_get(entity_id)
        if previous and (not candidate or candidate.disabled):
            return previous
        return {
            "entity_id": entity_id,
            "registry_id": entry.id if entry else None,
            "area": candidate.area if candidate else None,
        }

    def entity_id(self, binding: dict) -> str:
        """Follow a registry rename while keeping the last configured entity ID."""
        registry_id = binding.get("registry_id")
        entry = self.entities.entities.get_entry(registry_id) if registry_id else None
        return entry.entity_id if entry else binding["entity_id"]

    def native_solar_entry(self, binding):
        """Resolve one selected Forecast.Solar sensor to a loaded config entry."""
        entity = self.entities.async_get(self.entity_id(binding))
        if entity and entity.platform == "forecast_solar" and not entity.disabled_by and (
            not binding.get("registry_id") or entity.id == binding["registry_id"]
        ):
            return entity.config_entry_id
        return None

    def reading(
        self, key: str, role: Role, binding: dict | None,
        *, max_age_minutes: float | None = None,
    ) -> dict:
        """Read one role and explain any data problem."""
        result = {
            "entity_id": None, "reading": None, "unit": None, "status": "Not configured",
            "usable": False, "area_changed": False, "entity_renamed": False,
        }
        if not binding:
            if role.required or role.report_missing:
                result["status"] = "Missing source"
            return result

        entity_id = result["entity_id"] = self.entity_id(binding)
        result["entity_renamed"] = entity_id != binding["entity_id"]
        entry = self.entities.async_get(entity_id)
        if binding.get("registry_id") and (not entry or entry.id != binding["registry_id"]):
            result["status"] = "Entity removed"
            return result
        candidate = self.candidate(entity_id)
        if not candidate:
            result["status"] = "Entity missing"
            return result
        result["entity_name"] = candidate.name
        result["area_changed"] = candidate.area != binding.get("area")
        if result["area_changed"]:
            result["previous_area"] = self.area_name(binding.get("area"))
            result["current_area"] = self.area_name(candidate.area)
        if result["entity_renamed"]:
            result["previous_entity_id"] = binding["entity_id"]
        if candidate.disabled:
            result["status"] = "Entity disabled"
            return result

        state = self.hass.states.get(entity_id)
        if max_age_minutes is not None:
            result["max_age_minutes"] = max_age_minutes
        if state is not None:
            result["last_reported"] = state.last_reported.isoformat()
        if state is None or state.state == "unavailable":
            result["status"] = "Unavailable"
            return result
        if state.state == "unknown":
            result["status"] = "Unknown"
            return result

        result["reading"] = state.state
        result["unit"] = state.attributes.get(ATTR_UNIT_OF_MEASUREMENT)
        if not matches_role(candidate, role):
            result["status"] = "Unexpected entity type"
        elif (role.numeric and numeric_value(state.state) is None) or (
            key == RELAY and state.state not in {"on", "off"}
        ):
            result["status"] = "Invalid reading"
        elif (key in PHASE_METER_ROLES or key in BACKUP_METER_ROLES or (
            key == "grid_meter" and max_age_minutes is not None
        )) and (
            result["unit"] not in ({"A", "mA"} if key.endswith("_current") else {"W", "kW"})
            or (key.endswith(("_import", "_export")) and numeric_value(state.state) < 0)
        ):
            result["status"] = "Invalid reading"
        elif max_age_minutes is not None and (
            utcnow() - state.last_reported
        ).total_seconds() >= max_age_minutes * 60:
            result["status"] = "Stale reading"
        else:
            result["status"] = (
                "Moved to a different area" if result["area_changed"]
                else "Entity renamed" if result["entity_renamed"]
                else "Available"
            )
            result["usable"] = True
            if key in {"thermostat", "pellet_room_thermostats"}:
                result["comfort_target"] = state.attributes.get("temperature")
                result["comfort_target_unit"] = state.attributes.get(
                    "temperature_unit", self.hass.config.units.temperature_unit
                )
        return result

    def snapshot(self, profile: dict) -> dict:
        """Produce role-level data status and the active indoor measurement."""
        prefs = FRESHNESS_DEFAULTS | profile.get(SETTINGS, {})
        backup_enabled = "backup_grid_meter" in profile.get(BINDINGS, {})
        readings = {
            label: self.reading(
                key, role, binding,
                max_age_minutes=prefs.get(
                    PHASE_METER_MAX_AGE if backup_enabled and key == "grid_meter" else role.freshness_setting
                ),
            )
            for key, label, role, binding, _ in input_bindings(profile)
        }
        names = self.battery_names(profile.get(BATTERIES, []))
        for index, name in enumerate(names, 1):
            for role in BATTERY_ROLES.values():
                readings[f"Battery {index} · {role.label}"]["display_name"] = f"{name} · {role.label}"
        active = active_temperature(readings[ROLES[PRIMARY].label], readings[ROLES[BACKUP].label])
        schedule = readings[ROLES["ev_schedule"].label]
        schedule_state = self.hass.states.get(schedule["entity_id"]) if schedule["usable"] else None
        pellet = None
        if prefs.get("pellet_enabled"):
            fuel = stock_kg(readings[PELLET_ROLES["pellet_stock"].label], prefs.get("pellet_hopper_capacity_kg"))
            pellet = {
                "status": "Stock unknown" if fuel is None else "Stock estimate: empty" if fuel == 0 else "Stock estimate available",
                "stock_kg": fuel,
                "rooms": {
                    label: {
                        **reading,
                        "name": candidate.name if (candidate := self.candidate(reading["entity_id"])) else reading["entity_id"],
                    } for label, reading in readings.items()
                    if label.startswith(("Pellet stove room temperature", "Pellet stove room thermostat"))
                    and reading["entity_id"]
                },
                "heat_request": readings[ROLES[RELAY].label]["reading"],
            }
        now = utcnow()
        meter = self._meter_failover.update(readings, prefs, now) if backup_enabled else None
        energy = energy_snapshot(
            readings, profile, schedule_state.attributes.get("intervals") if schedule_state else None, now, meter= meter
        )
        for battery, name in zip(energy["batteries"], names, strict=True):
            battery["name"] = name
        energy["battery_schedules"] = []
        for index, (config, battery) in enumerate(zip(profile.get(BATTERIES, []), energy["batteries"], strict=True), 1):
            source = readings[f"Battery {index} · {BATTERY_ROLES['battery_schedule'].label}"]
            entity_id = source["entity_id"]
            state = self.hass.states.get(entity_id) if entity_id and source["status"] in {
                "Available", "Unavailable", "Unknown", "Moved to a different area", "Entity renamed",
            } else None
            forecast = {"status": source["status"], "intervals": []}
            if state is not None:
                forecast = battery_schedule(state.attributes, config, now, battery["soc_percent"],
                                            prefs.get("planning_efficiency_percent", 90))
            energy["battery_schedules"].append({
                **forecast, "entity_id": entity_id, "last_reported": source.get("last_reported"),
            })
        return {
            "energy": energy,
            "roles": readings,
            "pellet_stove": pellet,
            "active_indoor_temperature": active,
            "active_indoor_source": (
                "Primary" if active is readings[ROLES[PRIMARY].label]
                else "Backup" if active else None
            ),
        }

    def demand_history_sources(self, profile, snapshot):
        """Use the same flow directions as the live household power balance."""
        bindings = profile.get(BINDINGS, {})
        settings = profile.get(SETTINGS, {})
        roles = snapshot["roles"]

        def source(reading):
            if reading["status"] not in {"Entity removed", "Entity missing", "Entity disabled", "Unexpected entity type"}:
                return reading["entity_id"]
            return None

        household = []
        if "demand_forecast" not in bindings:
            household.append((source(roles[ROLES["grid_meter"].label]), -1 if settings.get("grid_positive_export") else 1, False))
            for label, reading in roles.items():
                if label.startswith(ROLES["pv_power"].label + " "):
                    household.append((source(reading), 1, True))
            for index, battery in enumerate(profile.get(BATTERIES, []), 1):
                battery_power = roles[f"Battery {index} · {BATTERY_ROLES['battery_power'].label}"]
                household.append((source(battery_power), 1 if battery.get("power_sign") == "positive_discharge" else -1, False))
            if any(key in bindings for key in ("ev_power", "ev_connected", "ev_schedule")):
                household.append((source(roles[ROLES["ev_power"].label]), 1 if settings.get("ev_positive_discharge") else -1, False))
            source_ids = {row[0] for row in household}
            if (
                len(source_ids) != len(household) or None in source_ids
                or ("solar_forecast" in bindings and not bindings.get("pv_power"))
            ):
                household.clear()
        heat_pump = (
            source(roles[ROLES["heat_pump_power"].label])
            if "heat_pump_demand_forecast" not in bindings else None
        )
        return tuple(household), heat_pump

    def planning_inputs(
        self, profile, snapshot, now, currency, thermal_context=None, native_solar=None,
        *, household_history=None, heat_pump_history=None, weather_forecast=None,
    ):
        """Build an immutable comparison request from current Home Assistant states."""
        bindings = profile.get(BINDINGS, {})
        def read(binding, field, *, tariff=False, nonnegative=False):
            entity_id = self.entity_id(binding)
            entry = self.entities.async_get(entity_id)
            if binding.get("registry_id") and (not entry or entry.id != binding["registry_id"]):
                return {}
            candidate = self.candidate(entity_id)
            state = self.hass.states.get(entity_id)
            if not state or not candidate or candidate.disabled or state.state in {"unknown", "unavailable"}:
                return {}
            if tariff:
                units = {f"{currency}/kWh"} | ({"€/kWh"} if currency == "EUR" else set())
                if state.attributes.get(ATTR_UNIT_OF_MEASUREMENT) not in units:
                    return {}
                if "intervals" not in state.attributes and entry and entry.platform == "entsoe":
                    return entsoe_prices(state.attributes)
            return forecast(state.attributes.get("intervals"), field, nonnegative=nonnegative)

        demand_binding = bindings.get("demand_forecast")
        demand = read(demand_binding, "power_w", nonnegative=True) if demand_binding else household_history or {}
        start = quarter_start_at_or_after(now)
        if not demand_binding and start not in demand:
            if "recorder" not in self.hass.config.components:
                return "Waiting for forecasts", "Enable Home Assistant Recorder or select a household demand forecast.", None
            if not self.demand_history_sources(profile, snapshot)[0]:
                return (
                    "Waiting for power meters",
                    "Choose a grid power meter and the power meters for any configured PV, EV and home batteries, "
                    "or select a household demand forecast.",
                    None,
                )
            return (
                "Learning household demand",
                "LAHEMS2 learns from the past 7 days in Recorder. The energy plan starts when the next quarter "
                "has data from 2 comparable days. Weekdays and weekends are learned separately.",
                None,
            )
        heat_pump_binding = bindings.get("heat_pump_demand_forecast")
        heat_pump = read(heat_pump_binding, "power_w", nonnegative=True) if heat_pump_binding else heat_pump_history or {}
        tariffs = []
        for key in ("import", "export"):
            binding = tariff_binding(bindings, key)
            tariffs.append(read(binding, "price_per_kwh", tariff=True) if binding else {})
        solar_sources = bindings.get("solar_forecast", [])
        if bindings.get("pv_power") and not solar_sources:
            return "Waiting for forecasts", "Select a PV forecast for the configured solar production.", None
        native_entries = set()
        solar = []
        for binding in solar_sources:
            if entry_id := self.native_solar_entry(binding):
                native_entries.add(entry_id)
            else:
                solar.append(read(binding, "power_w", nonnegative=True))
        for entry_id in sorted(native_entries):
            if not (series := (native_solar or {}).get(entry_id)):
                return "Waiting for forecasts", "Waiting for the selected Forecast.Solar series in Home Assistant.", None
            solar.append(series)

        energy = snapshot["energy"]
        settings = profile.get(SETTINGS, {})
        stove = snapshot["pellet_stove"]
        pellet = (
            Pellet.from_settings(stove["stock_kg"], settings)
            if stove and settings.get("pellet_serves_forecast_load")
            and any(reading["usable"] for reading in stove["rooms"].values())
            else None
        )
        batteries = tuple(Battery.from_readings(battery) for battery in energy["batteries"])
        if None in batteries:
            return "Waiting for battery inputs", "Stationary batteries need confirmed limits and a usable charge level at or above reserve.", None
        has_ev = any(key in bindings for key in ("ev_power", "ev_connected", "ev_schedule"))
        if has_ev and energy["ev_connected"] is None:
            return "Waiting for EV connection", "The EV connection sensor needs to be available for planning.", None
        needs_ev = has_ev and energy["ev_connected"] is True
        ev = forecast(energy["external_ev_schedule"], "power_w") if needs_ev else {}

        phase_limits = None
        phase_series = None
        phase_binding = bindings.get("phase_net_forecast")
        if phase_binding or any(key in settings for key in PHASE_LIMITS):
            phase_limits = tuple(numeric_value(settings.get(key)) for key in PHASE_LIMITS)
            total_limits = [numeric_value(energy[key]) for key in ("import_limit_w", "export_limit_w")]
            if any(value is None or value < 0 for value in (*phase_limits, *total_limits)):
                return "Phase limits incomplete", "Set both total and per-phase limits in Grid & tariffs.", None
            if any(battery.phase not in PHASES for battery in batteries):
                return "Battery phase unknown", "Confirm the connected phase for each battery in Home batteries.", None
            if needs_ev and settings.get("ev_phase") not in PHASES:
                return "EV phase unknown", "Confirm the connected charger phase in EV settings.", None
            if phase_binding:
                phase_series = [read(phase_binding, key) for key in ("l1_w", "l2_w", "l3_w")]

        slots = []
        for index in range(96):
            quarter = start + index * QUARTER
            load = demand.get(quarter)
            prices = [series.get(quarter) for series in tariffs]
            pv = [series.get(quarter) for series in solar]
            ev_w = ev.get(quarter) if needs_ev else 0
            phase_grid = None
            if phase_limits is not None:
                phases = tuple(series.get(quarter) for series in phase_series) if phase_series else (0.0, 0.0, 0.0)
                if None in phases:
                    if not slots:
                        return "Waiting for phase forecasts", "The next full quarter needs a forecast for L1, L2 and L3.", None
                    break
                if ev_w is not None:
                    phase_grid = tuple(load + power for load, power in zip(
                        phases, phase_power(ev_w, settings.get("ev_phase")), strict=True,
                    ))
            if None in [load, *prices, *pv, ev_w]:
                break
            heat_w = heat_pump.get(quarter)
            slots.append(QuarterInput(
                quarter, load, sum(pv), ev_w, *prices,
                heat_pump_w=heat_w if heat_w is not None and heat_w <= load else None,
                phase_grid_w=phase_grid,
                phase_distribution_unknown=phase_limits is not None and phase_series is None,
            ))
        if not slots:
            return "Waiting for forecasts", "The next full quarter needs demand and buy/sell prices, plus PV or an accepted EV schedule when applicable.", None
        thermal = None
        if thermal_context is not None:
            model, indoor, outdoor_now, measured_power, target, tolerance = thermal_context
            outdoor_binding = bindings.get("outdoor_temperature_forecast")
            outdoor_forecast = {}
            if outdoor_binding:
                if self.entity_id(outdoor_binding).startswith("weather."):
                    outdoor_forecast = weather_forecast or {}
                else:
                    outdoor_forecast = read(outdoor_binding, "temperature_c")
            temperatures = []
            for slot in slots[:HORIZON_QUARTERS]:
                value = outdoor_forecast.get(slot.start) if outdoor_binding else outdoor_now
                if slot.heat_pump_w is None or value is None or not -60 <= value <= 55:
                    break
                temperatures.append(value)
            if temperatures:
                fraction = (start - now).total_seconds() / QUARTER.total_seconds()
                thermal = ThermalScenario(
                    model, model.step(indoor, outdoor_now, measured_power, fraction), target, tolerance,
                    tuple(temperatures), "Outdoor forecast" if outdoor_binding else "Current outdoor temperature held constant",
                )
        efficiency = settings.get("planning_efficiency_percent", 90) / 100
        heat_costs = tuple(
            value if (value := numeric_value(settings.get(key))) is not None and value >= minimum else None
            for key, minimum in {
                "heat_pump_cop": 0.01, "pellet_price_per_kg": 0, "pellet_useful_heat_kwh_per_kg": 0.01,
                "wood_price_per_kg": 0, "wood_useful_heat_kwh_per_kg": 0.01,
            }.items()
        )
        return "Calculating", "Comparing future quarters in Shadow Mode.", (
            tuple(slots), batteries, currency, efficiency, energy["import_limit_w"], energy["export_limit_w"],
            pellet, thermal, heat_costs, phase_limits,
        )


def matches_role(candidate: Candidate, role: Role) -> bool:
    """Check the backend type independently of frontend selector filters."""
    domains = (role.domain,) if isinstance(role.domain, str) else role.domain
    classes = (role.device_class,) if isinstance(role.device_class, str) else role.device_class
    return candidate.entity_id.partition(".")[0] in domains and (
        classes is None or candidate.device_class in classes
    )
