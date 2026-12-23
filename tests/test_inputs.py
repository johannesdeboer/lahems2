"""Exercise input reading, suggestions and planning requests against HA registries."""

from datetime import timedelta
from types import SimpleNamespace

from homeassistant.helpers import entity_registry as er
from homeassistant.util.dt import utcnow
from pytest_homeassistant.common import MockConfigEntry

from custom_components.lahems2.const import BATTERIES, BATTERY_ROLES, BINDINGS, ROLES, SETTINGS
from custom_components.lahems2.energy import QUARTER, quarter_start_at_or_after
from custom_components.lahems2.inputs import Inputs

POWER = {"device_class": "power", "unit_of_measurement": "W"}
EUR = {"unit_of_measurement": "EUR/kWh"}


def quarters(start, field, value, count=96):
    return [
        {"start": (start + i * QUARTER).isoformat(), "end": (start + (i + 1) * QUARTER).isoformat(), field: value}
        for i in range(count)
    ]


def energy(**values):
    return {"batteries": [], "ev_connected": None, "external_ev_schedule": None,
            "import_limit_w": 10000, "export_limit_w": 10000} | values


def plan(inputs, bindings, *, settings=None, snapshot_energy=None, roles=None, now=None, **kwargs):
    profile = {BINDINGS: bindings, SETTINGS: settings or {}}
    snapshot = {"energy": snapshot_energy or energy(), "pellet_stove": None, "roles": roles or {}}
    return inputs.planning_inputs(profile, snapshot, now or utcnow(), "EUR", **kwargs)


def forecasts(hass, start, *, demand=True):
    """Set a demand forecast and tariffs; return their bindings."""
    inputs = Inputs(hass)
    hass.states.async_set("sensor.demand_plan", "ok", {"intervals": quarters(start, "power_w", 500)})
    for kind in ("import", "export"):
        hass.states.async_set(f"sensor.{kind}_price", "0.2", EUR | {"intervals": quarters(start, "price_per_kwh", 0.2)})
    bindings = {key: inputs.bind(f"sensor.{key}") for key in ("import_price", "export_price")}
    if demand:
        bindings["demand_forecast"] = inputs.bind("sensor.demand_plan")
    return bindings


async def test_battery_names_resolve_repeated_suffixes(hass):
    """Keep generated battery names unique when a name already holds a suffix."""
    batteries = []
    for index, name in enumerate(("Store · 2", "Store", "Store"), 1):
        hass.states.async_set(f"sensor.battery_{index}", "0", POWER | {"friendly_name": name})
        batteries.append({BINDINGS: {"battery_power": {"entity_id": f"sensor.battery_{index}"}}})
    assert Inputs(hass).battery_names(batteries) == ["LAHEMS Store · 2", "LAHEMS Store · 2 · 2", "LAHEMS Store · 3"]


async def test_energy_suggestions_skip_ambiguous_sources(hass):
    """Reject price sensors without tariff words, solar sensors without forecasts and export meters."""
    hass.states.async_set("sensor.electricity_import", "1")
    hass.states.async_set("sensor.grid_export_power", "1", POWER)
    hass.states.async_set("sensor.grid_power", "1", POWER)
    hass.states.async_set("sensor.solar_power", "1", POWER)
    hass.states.async_set("sensor.pv_power", "1", POWER)
    assert Inputs(hass).energy_suggestions() == {
        "grid_meter": "sensor.grid_power",
        "pv_power": ["sensor.pv_power", "sensor.solar_power"],
    }


async def test_bind_keeps_previous_binding_for_missing_entity(hass):
    previous = {"entity_id": "sensor.gone", "registry_id": "abc", "area": None}
    assert Inputs(hass).bind("sensor.gone", previous) is previous


async def test_native_solar_entry_requires_matching_forecast_solar_entity(hass):
    entry = MockConfigEntry(domain="forecast_solar")
    entry.add_to_hass(hass)
    registry = er.async_get(hass)
    native = registry.async_get_or_create("sensor", "forecast_solar", "power", config_entry=entry)
    other = registry.async_get_or_create("sensor", "other", "power")
    inputs = Inputs(hass)
    assert inputs.native_solar_entry(inputs.bind(native.entity_id)) == entry.entry_id
    assert inputs.native_solar_entry({"entity_id": native.entity_id}) == entry.entry_id
    assert inputs.native_solar_entry(inputs.bind(other.entity_id)) is None


async def test_reading_reports_rename_and_data_problems(hass):
    """Explain renamed, unknown, mistyped and out-of-range readings."""
    registry = er.async_get(hass)
    entry = registry.async_get_or_create("sensor", "test", "grid", suggested_object_id="old_grid")
    inputs = Inputs(hass)
    binding = inputs.bind(entry.entity_id)
    registry.async_update_entity(entry.entity_id, new_entity_id="sensor.new_grid")
    hass.states.async_set("sensor.new_grid", "100", POWER)
    renamed = inputs.reading("grid_meter", ROLES["grid_meter"], binding)
    assert renamed["status"] == "Entity renamed"
    assert renamed["previous_entity_id"] == "sensor.old_grid"

    hass.states.async_set("sensor.new_grid", "unknown", POWER)
    assert inputs.reading("grid_meter", ROLES["grid_meter"], binding)["status"] == "Unknown"

    hass.states.async_set("sensor.room", "20", {"device_class": "temperature"})
    assert inputs.reading("grid_meter", ROLES["grid_meter"], {"entity_id": "sensor.room"})["status"] == (
        "Unexpected entity type"
    )
    hass.states.async_set("sensor.meter", "abc", POWER)
    assert inputs.reading("grid_meter", ROLES["grid_meter"], {"entity_id": "sensor.meter"})["status"] == (
        "Invalid reading"
    )
    hass.states.async_set("sensor.meter", "230", {"unit_of_measurement": "V"})
    assert inputs.reading("phase_l1_power", ROLES["phase_l1_power"], {"entity_id": "sensor.meter"})["status"] == (
        "Invalid reading"
    )
    hass.states.async_set("sensor.meter", "-5", POWER)
    assert inputs.reading("phase_l1_import", ROLES["phase_l1_import"], {"entity_id": "sensor.meter"})["status"] == (
        "Invalid reading"
    )


def history_roles(**statuses):
    labels = {
        "grid": ROLES["grid_meter"].label,
        "pv": f"{ROLES['pv_power'].label} 1",
        "battery": f"Battery 1 · {BATTERY_ROLES['battery_power'].label}",
        "ev": ROLES["ev_power"].label,
        "heat": ROLES["heat_pump_power"].label,
    }
    return {
        label: {"status": statuses.get(name, "Available"), "entity_id": f"sensor.{name}"}
        for name, label in labels.items()
    }


async def test_demand_history_sources_follow_flow_directions(hass):
    """Combine grid, PV, battery and EV power with the live balance signs."""
    inputs = Inputs(hass)
    bindings = dict.fromkeys(("grid_meter", "pv_power", "ev_power"), {})
    profile = {BINDINGS: bindings, SETTINGS: {"grid_positive_export": True, "ev_positive_discharge": True},
               BATTERIES: [{"power_sign": "positive_discharge"}]}
    assert inputs.demand_history_sources(profile, {"roles": history_roles()}) == (
        (("sensor.grid", -1, False), ("sensor.pv", 1, True), ("sensor.battery", 1, False), ("sensor.ev", 1, False)),
        "sensor.heat",
    )
    profile[SETTINGS] = {}
    profile[BATTERIES] = [{}]
    household, _ = inputs.demand_history_sources(profile, {"roles": history_roles()})
    assert [row[1] for row in household] == [1, 1, -1, -1]


async def test_demand_history_sources_drop_incomplete_balances(hass):
    inputs = Inputs(hass)
    removed = {BINDINGS: {}, SETTINGS: {}}
    assert inputs.demand_history_sources(removed, {"roles": history_roles(grid="Entity removed")}) == (
        (), "sensor.heat",
    )
    forecast_only = {BINDINGS: {"solar_forecast": [{}], "heat_pump_demand_forecast": {}}, SETTINGS: {}}
    assert inputs.demand_history_sources(forecast_only, {"roles": history_roles()}) == ((), None)
    learned = {BINDINGS: {"demand_forecast": {}}, SETTINGS: {}}
    assert inputs.demand_history_sources(learned, {"roles": history_roles(heat="Entity missing")}) == ((), None)


async def test_planning_waits_for_recorded_power_meters(hass):
    """Explain what household demand learning still needs."""
    hass.config.components.add("recorder")
    inputs = Inputs(hass)
    roles = history_roles(grid="Not configured") | {ROLES["grid_meter"].label: {"status": "Not configured", "entity_id": None}}
    assert plan(inputs, {}, roles=roles)[0] == "Waiting for power meters"
    assert plan(inputs, {"grid_meter": {}}, roles=history_roles())[0] == "Learning household demand"


async def test_planning_reads_tariffs_strictly(hass):
    """Ignore removed, wrongly priced tariffs and decode native ENTSO-e prices."""
    now = utcnow()
    start = quarter_start_at_or_after(now)
    bindings = forecasts(hass, start)
    inputs = Inputs(hass)
    assert plan(inputs, bindings, now=now)[0] == "Calculating"

    removed = bindings | {"import_price": {"entity_id": "sensor.import_price", "registry_id": "missing"}}
    assert plan(inputs, removed, now=now)[0] == "Waiting for forecasts"

    hass.states.async_set("sensor.export_price", "20", {"unit_of_measurement": "ct/kWh"})
    assert plan(inputs, bindings, now=now)[0] == "Waiting for forecasts"

    entsoe = er.async_get(hass).async_get_or_create("sensor", "entsoe", "price", suggested_object_id="entsoe")
    prices = [{"time": (start + i * QUARTER).isoformat(), "price": 0.1} for i in range(96)]
    hass.states.async_set(entsoe.entity_id, "0.1", EUR | {"prices": prices})
    status, _, request = plan(inputs, bindings | {"export_price": inputs.bind(entsoe.entity_id)}, now=now)
    assert status == "Calculating"
    assert request[0][0].export_price == 0.1


async def test_planning_needs_solar_forecasts(hass):
    """Wait for a PV forecast and for selected Forecast.Solar series."""
    now = utcnow()
    start = quarter_start_at_or_after(now)
    bindings = forecasts(hass, start)
    inputs = Inputs(hass)
    assert plan(inputs, bindings | {"pv_power": [{}]}, now=now)[1] == (
        "Select a PV forecast for the configured solar production."
    )
    entry = MockConfigEntry(domain="forecast_solar")
    entry.add_to_hass(hass)
    native = er.async_get(hass).async_get_or_create("sensor", "forecast_solar", "power", config_entry=entry)
    hass.states.async_set("sensor.pv_plan", "ok", {"intervals": quarters(start, "power_w", 300)})
    solar = bindings | {"solar_forecast": [inputs.bind(native.entity_id), inputs.bind("sensor.pv_plan")]}
    assert plan(inputs, solar, now=now)[1] == "Waiting for the selected Forecast.Solar series in Home Assistant."
    series = {start + i * QUARTER: 200 for i in range(96)}
    status, _, request = plan(inputs, solar, now=now, native_solar={entry.entry_id: series})
    assert status == "Calculating"
    assert request[0][0].pv_w == 500


async def test_planning_waits_for_battery_and_ev_inputs(hass):
    now = utcnow()
    bindings = forecasts(hass, quarter_start_at_or_after(now))
    inputs = Inputs(hass)
    assert plan(inputs, bindings, snapshot_energy=energy(batteries=[{}]), now=now)[0] == "Waiting for battery inputs"
    assert plan(inputs, bindings | {"ev_power": {}}, now=now)[0] == "Waiting for EV connection"


async def test_planning_checks_phase_limits(hass):
    """Require complete limits and known phases before a phase-aware plan."""
    now = utcnow()
    start = quarter_start_at_or_after(now)
    bindings = forecasts(hass, start)
    inputs = Inputs(hass)
    limits = {"phase_import_limit_w": 5000, "phase_export_limit_w": 5000}
    assert plan(inputs, bindings, settings={"phase_import_limit_w": 5000}, now=now)[0] == "Phase limits incomplete"
    battery = {"capacity_kwh": 10, "soc_percent": 50, "reserve_percent": 10, "charge_limit_w": 3000,
               "discharge_limit_w": 3000, "phase": None}
    assert plan(inputs, bindings, settings=limits, snapshot_energy=energy(batteries=[battery]), now=now)[0] == (
        "Battery phase unknown"
    )
    ev = bindings | {"ev_connected": {}}
    assert plan(inputs, ev, settings=limits, snapshot_energy=energy(ev_connected=True), now=now)[0] == (
        "EV phase unknown"
    )

    status, _, request = plan(inputs, bindings, settings=limits, now=now)
    assert status == "Calculating"
    assert request[0][0].phase_grid_w == (0.0, 0.0, 0.0)
    assert request[0][0].phase_distribution_unknown

    ev_plan = quarters(start, "power_w", 300)
    status, _, request = plan(inputs, ev, settings=limits | {"ev_phase": "l2"}, now=now,
                              snapshot_energy=energy(ev_connected=True, external_ev_schedule=ev_plan))
    assert request[0][0].phase_grid_w == (0.0, 300.0, 0.0)

    phased = bindings | {"phase_net_forecast": inputs.bind("sensor.phase_plan")}
    hass.states.async_set("sensor.phase_plan", "ok", {"intervals": []})
    assert plan(inputs, phased, settings=limits, now=now)[0] == "Waiting for phase forecasts"
    rows = [{"start": start.isoformat(), "end": (start + QUARTER).isoformat(), "l1_w": 100, "l2_w": 0, "l3_w": 0}]
    hass.states.async_set("sensor.phase_plan", "ok", {"intervals": rows})
    status, _, request = plan(inputs, phased, settings=limits, now=now)
    assert status == "Calculating"
    assert [slot.phase_grid_w for slot in request[0]] == [(100.0, 0.0, 0.0)]


async def test_planning_uses_weather_forecast_for_thermal_scenario(hass):
    """Skip the thermal scenario when the weather forecast has no matching quarter."""
    now = utcnow()
    start = quarter_start_at_or_after(now)
    bindings = forecasts(hass, start)
    inputs = Inputs(hass)
    hass.states.async_set("sensor.heat_plan", "ok", {"intervals": quarters(start, "power_w", 100)})
    bindings |= {"heat_pump_demand_forecast": inputs.bind("sensor.heat_plan"),
                 "outdoor_temperature_forecast": {"entity_id": "weather.home"}}
    model = SimpleNamespace(step=lambda *args: 20.0)
    context = (model, 20.0, 5.0, 1000.0, 21.0, 0.5)
    status, _, request = plan(inputs, bindings, now=now, thermal_context=context, weather_forecast={})
    assert status == "Calculating"
    assert request[7] is None
    status, _, request = plan(inputs, bindings, now=now, thermal_context=context,
                              weather_forecast={start + i * QUARTER: 4.0 for i in range(96)})
    assert request[7].outdoor_c[0] == 4.0
    assert request[7].outdoor_source == "Outdoor forecast"


async def test_planning_ignores_late_slots_without_demand(hass):
    now = utcnow()
    start = quarter_start_at_or_after(now)
    bindings = forecasts(hass, start, demand=False)
    history = {start + i * QUARTER: 400 for i in range(4)}
    status, _, request = plan(Inputs(hass), bindings, now=now, household_history=history)
    assert status == "Calculating"
    assert len(request[0]) == 4
    assert request[0][-1].start == start + timedelta(minutes=45)
