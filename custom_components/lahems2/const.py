"""Configuration and input roles for LAHEMS2."""

from __future__ import annotations

from asyncio import Lock
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import TYPE_CHECKING
from weakref import WeakValueDictionary

from homeassistant.util.hass_dict import HassKey

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant

    from .config_flow import Lahems2OptionsFlow

DOMAIN = "lahems2"
LOVELACE_DASHBOARD_PATH = "lahems2-home"
HIDE_LEGACY_DASHBOARDS = "hide_legacy_dashboards"
MODE = "Shadow Mode"
OPERATING_MODE = "operating_mode"
SHADOW = "shadow"
LIVE = "live"

AREA = "area"
BINDINGS = "bindings"
BATTERIES = "batteries"
SETTINGS = "settings"


@dataclass
class Lahems2State:
    """Shared runtime state for battery commands and meter reviews."""

    fleet_lease: datetime | None = None
    pending_nom: str | None = None
    command_lock: Lock = field(default_factory=Lock)
    meter_reviews: WeakValueDictionary[str, Lahems2OptionsFlow] = field(default_factory=WeakValueDictionary)


DATA_STATE: HassKey[Lahems2State] = HassKey(f"{DOMAIN}_state")


def get_state(hass: HomeAssistant) -> Lahems2State:
    """Get or initialize the integration's shared state."""
    if DATA_STATE not in hass.data:
        hass.data[DATA_STATE] = Lahems2State()
    return hass.data[DATA_STATE]


TEMPERATURE_MAX_AGE = "temperature_max_age_minutes"
TARIFF_MAX_AGE = "tariff_max_age_minutes"
PHASE_METER_MAX_AGE = "phase_meter_max_age_minutes"
METER_RECOVERY_SECONDS = "meter_recovery_seconds"
DEFAULT_METER_RECOVERY_SECONDS = 30
# Battery power and SoC must be this recent for Live Mode previews and manual mode changes.
BATTERY_READING_MAX_AGE = timedelta(minutes=2)
FRESHNESS_DEFAULTS = {TEMPERATURE_MAX_AGE: 15, TARIFF_MAX_AGE: 15, PHASE_METER_MAX_AGE: 0.25}


@dataclass(frozen=True)
class Role:
    """An entity input and its expected Home Assistant type."""

    label: str
    domain: str | tuple[str, ...] = "sensor"
    device_class: str | tuple[str, ...] | None = None
    required: bool = False
    report_missing: bool = False
    multiple: bool = False
    numeric: bool = True
    freshness_setting: str | None = None


TEMPERATURE = "temperature"
POWER = "power"
ENERGY = "energy"
PRIMARY = "indoor_temperature"
PHASE_LABELS = {"l1": "L1", "l2": "L2", "l3": "L3"}
PHASES = PHASE_LABELS | {"balanced": "All three phases (balanced)"}
PHASE_LIMITS = ("phase_import_limit_w", "phase_export_limit_w")
BACKUP = "backup_temperature"
RELAY = "pellet_heat_request"

ZONE_ROLES = {
    PRIMARY: Role("Primary indoor temperature", device_class=TEMPERATURE, required=True, freshness_setting=TEMPERATURE_MAX_AGE),
    BACKUP: Role("Backup indoor temperature", device_class=TEMPERATURE, freshness_setting=TEMPERATURE_MAX_AGE),
    "outdoor_temperature": Role("Outdoor temperature", device_class=TEMPERATURE, freshness_setting=TEMPERATURE_MAX_AGE),
}
HEAT_ROLES = {
    "thermostat": Role("Heat pump thermostat", "climate", required=True, numeric=False),
    "heat_pump_power": Role("Heat pump power", device_class=POWER),
    "heat_pump_energy": Role("Heat pump energy", device_class=ENERGY),
    "backup_heater_meter": Role("Electric backup heater meter", device_class=(POWER, ENERGY)),
    RELAY: Role("Pellet Heat Request", "switch", numeric=False),
    "heat_demand": Role("Heat demand", ("binary_sensor", "sensor", "climate"), numeric=False),
    "stove_room_temperature": Role("Stove room temperature", device_class=TEMPERATURE, freshness_setting=TEMPERATURE_MAX_AGE),
}
ENERGY_ROLES = {
    "grid_meter": Role("Primary grid meter", device_class=(POWER, ENERGY), required=True),
    "import_price": Role("Import price", report_missing=True, freshness_setting=TARIFF_MAX_AGE),
    "export_price": Role("Export price", report_missing=True, freshness_setting=TARIFF_MAX_AGE),
    "pv_power": Role("Measured solar power", device_class=POWER, multiple=True),
    "solar_forecast": Role("Solar forecast", numeric=False, multiple=True),
    "ev_power": Role("Measured EV power", device_class=POWER),
    "ev_connected": Role("EV connected", "binary_sensor", numeric=False),
    "ev_soc": Role("EV state of charge"),
    "ev_departure": Role("EV departure", device_class="timestamp", numeric=False),
    "ev_schedule": Role("Scheduled EV power", ("sensor", "calendar"), numeric=False),
}
PHASE_ROLES = {"phase_net_forecast": Role("Net grid forecast by phase", numeric=False)}
PHASE_METER_ROLES = {
    f"phase_{phase}_{measurement}": Role(f"{label} {name}", freshness_setting=PHASE_METER_MAX_AGE)
    for phase, label in PHASE_LABELS.items()
    for measurement, name in (
        ("current", "current"), ("power", "net power"), ("import", "import power"), ("export", "export power"),
    )
}
BACKUP_METER_ROLES = {
    "backup_grid_meter": Role("Backup net grid power", freshness_setting=PHASE_METER_MAX_AGE),
    **{
        f"backup_{key}": Role(f"Backup {role.label}", freshness_setting=PHASE_METER_MAX_AGE)
        for key, role in PHASE_METER_ROLES.items()
    },
}
BATTERY_ROLES = {
    "battery_power": Role("Measured power", device_class=POWER, required=True),
    "battery_soc": Role("State of charge", required=True),
    "battery_schedule": Role("External power schedule", numeric=False),
}
PLAN_ROLES = {
    "demand_forecast": Role("Household demand forecast", numeric=False),
    "heat_pump_demand_forecast": Role("Heat pump electricity forecast", numeric=False),
    "outdoor_temperature_forecast": Role("Outdoor temperature forecast", ("sensor", "weather"), numeric=False),
    "import_tariff_forecast": Role("Import tariff forecast", numeric=False),
    "export_tariff_forecast": Role("Export tariff forecast", numeric=False),
}
PELLET_ROLES = {
    "pellet_room_temperatures": Role("Pellet stove room temperature", device_class=TEMPERATURE, multiple=True, freshness_setting=TEMPERATURE_MAX_AGE),
    "pellet_room_thermostats": Role("Pellet stove room thermostat", "climate", multiple=True, numeric=False),
    "pellet_stock": Role("Pellet stock estimate", ("sensor", "input_number")),
}
PELLET_NUMBERS = {
    "pellet_hopper_capacity_kg": 0.01,
    "pellet_price_per_kg": 0,
    "pellet_useful_heat_kwh_per_kg": 0.01,
    "pellet_max_output_kw": 0.01,
}
WOOD_NUMBERS = {"wood_price_per_kg": 0, "wood_useful_heat_kwh_per_kg": 0.01}
ROLES = ZONE_ROLES | HEAT_ROLES | ENERGY_ROLES | PLAN_ROLES | PELLET_ROLES | PHASE_ROLES | PHASE_METER_ROLES | BACKUP_METER_ROLES


def live_mode_enabled(profile):
    """Allow commands only after the user explicitly selects Live Mode."""
    return profile.get(SETTINGS, {}).get(OPERATING_MODE) == LIVE


def operating_mode_label(profile):
    return "Live Mode" if live_mode_enabled(profile) else MODE


def wood_stove_configured(settings):
    """Recognize saved fuel assumptions, including older configurations."""
    return all(
        isinstance(value := settings.get(key), (int, float)) and value >= minimum
        for key, minimum in WOOD_NUMBERS.items()
    )
