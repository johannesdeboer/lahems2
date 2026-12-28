"""Expose read-only data status, measurements and heating proposals."""

from hashlib import sha256

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.entity import EntityCategory
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import (
    BACKUP_METER_ROLES, BATTERIES, BINDINGS, DOMAIN, HEAT_ROLES, PELLET_ROLES,
    PHASE_METER_ROLES, PHASE_ROLES, PLAN_ROLES,
    RELAY, ROLES, SETTINGS, WOOD_NUMBERS, ZONE_ROLES,
    live_mode_enabled, operating_mode_label, wood_stove_configured,
)
from .coordinator import ENERGY_DETAILS, Lahems2ConfigEntry, SnapshotCoordinator
from .energy import watts
from .inputs import input_bindings
from .model import numeric_value

# Coordinator refreshes are push-based; entities never poll.
PARALLEL_UPDATES = 0

_P1_DEVICES = {
    "grid": ("grid_meter", "primary", "primary_grid"),
    "backup_grid": ("backup_grid_meter", "backup", "backup_grid"),
}
_INPUT_GROUPS = {
    **dict.fromkeys(ZONE_ROLES, "temperatures"),
    **dict.fromkeys(HEAT_ROLES, "heat_pump"),
    **dict.fromkeys((*PELLET_ROLES, RELAY, "stove_room_temperature"), "pellet_stove"),
    **dict.fromkeys(PLAN_ROLES, "forecasts"),
    **dict.fromkeys(("grid_meter", "import_price", "export_price", *PHASE_ROLES, *PHASE_METER_ROLES),
                    "grid"),
    **dict.fromkeys(BACKUP_METER_ROLES, "backup_grid"),
    **dict.fromkeys(("pv_power", "solar_forecast"), "solar"),
    **dict.fromkeys(("ev_power", "ev_connected", "ev_soc", "ev_departure", "ev_schedule"), "ev"),
}


async def async_setup_entry(
    hass: HomeAssistant, entry: Lahems2ConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    """Add the read-only entities for this configuration entry."""
    coordinator = entry.runtime_data
    entities = [
        DataStatus(coordinator, entry),
        Actual(coordinator, entry),
        Proposed(coordinator, entry),
        EnergyBalance(coordinator, entry),
    ]
    if coordinator.profile.get(SETTINGS, {}).get("pellet_enabled"):
        entities.append(PelletStove(coordinator, entry))
    if wood_stove_configured(coordinator.profile.get(SETTINGS, {})):
        entities.append(WoodStove(coordinator, entry))
    bindings = coordinator.profile.get(BINDINGS, {})
    meters = {}
    for group, (key, source, name) in _P1_DEVICES.items():
        if bindings.get(key):
            meter = P1MeterStatus(coordinator, entry, group, key, source, name)
            meters[meter.unique_id] = meter
    entities.extend(meters.values())
    inputs = {}
    numbers = {}
    battery_names = coordinator.battery_names()
    for key, label, role, binding, battery_index in input_bindings(coordinator.profile):
        if not binding:
            continue
        if battery_index is None:
            group = _INPUT_GROUPS[key]
            name = group
            if group in _P1_DEVICES and bindings.get(_P1_DEVICES[group][0]):
                name = _P1_DEVICES[group][2]
        else:
            battery = coordinator.profile[BATTERIES][battery_index - 1]
            power = battery[BINDINGS].get("battery_power") or binding
            group = f"battery_{_binding_key(power)}"
            name = battery_names[battery_index - 1]
        if role.multiple:
            numbers[key] = numbers.get(key, 0) + 1
        sensor = ConfiguredInput(coordinator, entry, key, label, role, group, name, binding, numbers.get(key))
        inputs.setdefault(sensor.unique_id, sensor)

    # Options edits reload the platform. Drop only mirrors that are no longer configured.
    registry = er.async_get(hass)
    prefix = f"{entry.entry_id}_configured_input_"
    optional_ids = {entity.unique_id for entity in entities}
    obsolete_devices = set()
    for registered in er.async_entries_for_config_entry(registry, entry.entry_id):
        if (
            registered.platform == DOMAIN
            and (
                registered.unique_id.startswith((prefix, f"{entry.entry_id}_p1_status_"))
                or registered.unique_id == f"{entry.entry_id}_wood_stove"
            )
            and registered.unique_id not in inputs
            and registered.unique_id not in optional_ids
        ):
            registry.async_remove(registered.entity_id)
            if registered.device_id:
                obsolete_devices.add(registered.device_id)
    entities.extend(inputs.values())
    devices = dr.async_get(hass)
    active_identifiers = {
        identifier for entity in entities if entity.device_info
        for identifier in entity.device_info["identifiers"]
    }
    for device_id in obsolete_devices:
        device = devices.async_get(device_id)
        if (
            device
            and device.identifiers
            and all(domain == DOMAIN and key.startswith(f"{entry.entry_id}_")
                    for domain, key in device.identifiers)
            and not device.identifiers & active_identifiers
            and not er.async_entries_for_device(registry, device_id, include_disabled_entities=True)
        ):
            devices.async_remove_device(device_id)
    async_add_entities(entities)


def _binding_key(binding: dict) -> str:
    identity = binding.get("registry_id") or binding["entity_id"]
    return sha256(identity.encode()).hexdigest()[:20]


def _device_info(entry, key, name):
    identifiers = {(DOMAIN, f"{entry.entry_id}_{key}")}
    if key.startswith("battery_"):
        return DeviceInfo(identifiers=identifiers, name=name)
    return DeviceInfo(identifiers=identifiers, translation_key=name)


class SnapshotSensor(CoordinatorEntity[SnapshotCoordinator], SensorEntity):
    """A read-only view of the same current input snapshot."""

    _attr_has_entity_name = True

    @property
    def capability_attributes(self) -> dict:
        """Identify the dashboard's sources independently of entity ID changes."""
        return {"lahems2_view": self._attr_translation_key}

    def __init__(self, coordinator: SnapshotCoordinator, entry: ConfigEntry) -> None:
        super().__init__(coordinator)
        key = self._attr_translation_key
        self._attr_unique_id = f"{entry.entry_id}_{key}"
        self._attr_suggested_object_id = f"lahems2_{key}"


class DataStatus(SnapshotSensor):
    """Report the availability and usability of every configured input."""

    _attr_translation_key = "data_status"
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _unrecorded_attributes = frozenset({"roles", "active_indoor_temperature"})
    _attr_device_class = SensorDeviceClass.ENUM
    _attr_options = ["ready", "check_inputs"]

    @property
    def native_value(self) -> str:
        complete = all(
            reading["status"] in {"Available", "Not configured"}
            for reading in self.coordinator.data["snapshot"]["roles"].values()
        )
        return "ready" if complete else "check_inputs"

    @property
    def extra_state_attributes(self) -> dict:
        data = self.coordinator.data
        snapshot = data["snapshot"]
        return {
            "mode": operating_mode_label(self.coordinator.profile),
            "preferred_area": data["preferred_area"],
            **({"grid_meter_status": meter} if (meter := snapshot["energy"].get("grid_meter_status")) else {}),
            "active_indoor_temperature": snapshot["active_indoor_temperature"],
            "active_indoor_source": snapshot["active_indoor_source"],
        }


class P1MeterStatus(CoordinatorEntity[SnapshotCoordinator], SensorEntity):
    """Show an individual meter's source and role in failover."""

    _attr_has_entity_name = True
    _attr_translation_key = "p1_status"
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _unrecorded_attributes = frozenset({"last_reported"})
    _attr_device_class = SensorDeviceClass.ENUM
    _unusable_states = {
        "Not configured": "not_configured",
        "Missing source": "missing_source",
        "Entity removed": "entity_removed",
        "Entity missing": "entity_missing",
        "Entity disabled": "entity_disabled",
        "Unavailable": "source_unavailable",
        "Unknown": "source_unknown",
        "Unexpected entity type": "unexpected_entity_type",
        "Invalid reading": "invalid_reading",
        "Stale reading": "stale_reading",
    }
    _attr_options = [
        "active", "standby", "phase_readings_incomplete", "shared_sources",
        "active_total_power_only", *_unusable_states.values(),
    ]

    def __init__(self, coordinator, entry, group, key, source, name):
        super().__init__(coordinator)
        self._role_label = ROLES[key].label
        self._source = source
        self._attr_device_info = _device_info(entry, group, name)
        self._attr_unique_id = f"{entry.entry_id}_p1_status_{source}"
        self._attr_suggested_object_id = f"lahems2_{source}_p1_status"

    @property
    def native_value(self) -> str:
        snapshot = self.coordinator.data["snapshot"]
        row = snapshot["roles"][self._role_label]
        status = snapshot["energy"].get("grid_meter_status", {})
        quality = status.get(f"{self._source}_quality")
        if quality == "shared_sources":
            return "shared_sources"
        if not row["usable"]:
            return self._unusable_states[row["status"]]
        if status and status["source"] != self._source:
            return "standby" if quality == "complete" else "phase_readings_incomplete"
        return "active_total_power_only" if quality == "total_only" else "active"

    @property
    def extra_state_attributes(self) -> dict:
        row = self.coordinator.data["snapshot"]["roles"][self._role_label]
        return {"source_entity_id": row["entity_id"], "last_reported": row.get("last_reported")}


# Input statuses where the source has no state to mirror. "Unknown" stays available.
MIRROR_UNAVAILABLE = frozenset({
    "Missing source", "Entity removed", "Entity missing", "Entity disabled", "Unavailable",
})


class ConfiguredInput(CoordinatorEntity[SnapshotCoordinator], SensorEntity):
    """Show a configured source value without taking ownership of its entity."""

    _attr_has_entity_name = True
    _unrecorded_attributes = frozenset({"last_reported", "max_age_minutes"})

    def __init__(self, coordinator, entry, key, label, role, group, name, binding, number):
        super().__init__(coordinator)
        self._label = label
        self._numeric = role.numeric
        self._attr_translation_key = f"input_{key}"
        if role.multiple:
            self._attr_translation_placeholders = {"number": str(number)}
        self._attr_device_info = _device_info(entry, group, name)
        self._attr_unique_id = (
            f"{entry.entry_id}_configured_input_{group}_{key}_{_binding_key(binding)}"
        )

    @property
    def available(self) -> bool:
        """Mirror the source: unavailable while it is unavailable or missing."""
        reading = self.coordinator.data["snapshot"]["roles"][self._label]
        return super().available and reading["status"] not in MIRROR_UNAVAILABLE

    @property
    def native_value(self):
        reading = self.coordinator.data["snapshot"]["roles"][self._label]["reading"]
        return numeric_value(reading) if self._numeric else reading

    @property
    def native_unit_of_measurement(self):
        return self.coordinator.data["snapshot"]["roles"][self._label]["unit"] if self._numeric else None

    @property
    def extra_state_attributes(self):
        reading = self.coordinator.data["snapshot"]["roles"][self._label]
        return {
            "source_entity_id": reading["entity_id"],
            **{key: reading[key] for key in (
                "status", "usable", "last_reported", "max_age_minutes",
                "comfort_target", "comfort_target_unit",
            ) if key in reading},
        }


class Actual(SnapshotSensor):
    """Display the active indoor reading and a summary of configured sources."""

    _attr_translation_key = "actual"
    _unrecorded_attributes = frozenset({"inputs", "pellet_stove"})
    _attr_device_class = SensorDeviceClass.ENUM
    _attr_options = ["monitoring", "indoor_temperature_unavailable"]

    @property
    def native_value(self) -> str:
        if self.coordinator.data["snapshot"]["active_indoor_temperature"]:
            return "monitoring"
        return "indoor_temperature_unavailable"

    @property
    def extra_state_attributes(self) -> dict:
        snapshot = self.coordinator.data["snapshot"]
        indoor = snapshot["active_indoor_temperature"]
        thermostat = snapshot["roles"][ROLES["thermostat"].label]
        heat_pump = snapshot["roles"][ROLES["heat_pump_power"].label]
        return {
            "indoor_temperature": indoor["reading"] if indoor else None,
            "indoor_temperature_unit": indoor["unit"] if indoor else None,
            "indoor_source": snapshot["active_indoor_source"],
            "comfort_target": thermostat.get("comfort_target"),
            "comfort_target_unit": thermostat.get("comfort_target_unit"),
            "heat_pump_power_w": watts(heat_pump["reading"], heat_pump["unit"]) if heat_pump["usable"] else None,
        }


class PelletStove(SnapshotSensor):
    """Expose the monitored stove as its own Home Assistant device."""

    _attr_translation_key = "pellet_stove"
    _unrecorded_attributes = frozenset({"stock_kg", "rooms", "heat_request"})

    def __init__(self, coordinator, entry):
        super().__init__(coordinator, entry)
        self._attr_device_info = _device_info(entry, "pellet_stove", "pellet_stove")

    @property
    def native_value(self):
        return self.coordinator.data["snapshot"]["pellet_stove"]["status"]

    @property
    def extra_state_attributes(self):
        stove = self.coordinator.data["snapshot"]["pellet_stove"]
        return {key: value for key, value in stove.items() if key != "rooms"}


class WoodStove(SnapshotSensor):
    """Expose the manual wood stove's fuel inputs as an optional device."""

    _attr_translation_key = "wood_stove"
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, coordinator, entry):
        super().__init__(coordinator, entry)
        self._attr_device_info = _device_info(entry, "wood_stove", "wood_stove")

    @property
    def native_value(self):
        settings = self.coordinator.profile[SETTINGS]
        return round(settings["wood_price_per_kg"] / settings["wood_useful_heat_kwh_per_kg"], 4)

    @property
    def native_unit_of_measurement(self):
        return f"{self.hass.config.currency}/kWh"

    @property
    def extra_state_attributes(self):
        settings = self.coordinator.profile[SETTINGS]
        return {key: settings[key] for key in WOOD_NUMBERS}


class Proposed(SnapshotSensor):
    """Explain a heating recommendation without making device calls."""

    _attr_translation_key = "proposed"

    @property
    def native_value(self) -> str:
        state, _ = self.coordinator.data["proposal"]
        return state

    @property
    def extra_state_attributes(self) -> dict:
        _, details = self.coordinator.data["proposal"]
        return {"mode": operating_mode_label(self.coordinator.profile), **details}



class EnergyBalance(SnapshotSensor):
    """Expose normalized measured flows and the external EV plan."""

    _attr_translation_key = "energy_balance"
    _unrecorded_attributes = frozenset({
        "external_ev_schedule", "batteries", "shadow_plan", "thermal_note", "demand_note", "battery_review", "battery_coordination",
        "phase_diagnostics", "battery_schedules", "battery_controls", "fleet_offers",
    })

    @property
    def native_value(self) -> str:
        return self.coordinator.data["snapshot"]["energy"]["ev_schedule_status"]

    @property
    def extra_state_attributes(self) -> dict:
        data = self.coordinator.data
        roles = data["snapshot"]["roles"]
        return {
            "tariff_entity_ids": {
                kind: roles[ROLES[f"{kind}_tariff_forecast"].label]["entity_id"]
                or roles[ROLES[f"{kind}_price"].label]["entity_id"]
                for kind in ("import", "export")
            },
            **{key: value for key, value in data["snapshot"]["energy"].items() if key not in ENERGY_DETAILS},
            "mode": operating_mode_label(self.coordinator.profile),
            "live_mode": live_mode_enabled(self.coordinator.profile),
        }
