"""Cover the setup and Configure branches that the milestone scenarios skip."""

from copy import deepcopy
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from homeassistant import config_entries
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import area_registry as ar, device_registry as dr, entity_registry as er
from homeassistant.helpers.translation import async_get_translations
from pytest_homeassistant.common import MockConfigEntry

from custom_components.lahems2.battery_control import CONTROL
from custom_components.lahems2.const import (
    AREA, BACKUP, BATTERIES, BINDINGS, DOMAIN, PRIMARY, SETTINGS, TARIFF_MAX_AGE, TEMPERATURE_MAX_AGE,
)
from custom_components.lahems2.fleet_dispatch import FLEET
from custom_components.lahems2.inputs import Inputs
from test_milestone import (
    GRID, THERMOSTAT, UNASSIGNED, choose, finish_meter_review, household, immediate_snapshot_updates, submit,
)

__all__ = ["household", "immediate_snapshot_updates"]  # pytest finds the imported fixtures by name

BATTERY = {
    "battery_soc": "sensor.battery_state_of_charge",
    "capacity": 5, "charge_limit": 1500, "discharge_limit": 1000, "reserve": 20,
    "power_sign": "positive_charge",
}


@pytest.fixture(autouse=True)
async def unload_entries(hass):
    """Stop the refresh timers of entries a finished flow created or reloaded."""
    yield
    await hass.async_block_till_done()
    for entry in hass.config_entries.async_entries(DOMAIN):
        await hass.config_entries.async_unload(entry.entry_id)


async def step(manager, result, values):
    """Call the current step without the form schema.

    The frontend's selectors already reject these values; this checks the
    server-side validation behind them.
    """
    flow = manager._progress[result["flow_id"]]
    return await getattr(flow, f"async_step_{result['step_id']}")(values)


def suggested(result):
    return {key.schema: key.description.get("suggested_value") for key in result["data_schema"].schema if key.description}


def energy_prefs(**prefs):
    return patch(
        "custom_components.lahems2.sources.async_get_manager", return_value=SimpleNamespace(data=prefs),
    )


def add_entry(hass, bindings=None, settings=None, batteries=()):
    inputs = Inputs(hass)
    entry = MockConfigEntry(domain=DOMAIN, data={
        BINDINGS: {key: inputs.bind(entity_id) for key, entity_id in (bindings or {}).items()},
        SETTINGS: settings or {},
        BATTERIES: [
            {**BATTERY, BINDINGS: {key: inputs.bind(entity_id) for key, entity_id in battery.items()}}
            for battery in batteries
        ],
    })
    entry.add_to_hass(hass)
    return entry


async def test_setup_rejects_invalid_values_and_adds_two_batteries(hass, household):
    indoor = household[1]["living_room_air"]
    entry = MockConfigEntry(domain="test")
    entry.add_to_hass(hass)
    device = dr.async_get(hass).async_get_or_create(
        config_entry_id=entry.entry_id, identifiers={("test", "pack")},
        manufacturer="EcoFlow", model="Stream AC",
    )
    proposed = er.async_get(hass).async_get_or_create(
        "sensor", "ecoflow_cloud", "pack-powGetBpCms", device_id=device.id,
    ).entity_id
    hass.states.async_set(proposed, "0", {"device_class": "power", "unit_of_measurement": "W"})
    second_power = "sensor.second_battery_power"
    schedule = "sensor.battery_schedule"
    hass.states.async_set(second_power, "0", {"device_class": "power", "unit_of_measurement": "W"})
    hass.states.async_set(schedule, "active")
    setup = hass.config_entries.flow
    result = await setup.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    result = await submit(setup, result, "area", {AREA: "missing_area"})
    assert result["errors"] == {AREA: "invalid_area"}
    result = await submit(setup, result, "area", {})

    result = await submit(setup, result, "temperatures", {PRIMARY: "sensor.not_there"})
    assert result["errors"] == {PRIMARY: "invalid_entity"}
    result = await submit(setup, result, "temperatures", {PRIMARY: indoor, BACKUP: indoor})
    assert result["errors"] == {BACKUP: "duplicate_temperature"}
    result = await step(setup, result, {PRIMARY: indoor, TEMPERATURE_MAX_AGE: 0})
    assert result["errors"] == {TEMPERATURE_MAX_AGE: "invalid_number"}
    result = await submit(setup, result, "temperatures", {PRIMARY: indoor})

    result = await step(setup, result, {"thermostat": THERMOSTAT, "pellet_budget": -1})
    assert result["errors"] == {"pellet_budget": "invalid_number"}
    result = await submit(setup, result, "heat", {"thermostat": THERMOSTAT})

    result = await step(setup, result, {"grid_meter": GRID, TARIFF_MAX_AGE: 0, "import_limit_w": -1})
    assert result["errors"] == {TARIFF_MAX_AGE: "invalid_number", "import_limit_w": "invalid_number"}
    result = await submit(setup, result, "energy", {
        "grid_meter": GRID, "ev_power": "sensor.ev_power", "import_limit_w": 5000, "add_battery": True,
    })

    assert suggested(result)["battery_power"] == proposed
    assert proposed in result["description_placeholders"]["suggestions"]
    result = await submit(setup, result, "battery", {})
    assert result["errors"] == {
        "battery_power": "required_entity", "battery_soc": "required_entity", "capacity": "invalid_number",
        "charge_limit": "invalid_number", "discharge_limit": "invalid_number", "reserve": "invalid_number",
        "power_sign": "required_setting",
    }
    result = await submit(setup, result, "battery", {**BATTERY, "battery_power": "sensor.ev_power"})
    assert result["errors"] == {"battery_power": "storage_used_for_ev"}
    result = await submit(setup, result, "battery", {
        **BATTERY, "battery_power": "sensor.battery_power", "battery_schedule": schedule,
        "schedule_minutes": "15", "schedule_sign": "positive_discharge", "add_another": True,
    })
    assert result["description_placeholders"]["number"] == "2"
    assert not suggested(result).get("battery_power")
    result = await submit(setup, result, "battery", {
        **BATTERY, "battery_power": "sensor.battery_power", "battery_schedule": schedule,
    })
    assert result["errors"] == {
        "battery_power": "duplicate_battery", "battery_schedule": "duplicate_battery_schedule",
    }
    result = await submit(setup, result, "battery", {**BATTERY, "battery_power": second_power})
    result = await submit(setup, result, "review", {})
    assert result["type"] == FlowResultType.CREATE_ENTRY
    first, second = result["data"][BATTERIES]
    assert first[BINDINGS]["battery_power"]["entity_id"] == "sensor.battery_power"
    assert CONTROL not in first
    assert (first["schedule_minutes"], first["schedule_sign"]) == ("15", "positive_discharge")
    assert "schedule_minutes" not in second
    assert result["data"][SETTINGS]["import_limit_w"] == 5000


async def test_area_without_sensors_skips_the_room_choice(hass, household):
    attic = ar.async_get(hass).async_create("Attic")
    entry = add_entry(hass, {PRIMARY: UNASSIGNED, "grid_meter": GRID})
    manager = hass.config_entries.options
    result = await choose(manager, entry, "area")
    result = await submit(manager, result, "area", {AREA: attic.id})
    assert result["step_id"] == "temperatures"
    manager.async_abort(result["flow_id"])


async def test_energy_import_skips_unchanged_and_vanished_sources(hass, household):
    solar = "sensor.solar_power"
    hass.states.async_set(solar, "500", {"device_class": "power", "unit_of_measurement": "W"})
    entry = add_entry(hass, {PRIMARY: UNASSIGNED, "grid_meter": GRID})
    saved = deepcopy(dict(entry.data))
    manager = hass.config_entries.options
    prefs = {"energy_sources": [{"type": "grid", "stat_rate": GRID}, {"type": "solar", "stat_rate": solar}]}
    with energy_prefs(**prefs):
        result = await choose(manager, entry, "energy_import")
        changes = result["description_placeholders"]["changes"]
        assert solar in changes and GRID not in changes
        result = await submit(manager, result, "energy_import", {})
        assert result["type"] == FlowResultType.MENU

        result = await manager.async_configure(result["flow_id"], {"next_step_id": "energy_import"})
        hass.states.async_remove(solar)
        result = await submit(manager, result, "energy_import", {"sections": ["solar"]})
        assert result["errors"] == {"sections": "invalid_source"}
    manager.async_abort(result["flow_id"])
    assert entry.data == saved


async def test_heating_source_offers_energy_meters_and_checks_choices(hass, household):
    power, energy = "sensor.heat_pump_power", "sensor.heat_pump_energy"
    hass.states.async_set(power, "900", {"device_class": "power", "unit_of_measurement": "W"})
    hass.states.async_set(energy, "12", {"device_class": "energy", "unit_of_measurement": "kWh"})
    entry = add_entry(hass, {PRIMARY: UNASSIGNED, "thermostat": THERMOSTAT, "grid_meter": GRID})
    manager = hass.config_entries.options
    with energy_prefs(device_consumption=[{"stat_consumption": energy, "stat_rate": power, "name": "Heat pump"}]):
        result = await choose(manager, entry, "heating_source")
        assert "energy_meter" in {key.schema for key in result["data_schema"].schema}
        result = await submit(manager, result, "heating_source", {"device": "missing_device"})
        assert result["errors"] == {"device": "invalid_source"}
        result = await step(manager, result, {"energy_meter": "sensor.other"})
        assert result["errors"] == {"energy_meter": "invalid_source"}
        result = await submit(manager, result, "heating_source", {"energy_meter": energy})
        assert result["step_id"] == "heat"
        assert power in result["description_placeholders"]["suggestions"]
    manager.async_abort(result["flow_id"])


async def test_grid_solar_and_wood_stove_sections(hass, household):
    solar = "sensor.solar_power"
    hass.states.async_set(solar, "500", {"device_class": "power", "unit_of_measurement": "W"})
    entry = add_entry(hass, {PRIMARY: UNASSIGNED, "grid_meter": GRID})
    manager = hass.config_entries.options
    with energy_prefs():
        result = await choose(manager, entry, "grid")
        result = await submit(manager, result, "grid", {"grid_meter": GRID, "phase_import_limit_w": 5000})
        assert result["errors"] == dict.fromkeys(
            ("import_limit_w", "export_limit_w", "phase_export_limit_w"), "required_setting",
        )
        result = await step(manager, result, {"grid_meter": GRID, TARIFF_MAX_AGE: 0})
        assert result["errors"] == {TARIFF_MAX_AGE: "invalid_number"}
        manager.async_abort(result["flow_id"])

        result = await choose(manager, entry, "wood_stove")
        result = await submit(manager, result, "wood_stove", {"wood_price_per_kg": 0.3})
        assert result["errors"] == {"wood_useful_heat_kwh_per_kg": "required_setting"}
        manager.async_abort(result["flow_id"])

        result = await choose(manager, entry, "solar")
        result = await submit(manager, result, "solar", {"pv_power": [solar]})
    assert result["type"] == FlowResultType.CREATE_ENTRY
    assert [binding["entity_id"] for binding in entry.data[BINDINGS]["pv_power"]] == [solar]


async def test_meter_steps_reject_duplicates_and_return_to_edit(hass, household):
    net = "sensor.phase_net_power"
    hass.states.async_set(net, "100", {"device_class": "power", "unit_of_measurement": "W"})
    entry = add_entry(hass, {"grid_meter": GRID})
    saved = deepcopy(dict(entry.data))
    manager = hass.config_entries.options
    with energy_prefs():
        result = await choose(manager, entry, "phase_meter_device")
        result = await submit(manager, result, "phase_meter_device", {"device": "missing_device"})
        assert result["errors"] == {"device": "invalid_source"}
        result = await submit(manager, result, "phase_meter_device", {})
        result = await submit(manager, result, "meter_power_modes", {"l1": "net", "l2": "none", "l3": "none"})
        result = await submit(manager, result, "phase_meters", {"grid_meter": GRID, "phase_l1_power": GRID})
        assert result["errors"] == {"phase_l1_power": "duplicate_phase_meter"}
        result = await submit(manager, result, "phase_meters", {"grid_meter": GRID, "phase_l1_power": net})
        result = await finish_meter_review(manager, result, "edit")
        assert result["step_id"] == "phase_meters"
        manager.async_abort(result["flow_id"])

        result = await choose(manager, entry, "backup_meter_device")
        result = await submit(manager, result, "backup_meter_device", {})
        result = await submit(manager, result, "meter_power_modes", {"l1": "net", "l2": "none", "l3": "none"})
        result = await submit(manager, result, "backup_meter", {
            "backup_phase_l1_power": net, "meter_recovery_seconds": 30,
        })
        assert result["errors"] == {"backup_grid_meter": "required_entity"}
    manager.async_abort(result["flow_id"])
    assert entry.data == saved


async def test_pellet_source_rejects_unknown_device(hass, household):
    entry = add_entry(hass, {PRIMARY: UNASSIGNED, "grid_meter": GRID})
    manager = hass.config_entries.options
    result = await choose(manager, entry, "pellet_source")
    result = await submit(manager, result, "pellet_source", {"device": "missing_device"})
    assert result["errors"] == {"device": "invalid_source"}
    manager.async_abort(result["flow_id"])


async def test_fleet_dispatch_is_saved_and_removed(hass):
    script, ready = "script.fleet_quarter", "binary_sensor.fleet_ready"
    entry = add_entry(hass, {"grid_meter": GRID})
    manager = hass.config_entries.options
    result = await choose(manager, entry, "fleet_dispatch")
    result = await submit(manager, result, "fleet_dispatch", {"enabled": True, "script": script, "ready": ready})
    assert result["errors"] == {"script": "invalid_entity", "ready": "invalid_entity"}
    hass.states.async_set(script, "off")
    hass.states.async_set(ready, "on")
    result = await submit(manager, result, "fleet_dispatch", {"enabled": True, "script": script, "ready": ready})
    assert result["type"] == FlowResultType.CREATE_ENTRY
    assert {key: binding["entity_id"] for key, binding in entry.data[SETTINGS][FLEET].items()} == {
        "script": script, "ready": ready,
    }

    result = await choose(manager, entry, "fleet_dispatch")
    assert suggested(result)["enabled"] is True
    result = await submit(manager, result, "fleet_dispatch", {"enabled": False})
    assert result["type"] == FlowResultType.CREATE_ENTRY
    assert FLEET not in entry.data[SETTINGS]


async def test_phase_choices_use_translations_and_preserve_values(hass, household):
    entry = add_entry(hass, {"grid_meter": GRID}, batteries=[{
        "battery_power": "sensor.battery_power", "battery_soc": "sensor.battery_state_of_charge",
    }])
    manager = hass.config_entries.options
    labels = await async_get_translations(hass, "en", "selector", [DOMAIN])
    for section, values, field in (
        ("ev_source", {}, "ev_phase"),
        ("batteries", {"battery_slot": "0"}, "phase"),
    ):
        result = await choose(manager, entry, section)
        result = await submit(manager, result, section, values)
        picker = next(v for k, v in result["data_schema"].schema.items() if k.schema == field)
        assert picker.config["translation_key"] == "phase"
        assert picker.config["options"] == ["unset", "l1", "l2", "l3", "balanced"]
        assert [labels[f"component.{DOMAIN}.selector.phase.options.{v}"] for v in picker.config["options"]] == [
            "Not confirmed", "L1", "L2", "L3", "All three phases (balanced)",
        ]
        manager.async_abort(result["flow_id"])


async def test_battery_sections_add_from_storage_and_edit(hass, household):
    identity, power = "sensor.home_battery_energy_in", "sensor.home_battery_power"
    hass.states.async_set(power, "50", {"device_class": "power", "unit_of_measurement": "W"})
    entry = add_entry(hass, {"grid_meter": GRID}, batteries=[{
        "battery_power": "sensor.battery_power", "battery_soc": "sensor.battery_state_of_charge",
    }])
    manager = hass.config_entries.options
    prefs = {"energy_sources": [{"type": "battery", "stat_energy_from": identity, "stat_rate": power}]}
    with energy_prefs(**prefs):
        result = await choose(manager, entry, "batteries")
        result = await step(manager, result, {"battery_slot": "7"})
        assert result["errors"] == {"battery_slot": "invalid_source"}
        result = await submit(manager, result, "batteries", {"battery_slot": "new"})
        result = await submit(manager, result, "battery_source", {"device": "missing_device"})
        assert result["errors"] == {"device": "invalid_source"}
        result = await submit(manager, result, "battery_source", {"energy_storage": identity})
        assert result["step_id"] == "battery"
        assert power in result["description_placeholders"]["suggestions"]
        manager.async_abort(result["flow_id"])

        result = await choose(manager, entry, "batteries")
        result = await submit(manager, result, "batteries", {"battery_slot": "0"})
        result = await submit(manager, result, "battery", {
            **BATTERY, "battery_power": "sensor.battery_power", "capacity": 7, "phase": "balanced",
        })
    assert result["type"] == FlowResultType.CREATE_ENTRY
    assert [battery["capacity"] for battery in entry.data[BATTERIES]] == [7]
    assert entry.data[BATTERIES][0]["phase"] == "balanced"


async def test_battery_control_without_batteries_aborts(hass):
    entry = add_entry(hass, {"grid_meter": GRID})
    result = await choose(hass.config_entries.options, entry, "battery_control")
    assert result["type"] == FlowResultType.ABORT
    assert result["reason"] == "no_control_batteries"


async def test_battery_controller_validates_entities_and_modes(hass, household):
    demo = MockConfigEntry(domain="sessy")
    demo.add_to_hass(hass)
    device = dr.async_get(hass).async_get_or_create(
        config_entry_id=demo.entry_id, identifiers={("sessy", "battery")}, name="Sessy",
    )
    registry = er.async_get(hass)
    power = registry.async_get_or_create(
        "sensor", "sessy", "power", suggested_object_id="sessy_power", device_id=device.id, config_entry=demo,
    ).entity_id
    strategy = registry.async_get_or_create(
        "select", "sessy", "strategy", suggested_object_id="sessy_strategy", device_id=device.id,
        config_entry=demo, translation_key="battery_strategy",
    ).entity_id
    hass.states.async_set(power, "0", {"device_class": "power", "unit_of_measurement": "W"})
    hass.states.async_set(strategy, "idle", {"options": ["idle", "meter", "charge"]})
    hass.states.async_set("select.other_battery", "idle", {"options": ["idle"]})
    entry = add_entry(hass, {"grid_meter": GRID}, batteries=[
        {"battery_power": power, "battery_soc": "sensor.battery_state_of_charge"},
        {"battery_power": "sensor.battery_power", "battery_soc": "sensor.battery_state_of_charge"},
    ])
    manager = hass.config_entries.options

    result = await choose(manager, entry, "battery_control")
    result = await step(manager, result, {"battery_slot": "7"})
    assert result["errors"] == {"battery_slot": "invalid_source"}
    result = await submit(manager, result, "battery_control", {"battery_slot": "0"})
    assert suggested(result)["entity"] == strategy
    result = await submit(manager, result, "battery_controller", {"enabled": True, "entity": "select.missing"})
    assert result["errors"] == {"entity": "control_entity_unavailable"}
    result = await submit(manager, result, "battery_controller", {
        "enabled": True, "entity": strategy, "guard": "automation.missing",
    })
    assert result["errors"] == {"guard": "invalid_entity"}
    result = await submit(manager, result, "battery_controller", {"enabled": True, "entity": strategy})
    result = await submit(manager, result, "battery_control_modes", {})
    assert result["errors"] == {"base": "control_modes_required"}
    result = await step(manager, result, {"pause": "sleep"})
    assert result["errors"] == {"base": "control_entity_unavailable"}
    result = await submit(manager, result, "battery_control_modes", {"pause": "idle", "nom": "idle"})
    assert result["errors"] == {"base": "control_modes_conflict"}
    result = await submit(manager, result, "battery_control_modes", {"pause": "idle", "nom": "meter"})
    assert result["type"] == FlowResultType.CREATE_ENTRY
    assert entry.data[BATTERIES][0][CONTROL]["modes"] == {"pause": "idle", "nom": "meter"}

    result = await choose(manager, entry, "battery_control")
    result = await submit(manager, result, "battery_control", {"battery_slot": "1"})
    result = await submit(manager, result, "battery_controller", {"enabled": True, "entity": strategy})
    assert result["errors"] == {"entity": "control_entity_conflict"}
    result = await submit(manager, result, "battery_controller", {"enabled": True, "entity": "select.other_battery"})
    hass.states.async_set("select.other_battery", "unavailable")
    result = await submit(manager, result, "battery_control_modes", {"pause": "idle"})
    assert result["type"] == FlowResultType.ABORT
    assert result["reason"] == "control_entity_unavailable"

    result = await choose(manager, entry, "battery_control")
    result = await submit(manager, result, "battery_control", {"battery_slot": "0"})
    result = await submit(manager, result, "battery_controller", {"enabled": False})
    assert result["type"] == FlowResultType.CREATE_ENTRY
    control = entry.data[BATTERIES][0][CONTROL]
    assert control["enabled"] is False and control["modes"] == {"pause": "idle", "nom": "meter"}



async def test_short_setup_with_battery_and_price_stays_in_shadow(hass, household):
    """A home with one battery and an import price finishes setup in four screens."""
    setup = hass.config_entries.flow
    screens = []
    with patch.object(type(hass.services), "async_call", autospec=True) as call_service:
        result = await setup.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
        for step_id, values in (
            ("area", {"heating": False}),
            ("energy", {"import_price": "sensor.import_price"}),
            ("battery", {**BATTERY, "battery_power": "sensor.battery_power"}),
            ("review", {}),
        ):
            screens.append(result["step_id"])
            if step_id == "energy":
                assert "add_battery" not in {key.schema for key in result["data_schema"].schema}
            result = await submit(setup, result, step_id, values)
        assert result["type"] == FlowResultType.CREATE_ENTRY
        assert screens == ["area", "energy", "battery", "review"]
        await hass.async_block_till_done()
        entry = hass.config_entries.async_entries(DOMAIN)[0]
        assert set(entry.data[BINDINGS]) == {"import_price"}
        assert len(entry.data[BATTERIES]) == 1

        # Dependent plans say why they wait; nothing is filled in for the missing inputs.
        payload = entry.runtime_data.snapshot_payload()
        roles = payload["data_status"]["roles"]
        for label in ("Primary indoor temperature", "Heat pump thermostat", "Primary grid meter"):
            assert (roles[label]["status"], roles[label]["reading"]) == ("Missing source", None)
        assert hass.states.get("sensor.actual").state == "indoor_temperature_unavailable"
        assert hass.states.get("sensor.actual").attributes["indoor_temperature"] is None
        assert hass.states.get("sensor.proposed").state == "Waiting for comfort inputs"
        balance = payload["energy_balance"]
        attributes = hass.states.get("sensor.energy_balance").attributes
        assert attributes["live_mode"] is False and attributes["grid_w"] is None
        assert balance["thermal_note"] is None
        assert balance["shadow_plan"]["status"] != "Available"
        assert {preview["status"] for preview in balance["battery_coordination"].values()} == {"Hold"}
        assert not any(offer["request_id"] for offer in balance["fleet_offers"].values())

        # Live Mode needs the grid meter; the choice is refused, not loosened.
        options = hass.config_entries.options
        result = await choose(options, entry, "operating_mode")
        result = await submit(options, result, "operating_mode", {"operating_mode": "live"})
        assert result["errors"] == {"operating_mode": "live_mode_needs_grid_meter"}
        options.async_abort(result["flow_id"])

        # Prices and heating stay editable without adding the inputs this home lacks.
        result = await choose(options, entry, "grid")
        result = await submit(options, result, "grid", {"import_price": "sensor.import_price", TARIFF_MAX_AGE: 30})
        assert result["type"] == FlowResultType.CREATE_ENTRY
        await hass.async_block_till_done()
        assert entry.data[SETTINGS][TARIFF_MAX_AGE] == 30
        assert "live" not in entry.data[SETTINGS].values()
        call_service.assert_not_called()


async def test_saved_full_entry_still_requires_its_grid_meter(hass, household):
    entry = add_entry(hass, {PRIMARY: UNASSIGNED, "thermostat": THERMOSTAT, "grid_meter": GRID})
    manager = hass.config_entries.options
    result = await choose(manager, entry, "grid")
    result = await step(manager, result, {"import_price": "sensor.import_price", TARIFF_MAX_AGE: 15})
    assert result["errors"] == {"grid_meter": "required_entity"}
    manager.async_abort(result["flow_id"])
