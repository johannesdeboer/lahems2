"""Build the shared LAHEMS2 snapshot and keep it fresh."""

import logging
from asyncio import gather, timeout
from datetime import timedelta

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.debounce import Debouncer
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.helpers.event import async_track_state_change_event, async_track_time_interval
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator
from homeassistant.util.dt import get_time_zone, utcnow

from .battery_control import battery_controls
from .battery_coordination import preview_dispatch
from .battery_recorder import BatteryRecorder
from .battery_review import RECORDER_SETTLE
from .const import (
    AREA, BACKUP_METER_ROLES, BATTERIES, BINDINGS, FRESHNESS_DEFAULTS, PHASE_METER_MAX_AGE, PHASE_METER_ROLES,
    DOMAIN, FLEET_LEASE, RELAY, ROLES, SETTINGS, live_mode_enabled,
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

ENERGY_DETAILS = frozenset({
    "external_ev_schedule", "batteries", "phase_diagnostics", "battery_schedules", "battery_controls",
})
_LOGGER = logging.getLogger(__name__)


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
        self._entry.async_on_unload(self._clear_repairs)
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
    def _clear_repairs(self) -> None:
        for key in ("stale_live_inputs", "missing_recorder", "removed_entities"):
            ir.async_delete_issue(self.hass, DOMAIN, f"{key}_{self._entry.entry_id}")

    def _update_repairs(self, readings: dict) -> None:
        """Report snapshot problems without changing the operating mode."""
        stale = []
        removed = set()
        for _, label, role, binding, _ in input_bindings(self.profile):
            if not binding:
                continue
            reading = readings[label]
            if reading["status"] in {"Entity removed", "Entity missing"}:
                removed.add(reading["entity_id"])
            elif role.required and reading["status"] == "Stale reading":
                stale.append(label)

        for key, active, placeholders in (
            ("stale_live_inputs", live_mode_enabled(self.profile) and stale, {"inputs": ", ".join(stale)}),
            ("missing_recorder", "recorder" not in self.hass.config.components, None),
            ("removed_entities", removed, {"entities": ", ".join(sorted(removed))}),
        ):
            issue_id = f"{key}_{self._entry.entry_id}"
            if active:
                ir.async_create_issue(
                    self.hass, DOMAIN, issue_id, config_entry_id=self._entry.entry_id,
                    is_fixable=False, severity=ir.IssueSeverity.WARNING,
                    translation_key=key, translation_placeholders=placeholders,
                )
            else:
                ir.async_delete_issue(self.hass, DOMAIN, issue_id)

    @callback
    def _refresh(self) -> None:
        snapshot = self._inputs.snapshot(self.profile)
        self._update_repairs(snapshot["roles"])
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
                **{key: energy[key] for key in ENERGY_DETAILS if key in energy},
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

    def battery_names(self) -> list[str]:
        """Return the display names of the configured batteries."""
        return self._inputs.battery_names(self.profile.get(BATTERIES, []))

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



type Lahems2ConfigEntry = ConfigEntry[SnapshotCoordinator]
