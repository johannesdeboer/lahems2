"""Expose read-only data status, measurements and heating proposals."""

import logging
from asyncio import gather, timeout
from datetime import timedelta
from hashlib import sha256

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.debounce import Debouncer
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.helpers.entity import EntityCategory
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.event import async_track_state_change_event, async_track_time_interval
from homeassistant.helpers.update_coordinator import CoordinatorEntity, DataUpdateCoordinator
from homeassistant.util.dt import get_time_zone, utcnow

from .battery_control import battery_controls
from .battery_coordination import preview_dispatch
from .battery_recorder import BatteryRecorder
from .battery_review import RECORDER_SETTLE
from .const import (
    AREA, BACKUP_METER_ROLES, BATTERIES, BINDINGS, DOMAIN, FRESHNESS_DEFAULTS, HEAT_ROLES, PELLET_ROLES,
    PHASE_METER_MAX_AGE, PHASE_METER_ROLES, PHASE_ROLES, PLAN_ROLES,
    FLEET_LEASE, RELAY, ROLES, SETTINGS, WOOD_NUMBERS, ZONE_ROLES,
    live_mode_enabled, operating_mode_label, wood_stove_configured,
)
from .demand_history import async_demand_profiles, project
from .energy import quarter_start_at_or_after, timestamp, watts
from .fleet_dispatch import FLEET, fleet_offers
from .fleet_test import fleet_test_report
from .forecast_sources import hourly_outdoor_temperature, hourly_solar_power
from .inputs import Inputs, input_bindings
from .model import numeric_value
from .planning import propose
from .shadow_plan import compare_strategies
from .thermal import COMFORT_TOLERANCE, DEFAULT_TOLERANCE, HEAT_SHIFT, celsius
from .thermal_history import async_fit_from_history
from .websocket import SIGNAL_SNAPSHOT

_ENERGY_DETAILS = frozenset({
    "external_ev_schedule", "batteries", "phase_diagnostics", "battery_schedules", "battery_controls",
})
_LOGGER = logging.getLogger(__name__)
_P1_DEVICES = {
    "grid": ("grid_meter", "primary", "Primary P1 meter"),
    "backup_grid": ("backup_grid_meter", "backup", "Backup P1 meter"),
}
_INPUT_GROUPS = {
    **dict.fromkeys(ZONE_ROLES, ("temperatures", "Temperature monitoring")),
    **dict.fromkeys(HEAT_ROLES, ("heat_pump", "Heat pump")),
    **dict.fromkeys((*PELLET_ROLES, RELAY, "stove_room_temperature"), ("pellet_stove", "Pellet stove")),
    **dict.fromkeys(PLAN_ROLES, ("forecasts", "Planning forecasts")),
    **dict.fromkeys(("grid_meter", "import_price", "export_price", *PHASE_ROLES, *PHASE_METER_ROLES),
                    ("grid", "Electricity grid")),
    **dict.fromkeys(BACKUP_METER_ROLES, ("backup_grid", "Backup P1 meter")),
    **dict.fromkeys(("pv_power", "solar_forecast"), ("solar", "Solar")),
    **dict.fromkeys(("ev_power", "ev_connected", "ev_soc", "ev_departure", "ev_schedule"), ("ev", "Electric vehicle")),
}


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    """Add the read-only entities for this configuration entry."""
    coordinator = SnapshotCoordinator(hass, entry)
    entry.runtime_data = coordinator
    await coordinator.battery_recorder.async_load()
    coordinator.start()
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
    battery_names = coordinator._inputs.battery_names(coordinator.profile.get(BATTERIES, []))
    for key, label, role, binding, battery_index in input_bindings(coordinator.profile):
        if not binding:
            continue
        if battery_index is None:
            group, name = _INPUT_GROUPS[key]
            if group in _P1_DEVICES and bindings.get(_P1_DEVICES[group][0]):
                name = _P1_DEVICES[group][2]
        else:
            battery = coordinator.profile[BATTERIES][battery_index - 1]
            power = battery[BINDINGS].get("battery_power") or binding
            group = f"battery_{_binding_key(power)}"
            name = battery_names[battery_index - 1]
        sensor = ConfiguredInput(coordinator, entry, key, label, role, group, name, binding)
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
    return DeviceInfo(identifiers={(DOMAIN, f"{entry.entry_id}_{key}")}, name=name)


class SnapshotCoordinator(DataUpdateCoordinator[dict]):
    """Refresh a shared snapshot when inputs change or become stale."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        super().__init__(hass, _LOGGER, name="LAHEMS2", config_entry=entry)
        self.profile = entry.options or entry.data
        self._entry = entry
        self._refresh_debouncer = Debouncer(
            hass, _LOGGER, cooldown=2, immediate=True, function=self._refresh,
        )
        self._inputs = Inputs(hass)
        self._watched_ids = set()
        self._stop_watching = None
        self._plan_request = None
        self._plan_task = None
        self._plan = {}
        self._thermal_cache = {}
        self._thermal_task = None
        self._solar_cache = {}
        self._solar_task = None
        self._weather_cache = None
        self._weather_task = None
        self._demand_cache = None
        self._demand_task = None
        self.battery_recorder = BatteryRecorder(hass, entry, self.profile)
        self._battery_review = []
        self._battery_review_task = None
        self._battery_review_quarter = None

    @callback
    def start(self) -> None:
        for event in ("entity_registry_updated", "device_registry_updated", "area_registry_updated"):
            self._entry.async_on_unload(self.hass.bus.async_listen(event, self._request_snapshot_refresh))
        refresh_seconds = 60
        if (PHASE_METER_ROLES.keys() | BACKUP_METER_ROLES.keys()) & self.profile.get(BINDINGS, {}).keys():
            max_age = self.profile.get(SETTINGS, {}).get(PHASE_METER_MAX_AGE, FRESHNESS_DEFAULTS[PHASE_METER_MAX_AGE])
            refresh_seconds = min(refresh_seconds, max(1, max_age * 20))
        self._entry.async_on_unload(
            async_track_time_interval(self.hass, self._request_snapshot_refresh, timedelta(seconds=refresh_seconds))
        )
        self._entry.async_on_unload(self._refresh_debouncer.async_shutdown)
        self._entry.async_on_unload(self._unwatch)
        self._refresh()

    @callback
    def _unwatch(self) -> None:
        if self._stop_watching is not None:
            self._stop_watching()
            self._stop_watching = None

    @callback
    def _request_snapshot_refresh(self, _event) -> None:
        self._refresh_debouncer.async_schedule_call()

    @callback
    def _refresh(self) -> None:
        snapshot = self._inputs.snapshot(self.profile)
        controls = battery_controls(self.hass, self.profile.get(BATTERIES, []))
        snapshot["energy"]["battery_controls"] = controls
        entity_ids = {
            reading["entity_id"] for reading in snapshot["roles"].values() if reading["entity_id"]
        }
        entity_ids.update(control[key] for control in controls for key in ("entity_id", "guard_id") if control[key])
        fleet_config = self.profile.get(SETTINGS, {}).get(FLEET, {})
        entity_ids.update(self._inputs.entity_id(binding) for binding in fleet_config.values())
        if entity_ids != self._watched_ids:
            self._unwatch()
            self._watched_ids = entity_ids
            if entity_ids:
                self._stop_watching = async_track_state_change_event(self.hass, entity_ids, self._request_snapshot_refresh)

        area = self.profile.get(AREA)
        proposal = propose(snapshot, self.profile.get(SETTINGS, {}), self.hass.config.currency)
        now = utcnow()
        review_quarter = int((now - RECORDER_SETTLE).timestamp()) // 900
        if (
            self.battery_recorder.predictions and snapshot["energy"]["batteries"]
            and self._battery_review_task is None and review_quarter != self._battery_review_quarter
        ):
            self._battery_review_quarter = review_quarter
            self._battery_review_task = self._entry.async_create_background_task(
                self.hass, self._compare_battery_forecasts(snapshot["energy"], now),
                "LAHEMS2 battery forecast review", eager_start=False,
            )
        native_solar = self._native_solar(now)
        thermal_context, thermal_note = self._thermal_context(snapshot, now)
        household, heating = self._historical_demand(snapshot, now)
        weather = self._native_weather(snapshot, now)
        status, reason, request = self._inputs.planning_inputs(
            self.profile, snapshot, now, self.hass.config.currency, thermal_context, native_solar,
            household_history=household, heat_pump_history=heating, weather_forecast=weather,
        )
        demand_note = None
        if (
            status != "Learning household demand" and "recorder" in self.hass.config.components
            and "heat_pump_demand_forecast" not in self.profile.get(BINDINGS, {})
            and snapshot["roles"][ROLES["heat_pump_power"].label]["entity_id"]
            and quarter_start_at_or_after(now) not in heating
        ):
            demand_note = (
                "Learning heat pump demand from the past 7 days in Recorder. Heating comparisons need "
                "2 comparable days of power readings for each quarter. Weekdays and weekends are learned separately."
            )
        if thermal_context is not None and (request is None or request[-2] is None):
            thermal_note = (
                "Room temperature forecast needs a heat pump power forecast for the next full quarter "
                "and matching outdoor forecast data when configured."
            )
        if request is None or request != self._plan_request:
            self._plan = {"status": status, "reason": reason}
            self._plan_request = request
            if request is not None and self._plan_task is None:
                self._plan_task = self._entry.async_create_background_task(
                    self.hass, self._calculate_plan(), "LAHEMS2 shadow plan", eager_start=False,
                )
        self._publish_snapshot({
            "preferred_area": self._inputs.area_name(area) if area else None,
            "snapshot": snapshot,
            "proposal": proposal,
            "shadow_plan": self._plan,
            "thermal_note": thermal_note,
            "demand_note": demand_note,
            "battery_review": self._battery_review,
            "battery_coordination": preview_dispatch(snapshot, self._plan, self.profile.get(SETTINGS, {}), now),
        }, now)

    @callback
    def _publish_snapshot(self, data, now):
        _, offers = fleet_offers(
            self.hass, self.profile, data["snapshot"], data["battery_coordination"], now,
        )
        self.async_set_updated_data({
            **data,
            "fleet_offers": {
                mode: {key: value for key, value in offer.items() if key != "request"}
                for mode, offer in offers.items()
            },
            "fleet_active_until": (expiry.isoformat() if (expiry := self.hass.data.get(FLEET_LEASE)) else None),
        })
        self._send_snapshot()

    @callback
    def _send_snapshot(self):
        async_dispatcher_send(self.hass, SIGNAL_SNAPSHOT, self._entry.entry_id, self.snapshot_payload())

    @callback
    def snapshot_payload(self):
        """Return the details streamed to panels."""
        data = self.data
        energy = data["snapshot"]["energy"]
        return {
            "energy_balance": {
                **{key: energy[key] for key in _ENERGY_DETAILS if key in energy},
                **{key: data[key] for key in (
                    "shadow_plan", "thermal_note", "demand_note", "battery_review",
                    "battery_coordination", "fleet_offers", "fleet_active_until",
                )},
            },
            "data_status": {"roles": data["snapshot"]["roles"]},
            "actual": {"pellet_stove": data["snapshot"]["pellet_stove"]},
        }

    def _historical_demand(self, snapshot, now):
        if "recorder" not in self.hass.config.components:
            return {}, {}
        household, heat_pump = self._inputs.demand_history_sources(self.profile, snapshot)
        if not household and not heat_pump:
            return {}, {}
        zone = get_time_zone(self.hass.config.time_zone) or now.tzinfo
        key = (household, heat_pump, zone)
        cache = self._demand_cache if self._demand_cache and self._demand_cache[0] == key else None
        if self._demand_task is None and (cache is None or now >= cache[1]):
            self._demand_task = self._entry.async_create_background_task(
                self.hass, self._refresh_demand(key, now), "LAHEMS2 demand history", eager_start=False,
            )
        start = quarter_start_at_or_after(now)
        return tuple(project(profile, start, zone) for profile in cache[2]) if cache else ({}, {})

    async def _refresh_demand(self, key, now):
        household, heat_pump, zone = key
        try:
            profiles = await async_demand_profiles(self.hass, now, zone, household, heat_pump)
        except Exception:
            _LOGGER.exception("Unable to read Recorder for LAHEMS2 demand forecasts")
            profiles = ({}, {})
        finally:
            self._demand_task = None
        self._demand_cache = (key, utcnow() + timedelta(minutes=60 if any(profiles) else 15), profiles)
        self._refresh()

    def _native_weather(self, snapshot, now):
        reading = snapshot["roles"][ROLES["outdoor_temperature_forecast"].label]
        entity_id = reading["entity_id"]
        if not reading["usable"] or not entity_id.startswith("weather."):
            return {}
        state = self.hass.states.get(entity_id)
        key = (entity_id, state.attributes.get("temperature_unit", self.hass.config.units.temperature_unit))
        cache = self._weather_cache if self._weather_cache and self._weather_cache[0] == key else None
        if (
            self._weather_task is None and (cache is None or now >= cache[1])
            and self.hass.services.has_service("weather", "get_forecasts")
        ):
            self._weather_task = self._entry.async_create_background_task(
                self.hass, self._refresh_weather(key), "LAHEMS2 outdoor forecast", eager_start=False,
            )
        return cache[2] if cache else {}

    async def _refresh_weather(self, key):
        entity_id, unit = key
        try:
            async with timeout(15):
                response = await self.hass.services.async_call(
                    "weather", "get_forecasts", {"entity_id": entity_id, "type": "hourly"},
                    blocking=True, return_response=True,
                )
            values = hourly_outdoor_temperature(response, entity_id, unit)
        except (HomeAssistantError, TimeoutError):
            _LOGGER.debug("Hourly weather forecast unavailable for %s", entity_id, exc_info=True)
            values = {}
        finally:
            self._weather_task = None
        self._weather_cache = (key, utcnow() + timedelta(minutes=15 if values else 2), values)
        self._refresh()

    def _native_solar(self, now):
        selected = {
            entry_id for binding in self.profile.get(BINDINGS, {}).get("solar_forecast", ())
            if (entry_id := self._inputs.native_solar_entry(binding))
        }
        due = {entry_id for entry_id in selected if self._solar_cache.get(entry_id, (now,))[0] <= now}
        if due and self._solar_task is None and self.hass.services.has_service("forecast_solar", "get_forecast"):
            self._solar_task = self._entry.async_create_background_task(
                self.hass, self._refresh_solar(due), "LAHEMS2 solar forecast", eager_start=False,
            )
        return {
            entry_id: self._solar_cache[entry_id][1] for entry_id in selected & self._solar_cache.keys()
        }

    def fresh_fleet_offers(self):
        """Re-read sensors for an explicit dispatch request."""
        snapshot, previews, now = self._fresh_fleet_inputs()
        return fleet_offers(self.hass, self.profile, snapshot, previews, now)

    def fresh_fleet_test(self, mode):
        """Check the same inputs while retaining diagnostics for commissioning."""
        snapshot, previews, now = self._fresh_fleet_inputs()
        return fleet_test_report(self.hass, self.profile, snapshot, previews, mode, now)

    def _fresh_fleet_inputs(self):
        snapshot = self._inputs.snapshot(self.profile)
        now = utcnow()
        previews = preview_dispatch(snapshot, self._plan, self.profile.get(SETTINGS, {}), now)
        return snapshot, previews, now

    async def _refresh_solar(self, entries):
        async def read(entry_id):
            try:
                async with timeout(15):
                    data = await self.hass.services.async_call(
                        "forecast_solar", "get_forecast", {"config_entry": entry_id, "resolution": "hourly"},
                        blocking=True, return_response=True,
                    )
                return hourly_solar_power(data)
            except (HomeAssistantError, TimeoutError):
                _LOGGER.debug("Forecast.Solar data unavailable for %s", entry_id, exc_info=True)
                return {}

        try:
            rows = await gather(*(read(entry_id) for entry_id in entries))
        finally:
            self._solar_task = None
        now = utcnow()
        for entry_id, values in zip(entries, rows, strict=True):
            self._solar_cache[entry_id] = (now + timedelta(minutes=15 if values else 2), values)
        self._refresh()

    def _thermal_context(self, snapshot, now):
        settings = self.profile.get(SETTINGS, {})
        if not settings.get(HEAT_SHIFT):
            return None, None
        if "recorder" not in self.hass.config.components:
            return None, "Room temperature forecasting needs Home Assistant Recorder."
        indoor = snapshot["active_indoor_temperature"]
        roles = snapshot["roles"]
        outdoor = roles[ROLES["outdoor_temperature"].label]
        pump = roles[ROLES["heat_pump_power"].label]
        thermostat = roles[ROLES["thermostat"].label]
        if not indoor or not outdoor["usable"] or not pump["usable"]:
            return None, "Choose usable room and outdoor sensors and a power meter for the space-heating heat pump."
        indoor_c = celsius(indoor["reading"], indoor["unit"])
        outdoor_c = celsius(outdoor["reading"], outdoor["unit"])
        power = watts(pump["reading"], pump["unit"])
        target = celsius(thermostat.get("comfort_target"), thermostat.get("comfort_target_unit"))
        tolerance = numeric_value(settings.get(COMFORT_TOLERANCE, DEFAULT_TOLERANCE))
        if (
            None in (indoor_c, outdoor_c, power, target, tolerance)
            or not 0 <= indoor_c <= 45 or not -60 <= outdoor_c <= 55 or not 0 <= power <= 30000
            or not 5 <= target <= 35 or not 0.1 <= tolerance <= 2
            or thermostat["reading"] not in {"heat", "heat_cool", "auto"}
        ):
            return None, "Check space-heating measurements, thermostat mode, and the comfort tolerance."
        reported = timestamp(pump.get("last_reported"))
        if reported is None or now - reported > timedelta(minutes=15):
            return None, "The space-heating power reading is older than 15 minutes."
        source_ids = (indoor["entity_id"], outdoor["entity_id"], pump["entity_id"])
        if snapshot["pellet_stove"]:
            relay = roles[ROLES[RELAY].label]
            if not relay["usable"] or relay["reading"] != "off":
                return None, "Room forecasting needs the configured pellet heat request to be available and off."
            source_ids += (relay["entity_id"],)
        if len(set(source_ids)) != len(source_ids):
            return None, "Choose separate room, outdoor and space-heating power sources."
        cached = self._thermal_cache.get(source_ids)
        if cached is None or now >= cached[0]:
            if self._thermal_task is None:
                self._thermal_task = self._entry.async_create_background_task(
                    self.hass, self._calibrate(now, source_ids), "LAHEMS2 room temperature model", eager_start=False,
                )
            return None, "Checking recent Recorder history for room cooling and heat-pump response."
        _, model, note = cached
        context = (model, indoor_c, outdoor_c, power, target, tolerance) if model else None
        return context, note

    async def _calibrate(self, now, source_ids):
        """Read existing history occasionally and retain only fitted model parameters."""
        model = None
        note = "Recorder history needs more usable heating and cooling periods, or the temperature model did not validate."
        try:
            model = await async_fit_from_history(self.hass, now, source_ids)
        except Exception:
            _LOGGER.exception("Unable to read Recorder history for the LAHEMS2 room temperature model")
            note = "Recorder history could not be read for the configured space-heating sources."
        finally:
            self._thermal_task = None
        next_check = now + (timedelta(hours=6) if model else timedelta(minutes=30))
        self._thermal_cache[source_ids] = (next_check, model, None if model else note)
        self._refresh()

    async def _calculate_plan(self):
        """Coalesce updates and discard results for superseded input sets."""
        try:
            while (request := self._plan_request) is not None:
                try:
                    result = await self.hass.async_add_executor_job(compare_strategies, *request)
                except Exception:
                    _LOGGER.exception("Unable to calculate the LAHEMS2 shadow plan")
                    result = {"status": "Unavailable", "reason": "Could not calculate the proposal."}
                if request == self._plan_request:
                    self._plan = result
                    now = utcnow()
                    snapshot = self.data["snapshot"]
                    self._publish_snapshot({
                        **self.data, "shadow_plan": result,
                        "battery_coordination": preview_dispatch(snapshot, result, self.profile.get(SETTINGS, {}), now),
                    }, now)
                    try:
                        if snapshot["energy"]["batteries"]:
                            await self.battery_recorder.async_freeze(result, snapshot["energy"], now)
                    except HomeAssistantError:
                        _LOGGER.exception("Unable to store the LAHEMS2 battery forecast")
                    if request == self._plan_request:
                        return
        finally:
            self._plan_task = None

    async def _compare_battery_forecasts(self, energy, now):
        try:
            self._battery_review = await self.battery_recorder.async_compare(energy, now)
        except Exception:
            _LOGGER.exception("Unable to read Recorder for LAHEMS2 battery forecast review")
            return
        finally:
            self._battery_review_task = None
        self.data = {**self.data, "battery_review": self._battery_review}
        self._send_snapshot()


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


class ConfiguredInput(CoordinatorEntity[SnapshotCoordinator], SensorEntity):
    """Show a configured source value without taking ownership of its entity."""

    _attr_has_entity_name = True
    _unrecorded_attributes = frozenset({"last_reported", "max_age_minutes"})

    def __init__(self, coordinator, entry, key, label, role, group, name, binding):
        super().__init__(coordinator)
        self._label = label
        self._numeric = role.numeric
        self._attr_name = role.label if key.startswith("battery_") else label
        self._attr_device_info = _device_info(entry, group, name)
        self._attr_unique_id = (
            f"{entry.entry_id}_configured_input_{group}_{key}_{_binding_key(binding)}"
        )

    @property
    def available(self):
        """Return if the sensor is available."""
        reading = self.coordinator.data["snapshot"]["roles"][self._label]
        # Check if the source entity is unavailable or unknown
        entity_id = reading.get("entity_id")
        if entity_id:
            source_state = self.hass.states.get(entity_id)
            if source_state and source_state.state in ("unavailable", "unknown"):
                return False
        return super().available and reading["status"] not in ("unavailable", "unknown")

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
        self._attr_device_info = _device_info(entry, "pellet_stove", "Pellet stove")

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
        self._attr_device_info = _device_info(entry, "wood_stove", "Wood stove")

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
            **{key: value for key, value in data["snapshot"]["energy"].items() if key not in _ENERGY_DETAILS},
            "mode": operating_mode_label(self.coordinator.profile),
            "live_mode": live_mode_enabled(self.coordinator.profile),
        }
