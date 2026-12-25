"""Exercise the setup, Configure and Data Status with Home Assistant Core."""

from copy import deepcopy
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pytest
import yaml
from homeassistant import config_entries
from homeassistant.components import frontend
from homeassistant.components.sensor import SensorDeviceClass
from homeassistant.core import SupportsResponse, callback
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.debounce import Debouncer
from homeassistant.helpers import area_registry as ar, device_registry as dr, entity_registry as er
from homeassistant.setup import async_setup_component
from pytest_homeassistant.common import MockConfigEntry

from custom_components.lahems2 import sensor
from custom_components.lahems2.const import (
    BATTERY_ROLES,
    BACKUP, BATTERIES, BINDINGS, DOMAIN, HIDE_LEGACY_DASHBOARDS, LOVELACE_DASHBOARD_PATH,
    LIVE, MODE, OPERATING_MODE, PRIMARY, RELAY, SETTINGS, SHADOW, TARIFF_MAX_AGE, TEMPERATURE_MAX_AGE,
)
from custom_components.lahems2.battery_control import COMMISSIONING, CONTROL, battery_controls, fingerprint
from custom_components.lahems2.fleet_dispatch import FLEET, fleet_offers
from custom_components.lahems2.fleet_test import PANEL_PATH as FLEET_TEST_PATH
from custom_components.lahems2.inputs import Inputs
from custom_components.lahems2.meter_review import reviews
from custom_components.lahems2.thermal import HEAT_SHIFT, ThermalModel

THERMOSTAT = "climate.heat_pump"
GRID = "sensor.grid_power"
RELAY_ENTITY = "switch.pellet_heat_request"
UNASSIGNED = "sensor.unassigned_temperature"


@pytest.fixture(autouse=True)
def immediate_snapshot_updates():
    """Keep these integration scenarios independent of the refresh interval."""
    class ImmediateDebouncer(Debouncer):
        @callback
        def async_schedule_call(self):
            if self.function is not None:
                self.function()

    with patch("custom_components.lahems2.coordinator.Debouncer", ImmediateDebouncer):
        yield


@pytest.fixture
def household(hass):
    """Create synthetic Home Assistant entities and registry entries."""
    areas = ar.async_get(hass)
    rooms = areas.async_create("Living room"), areas.async_create("Bedroom")
    demo = MockConfigEntry(domain="demo")
    demo.add_to_hass(hass)
    device = dr.async_get(hass).async_get_or_create(
        config_entry_id=demo.entry_id, identifiers={("demo", "indoor")}, name="Temperature sensors"
    )
    dr.async_get(hass).async_update_device(device.id, area_id=rooms[0].id)
    registry = er.async_get(hass)
    entities = {}
    for name in ("living_room_air", "battery_temperature", "bedroom_air"):
        entry = registry.async_get_or_create(
            "sensor", "demo", name, suggested_object_id=name,
            original_name=name.replace("_", " ").title(), original_device_class="temperature",
            device_id=device.id, config_entry=demo,
        )
        entities[name] = entry.entity_id
        hass.states.async_set(
            entry.entity_id, "19.5", {"device_class": "temperature", "unit_of_measurement": "°C"}
        )
    registry.async_update_entity(entities["bedroom_air"], area_id=rooms[1].id)

    hass.states.async_set(UNASSIGNED, "20", {"device_class": "temperature", "unit_of_measurement": "°C"})
    hass.states.async_set(THERMOSTAT, "heat", {"temperature": 21, "temperature_unit": "°C"})
    hass.states.async_set(GRID, "240", {"device_class": "power", "unit_of_measurement": "W"})
    hass.states.async_set("sensor.import_price", "0.22", {"unit_of_measurement": "EUR/kWh"})
    hass.states.async_set("sensor.battery_power", "-120", {"device_class": "power"})
    hass.states.async_set("sensor.battery_state_of_charge", "64", {"unit_of_measurement": "%"})
    hass.states.async_set("sensor.ev_power", "800", {"device_class": "power"})

    esphome = MockConfigEntry(domain="esphome")
    esphome.add_to_hass(hass)
    relay = registry.async_get_or_create(
        "switch", "esphome", "heat_request", config_entry=esphome, suggested_object_id="pellet_heat_request"
    )
    assert relay.entity_id == RELAY_ENTITY
    hass.states.async_set(RELAY_ENTITY, "off")
    return rooms, entities


async def submit(manager, result, step, values):
    """Submit a form using the same flow manager as the frontend."""
    assert result["type"] == FlowResultType.FORM
    assert result["step_id"] == step
    return await manager.async_configure(result["flow_id"], values)


async def choose(manager, entry, section):
    result = await manager.async_init(entry.entry_id)
    assert result["type"] == FlowResultType.MENU
    return await manager.async_configure(result["flow_id"], {"next_step_id": section})


async def test_import_dashboard_and_hide_legacy_sidebar_without_overwriting_layout(hass, hass_ws_client):
    """Use Home Assistant storage commands to import, edit and verify the YAML layout."""
    assert await async_setup_component(hass, "lovelace", {})
    entry = MockConfigEntry(domain=DOMAIN, data={SETTINGS: {"import_limit_w": 3500}})
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    manager = hass.config_entries.options
    result = await choose(manager, entry, "dashboard")
    result = await submit(manager, result, "dashboard", {HIDE_LEGACY_DASHBOARDS: True})
    assert result["errors"] == {HIDE_LEGACY_DASHBOARDS: "dashboard_missing"}

    client = await hass_ws_client(hass)
    await client.send_json({
        "id": 1, "type": "lovelace/dashboards/create", "url_path": LOVELACE_DASHBOARD_PATH,
        "title": "LAHEMS2", "show_in_sidebar": True, "require_admin": False, "mode": "storage",
    })
    assert (await client.receive_json())["success"]
    template = Path(__file__).parents[1] / "custom_components/lahems2/lahems2-dashboard.yaml"
    config = yaml.safe_load(template.read_text())
    assert [view["path"] for view in config["views"]] == ["overview", "home-batteries", "energy-shadow"]
    config["views"][1]["title"] = "My batteries"
    await client.send_json({
        "id": 2, "type": "lovelace/config/save", "url_path": LOVELACE_DASHBOARD_PATH, "config": config,
    })
    assert (await client.receive_json())["success"]

    result = await submit(manager, result, "dashboard", {HIDE_LEGACY_DASHBOARDS: True})
    assert result["type"] == FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    assert entry.data[SETTINGS]["import_limit_w"] == 3500
    assert entry.data[SETTINGS][HIDE_LEGACY_DASHBOARDS]
    panels = hass.data[frontend.DATA_PANELS]
    assert panels[LOVELACE_DASHBOARD_PATH].sidebar_title == "LAHEMS2"
    assert not panels["lahems2-overview"].sidebar_title
    assert not panels["lahems2-batteries"].sidebar_title

    await client.send_json({"id": 3, "type": "lovelace/config", "url_path": LOVELACE_DASHBOARD_PATH})
    payload = await client.receive_json()
    assert payload["success"]
    assert payload["result"] == config


async def test_manual_battery_control_uses_configured_helper_and_guard(hass, hass_ws_client, household):
    helper = "input_select.test_battery_mode"
    guard = "automation.test_battery_mode"
    assert await async_setup_component(hass, "input_select", {"input_select": {
        "test_battery_mode": {"options": ["Pause", "Zero on meter", "Max charge"], "initial": "Pause"},
    }})
    hass.states.async_set(guard, "on")
    inputs = Inputs(hass)
    entry = MockConfigEntry(domain=DOMAIN, data={BINDINGS: {"grid_meter": inputs.bind(GRID)}, BATTERIES: [{BINDINGS: {
        "battery_power": inputs.bind("sensor.battery_power"),
        "battery_soc": inputs.bind("sensor.battery_state_of_charge"),
    }, "power_sign": "positive_charge", "charge_limit": 800, "discharge_limit": 800}]})
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    manager = hass.config_entries.options
    result = await choose(manager, entry, "battery_control")
    result = await submit(manager, result, "battery_control", {"battery_slot": "0"})
    result = await submit(manager, result, "battery_controller", {"enabled": True, "entity": helper})
    assert result["errors"] == {"guard": "control_guard_required"}
    result = await submit(manager, result, "battery_controller", {"enabled": True, "entity": helper, "guard": guard})
    result = await submit(manager, result, "battery_control_modes", {"pause": "Pause", "nom": "Zero on meter"})
    assert result["type"] == FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    assert hass.states.get(helper).state == "Pause"
    assert entry.data[BATTERIES][0][CONTROL]["modes"] == {"pause": "Pause", "nom": "Zero on meter"}
    battery_id = battery_controls(hass, entry.data[BATTERIES])[0]["id"]
    client = await hass_ws_client(hass)
    command = {"type": "lahems2/battery_mode", "battery": battery_id}

    await client.send_json({**command, "id": 1, "mode": "nom"})
    assert (await client.receive_json())["error"]["code"] == "shadow_mode"
    assert hass.states.get(helper).state == "Pause"

    result = await choose(manager, entry, "operating_mode")
    result = await submit(manager, result, "operating_mode", {OPERATING_MODE: LIVE})
    result = await submit(manager, result, "live_mode_confirm", {"confirm": True})
    assert result["type"] == FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    assert hass.states.get(helper).state == "Pause"
    assert status(hass, entry)["mode"] == "Live Mode"
    assert entry.data[BATTERIES][0][CONTROL]["modes"]["nom"] == "Zero on meter"

    await client.send_json({**command, "id": 2, "mode": "max_buy"})
    assert (await client.receive_json())["error"]["code"] == "mode_unavailable"
    await client.send_json({**command, "id": 3, "mode": "nom"})
    assert (await client.receive_json())["result"] == {"reported": True, "option": "Zero on meter", "helper": True}
    await hass.async_block_till_done()
    energy = er.async_get(hass).async_get_entity_id("sensor", DOMAIN, f"{entry.entry_id}_energy_balance")
    assert entry.runtime_data.snapshot_payload()["energy_balance"]["battery_controls"][0]["current"] == "nom"

    hass.states.async_set(guard, "off")
    await client.send_json({**command, "id": 4, "mode": "pause"})
    assert (await client.receive_json())["error"]["code"] == "mode_unavailable"
    assert hass.states.get(helper).state == "Zero on meter"

    result = await choose(manager, entry, "operating_mode")
    result = await submit(manager, result, "operating_mode", {OPERATING_MODE: SHADOW})
    assert result["type"] == FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    hass.states.async_set(guard, "on")
    assert status(hass, entry)["mode"] == MODE
    await client.send_json({**command, "id": 5, "mode": "pause"})
    assert (await client.receive_json())["error"]["code"] == "shadow_mode"
    assert hass.states.get(helper).state == "Zero on meter"


async def test_manual_nom_blocks_another_controller_and_shared_select(hass):
    hass.states.async_set("select.battery_a", "idle", {"options": ["idle", "meter"]})
    hass.states.async_set("select.battery_b", "meter", {"options": ["idle", "meter"]})

    def select_option(call):
        raise AssertionError("Inspecting capabilities must not call a service")

    hass.services.async_register("select", "select_option", select_option)
    for suffix in ("a", "b"):
        hass.states.async_set(f"sensor.battery_{suffix}_power", "0")
        hass.states.async_set(f"sensor.battery_{suffix}_soc", "50")
    batteries = [
        {BINDINGS: {"battery_power": {"entity_id": f"sensor.battery_{suffix}_power"},
                    "battery_soc": {"entity_id": f"sensor.battery_{suffix}_soc"}},
         CONTROL: {"enabled": True, "entity": {"entity_id": f"select.battery_{suffix}"},
                   "modes": {"pause": "idle", "nom": "meter"}}}
        for suffix in ("a", "b")
    ]
    for battery in batteries:
        battery[COMMISSIONING] = {"fingerprint": fingerprint(battery)}
    first, second = battery_controls(hass, batteries)
    assert first["modes"]["nom"]["reason"]
    assert first["modes"]["pause"]["reason"] is None
    assert second["current"] == "nom"
    batteries[1][CONTROL]["entity"] = batteries[0][CONTROL]["entity"]
    assert all(control["modes"]["pause"]["reason"] for control in battery_controls(hass, batteries))


async def test_joint_quarter_requires_review_and_one_acknowledged_script_call(hass, hass_ws_client):
    script = "script.test_fleet"
    ready = "binary_sensor.test_fleet_ready"
    hass.states.async_set(script, "off")
    hass.states.async_set(ready, "on")
    calls = []

    async def accept(call):
        request = call.data["lahems2_request"]
        calls.append(request)
        return {"request_id": request["request_id"], "accepted": True}

    hass.services.async_register("script", "test_fleet", accept, supports_response=SupportsResponse.ONLY)
    entry = MockConfigEntry(domain=DOMAIN, data={BINDINGS: {"grid_meter": {"entity_id": GRID}}})
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    now = datetime.now(UTC)
    start = now + timedelta(minutes=1)
    end = start + timedelta(minutes=15)
    snapshot = {"energy": {
        "batteries": [
            {"power_entity_id": "sensor.battery_a", "phase": "l1", "power_w": 0,
             "charge_limit_w": 1000, "discharge_limit_w": 1000},
            {"power_entity_id": "sensor.battery_b", "phase": "l2", "power_w": 0,
             "charge_limit_w": 1000, "discharge_limit_w": 1000},
        ],
        "ev_w": 0, "ev_connected": False, "grid_w": 600,
        "phase_measurements": {phase: {"current_a": 1, "net_power_w": 200} for phase in ("l1", "l2", "l3")},
    }}
    profile = {SETTINGS: {
        OPERATING_MODE: LIVE,
        FLEET: {"script": {"entity_id": script}, "ready": {"entity_id": ready}},
        "import_limit_w": 4000, "export_limit_w": 4000,
        "phase_import_limit_w": 2000, "phase_export_limit_w": 2000,
    }}
    previews = {"zero_grid": {
        "status": "Preview ready", "start": start.isoformat(), "end": end.isoformat(), "ev_w": 0,
        "batteries": [{"target_w": -300}, {"target_w": -300}],
    }}

    def offers():
        return fleet_offers(hass, profile, snapshot, previews, datetime.now(UTC))

    request_id = offers()[1]["zero_grid"]["request_id"]
    assert request_id
    rehearsal_profile = {SETTINGS: {key: value for key, value in profile[SETTINGS].items() if key != FLEET}}
    rehearsal_profile[SETTINGS][OPERATING_MODE] = SHADOW
    assert fleet_offers(hass, rehearsal_profile, snapshot, previews, now)[1]["zero_grid"]["request_id"] is None
    dry_script, dry_offers = fleet_offers(hass, rehearsal_profile, snapshot, previews, now, rehearsal=True)
    assert dry_script is None
    assert dry_offers["zero_grid"]["request_id"] != request_id
    assert dry_offers["zero_grid"]["request"]["targets"] == offers()[1]["zero_grid"]["request"]["targets"]
    client = await hass_ws_client(hass)
    msg = {"type": "lahems2/fleet_dispatch", "mode": "zero_grid", "request_id": request_id}
    await client.send_json({**msg, "id": 1})
    assert (await client.receive_json())["error"]["code"] == "shadow_mode"
    assert not calls
    manager = hass.config_entries.options
    result = await choose(manager, entry, "operating_mode")
    result = await submit(manager, result, "operating_mode", {OPERATING_MODE: LIVE})
    result = await submit(manager, result, "live_mode_confirm", {"confirm": True})
    assert result["type"] == FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    assert not calls
    with patch.object(entry.runtime_data, "fresh_fleet_offers", side_effect=offers):
        hass.states.async_set(ready, "off")
        await client.send_json({**msg, "id": 2})
        assert (await client.receive_json())["error"]["code"] == "plan_changed"
        assert not calls
        hass.states.async_set(ready, "on")
        await client.send_json({**msg, "id": 3, "request_id": "outdated"})
        assert (await client.receive_json())["error"]["code"] == "plan_changed"
        await client.send_json({**msg, "id": 4})
        assert (await client.receive_json())["result"] == {"expires_at": end.isoformat()}
        await client.send_json({**msg, "id": 5})
        assert (await client.receive_json())["error"]["code"] == "plan_changed"
    assert len(calls) == 1
    assert calls[0]["targets"] == [
        {"power_entity_id": "sensor.battery_a", "target_w": -300},
        {"power_entity_id": "sensor.battery_b", "target_w": -300},
    ]


async def test_fleet_test_panel_reads_live_snapshot_without_calling_services(hass, hass_ws_client):
    entry = MockConfigEntry(domain=DOMAIN, data={})
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert frontend.async_panel_exists(hass, FLEET_TEST_PATH)
    client = await hass_ws_client(hass)
    with patch.object(type(hass.services), "async_call", autospec=True) as calls:
        await client.send_json({"id": 1, "type": "lahems2/fleet_test", "mode": "pause"})
        response = await client.receive_json()
        calls.assert_not_called()
    report = response["result"]
    assert report["dry_run"]
    assert report["mode"] == "Pause"
    assert report["rehearsal"] == {
        "passed": False, "reason": "Fresh current readings are required on all phases.", "payload": {},
    }
    assert report["preview"]["reason"] == "Configure a home battery first."
    assert report["live_handoff"]["script"] is None


async def finish_meter_review(manager, result, action, *, override=False):
    """Advance the review panel, then return to the native Configure dialog."""
    assert result["type"] == FlowResultType.EXTERNAL_STEP
    result = await manager.async_configure(result["flow_id"], {"action": action, "override": override})
    assert result["type"] == FlowResultType.EXTERNAL_STEP_DONE
    return await manager.async_configure(result["flow_id"])


def status(hass, entry):
    """Access the diagnostic sensor through its registered identity."""
    entity_id = er.async_get(hass).async_get_entity_id("sensor", DOMAIN, f"{entry.entry_id}_data_status")
    assert entity_id
    state = hass.states.get(entity_id)
    assert state
    return {**state.attributes, **entry.runtime_data.snapshot_payload()["data_status"]}


@pytest.mark.parametrize("with_relay", [False, True])
async def test_setup_and_edit_in_shadow_mode(hass, household, with_relay):
    """Accept both household types and add or remove the ESPHome binding later."""
    (living, bedroom), entities = household
    indoor = entities["living_room_air"]
    backup = entities["bedroom_air"]
    setup = hass.config_entries.flow

    # Fail at the call boundary before a service can run on any device.
    with patch.object(type(hass.services), "async_call", autospec=True) as call_service:
        result = await setup.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
        result = await submit(setup, result, "area", {"area": living.id})
        suggestions = result["description_placeholders"]["suggestions"]
        assert backup not in suggestions
        assert suggestions.index(indoor) < suggestions.index(entities["battery_temperature"])
        primary_picker = next(value for key, value in result["data_schema"].schema.items() if key.schema == PRIMARY)
        assert primary_picker.config["include_entities"][0] == indoor

        result = await submit(setup, result, "area_temperatures", {PRIMARY: indoor})
        result = await submit(setup, result, "temperatures", {PRIMARY: indoor, BACKUP: backup})
        if with_relay:
            hass.states.async_set(RELAY_ENTITY, "unavailable")
            result = await submit(setup, result, "heat", {"thermostat": THERMOSTAT, RELAY: RELAY_ENTITY})
            assert result["errors"] == {RELAY: "unreadable_relay"}
            hass.states.async_set(RELAY_ENTITY, "off")
        heat = {"thermostat": THERMOSTAT}
        if with_relay:
            heat[RELAY] = RELAY_ENTITY
        result = await submit(setup, result, "heat", heat)
        if with_relay:
            result = await submit(setup, result, "energy", {"grid_meter": GRID, "ev_power": "sensor.ev_power", "add_battery": True})
            result = await submit(setup, result, "battery", {
                "battery_power": "sensor.battery_power", "battery_soc": "sensor.battery_state_of_charge",
                "capacity": 5, "charge_limit": 1500, "discharge_limit": 1000, "reserve": 20,
                "power_sign": "positive_charge",
            })
        else:
            result = await submit(setup, result, "energy", {"grid_meter": GRID})
        assert indoor in result["description_placeholders"]["readings"]
        assert "Missing source" in result["description_placeholders"]["readings"]
        result = await submit(setup, result, "review", {})
        assert result["type"] == FlowResultType.CREATE_ENTRY
        entry = hass.config_entries.async_entries(DOMAIN)[0]
        await hass.async_block_till_done()
        attrs = status(hass, entry)
        assert attrs["mode"] == MODE
        assert attrs["active_indoor_temperature"]["entity_id"] == indoor
        assert entry.data[SETTINGS][TEMPERATURE_MAX_AGE] == 15
        assert entry.data[SETTINGS][TARIFF_MAX_AGE] == 15
        assert (RELAY in entry.data[BINDINGS]) == with_relay
        if with_relay:
            assert attrs["roles"]["Battery 1 · Measured power"]["reading"] == "-120"
            assert " · " not in attrs["roles"]["Battery 1 · Measured power"]["display_name"]
            assert attrs["roles"]["Measured EV power"]["reading"] == "800"

        options = hass.config_entries.options
        result = await choose(options, entry, "area")
        result = await submit(options, result, "area", {"area": bedroom.id})
        suggested = result["description_placeholders"]["suggestions"]
        assert suggested.startswith("> **Automatically suggested**")
        assert backup in suggested and indoor not in suggested
        result = await submit(options, result, "area_temperatures", {PRIMARY: backup})
        result = await submit(options, result, "temperatures", {PRIMARY: UNASSIGNED, TEMPERATURE_MAX_AGE: 8})
        assert result["type"] == FlowResultType.CREATE_ENTRY
        assert (RELAY in entry.data[BINDINGS]) == with_relay
        result = await choose(options, entry, "heating_source")
        result = await submit(options, result, "heating_source", {})
        heat = {"thermostat": THERMOSTAT}
        if not with_relay:
            heat[RELAY] = RELAY_ENTITY
        result = await submit(options, result, "heat", heat)
        assert result["type"] == FlowResultType.CREATE_ENTRY
        result = await choose(options, entry, "grid")
        result = await submit(options, result, "grid", {
            "grid_meter": GRID, "import_price": "sensor.import_price",
            "export_price": "sensor.import_price", TARIFF_MAX_AGE: 20,
        })
        if with_relay:
            result = await choose(options, entry, "batteries")
            result = await submit(options, result, "batteries", {"battery_slot": "0"})
            result = await submit(options, result, "battery", {"remove_battery": True})
            assert not entry.data[BATTERIES]
        assert result["type"] == FlowResultType.CREATE_ENTRY
        await hass.async_block_till_done()
        attrs = status(hass, entry)
        assert attrs["mode"] == MODE
        assert attrs["active_indoor_temperature"]["entity_id"] == UNASSIGNED
        assert attrs["roles"]["Pellet Heat Request"]["status"] == ("Not configured" if with_relay else "Available")
        assert attrs["roles"]["Import price"]["reading"] == "0.22"
        assert attrs["roles"]["Export price"]["entity_id"] == "sensor.import_price"
        assert attrs["roles"]["Import price"]["max_age_minutes"] == 20
        assert attrs["active_indoor_temperature"]["max_age_minutes"] == 8
        await hass.config_entries.async_reload(entry.entry_id)
        assert status(hass, entry)["active_indoor_temperature"]["entity_id"] == UNASSIGNED
        call_service.assert_not_called()


async def test_energy_import_keeps_saved_sections_and_reads_live_values(hass, household):
    inputs = Inputs(hass)
    old_grid = "sensor.old_grid_power"
    solar = ["sensor.solar_east", "sensor.solar_west"]
    for entity_id, value in [(old_grid, "12"), (solar[0], "500"), (solar[1], "300")]:
        hass.states.async_set(entity_id, value, {"device_class": "power", "unit_of_measurement": "W"})
    counter = "sensor.grid_energy"
    hass.states.async_set(counter, "123", {"device_class": "energy", "unit_of_measurement": "kWh"})
    entry = MockConfigEntry(domain=DOMAIN, data={
        BINDINGS: {
            PRIMARY: inputs.bind(UNASSIGNED),
            "thermostat": inputs.bind(THERMOSTAT),
            "grid_meter": inputs.bind(old_grid),
        },
        SETTINGS: {"grid_positive_export": True, "import_limit_w": 8000},
        BATTERIES: [],
    })
    entry.add_to_hass(hass)
    saved = deepcopy(dict(entry.data))
    prefs = {
        "energy_sources": [
            {"type": "grid", "stat_rate": GRID, "stat_energy_from": counter, "entity_energy_price": "sensor.import_price"},
            {"type": "grid", "stat_rate": GRID, "entity_energy_price_export": "sensor.import_price"},
            {"type": "solar", "stat_rate": solar[0]},
            {"type": "solar", "stat_rate": solar[1]},
            {"type": "solar", "stat_rate": solar[0]},
            {"type": "water", "stat_energy_from": "sensor.water"},
        ],
    }
    with patch("custom_components.lahems2.sources.async_get_manager", return_value=SimpleNamespace(data=prefs)):
        manager = hass.config_entries.options
        stale = await choose(manager, entry, "grid")
        result = await choose(manager, entry, "energy_import")
        assert old_grid in result["description_placeholders"]["changes"]
        assert f"{solar[0]} (500 W)" in result["description_placeholders"]["changes"]
        assert "water" not in result["description_placeholders"]["changes"]
        result = await submit(manager, result, "energy_import", {"sections": ["grid", "solar"]})
        stale = await submit(manager, stale, "grid", {"grid_meter": old_grid})
        assert stale["type"] == FlowResultType.ABORT
        assert stale["reason"] == "settings_changed"
    assert result["type"] == FlowResultType.CREATE_ENTRY
    profile = entry.data
    assert profile[BINDINGS][PRIMARY] == saved[BINDINGS][PRIMARY]
    assert profile[BINDINGS]["grid_meter"]["entity_id"] == GRID
    assert [binding["entity_id"] for binding in profile[BINDINGS]["pv_power"]] == solar
    assert profile[SETTINGS] == {"grid_positive_export": False, "import_limit_w": 8000}
    assert inputs.snapshot(profile)["energy"]["pv_w"] == 800
    hass.states.async_set(solar[0], "600", {"device_class": "power", "unit_of_measurement": "W"})
    assert inputs.snapshot(profile)["energy"]["pv_w"] == 900
    await hass.async_block_till_done()
    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_storage_source_can_only_be_used_once(hass, household):
    inputs = Inputs(hass)
    ev_power = "sensor.charger_real_charging_power"
    normalized_power = "sensor.ev_power"
    schedule = "sensor.v2g_liberty_accepted_ev_schedule"
    hass.states.async_set(ev_power, "-800", {"device_class": "power", "unit_of_measurement": "W"})
    hass.states.async_set(schedule, "active", {"intervals": []})
    identity = "sensor.ev_discharge_energy"
    prefs = {"energy_sources": [{
        "type": "battery", "stat_energy_from": identity, "stat_rate": normalized_power,
        "power_config": {"stat_rate_inverted": ev_power},
    }]}
    entry = MockConfigEntry(domain=DOMAIN, data={
        BINDINGS: {"grid_meter": inputs.bind(GRID)},
        SETTINGS: {},
        BATTERIES: [{
            BINDINGS: {"battery_power": inputs.bind(normalized_power), "battery_soc": inputs.bind("sensor.battery_state_of_charge")},
            "capacity": 5, "charge_limit": 1500, "discharge_limit": 1000, "reserve": 20,
            "power_sign": "positive_discharge",
        }],
    })
    entry.add_to_hass(hass)
    saved = deepcopy(dict(entry.data))
    manager = hass.config_entries.options
    with patch("custom_components.lahems2.sources.async_get_manager", return_value=SimpleNamespace(data=prefs)):
        result = await choose(manager, entry, "ev_source")
        result = await submit(manager, result, "ev_source", {"use_v2g": True, "energy_storage": identity})
        assert result["description_placeholders"]["suggestions"].startswith("> **Automatically suggested**")
        defaults = {key.schema: key.description.get("suggested_value") for key in result["data_schema"].schema if key.description}
        assert defaults["ev_power"] == ev_power
        assert defaults["ev_schedule"] == schedule
        result = await submit(manager, result, "ev", {"ev_power": ev_power, "ev_schedule": schedule})
        assert result["errors"] == {"ev_power": "storage_used_for_battery"}
        assert entry.data == saved
        manager.async_abort(result["flow_id"])

        result = await choose(manager, entry, "batteries")
        result = await submit(manager, result, "batteries", {"battery_slot": "0"})
        result = await submit(manager, result, "battery", {"remove_battery": True})
        assert result["type"] == FlowResultType.CREATE_ENTRY

        result = await choose(manager, entry, "ev_source")
        result = await submit(manager, result, "ev_source", {"use_v2g": True, "energy_storage": identity})
        result = await submit(manager, result, "ev", {"ev_power": ev_power, "ev_schedule": schedule, "ev_phase": "unset"})
        assert result["type"] == FlowResultType.CREATE_ENTRY
        assert entry.data[SETTINGS]["ev_phase"] == "unset"
        assert entry.data[SETTINGS]["ev_energy_source"] == identity
        assert inputs.snapshot(entry.data)["energy"]["ev_w"] == -800
    await hass.async_block_till_done()
    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_shadow_plan_reads_live_sources_and_stops_at_missing_quarter(hass, household):
    start = datetime(2026, 11, 23, 14, tzinfo=UTC)
    inputs = Inputs(hass)
    demand, prices = "sensor.house_demand_forecast", "sensor.future_prices"
    for entity_id, field, values, attrs in (
        (demand, "power_w", [2500, 2500, 2500], {}),
        (prices, "price_per_kwh", [0.1, 0.4], {"unit_of_measurement": "EUR/kWh"}),
    ):
        rows = [{
            "start": (start + timedelta(minutes=15 * index)).isoformat(),
            "end": (start + timedelta(minutes=15 * (index + 1))).isoformat(),
            field: value,
        } for index, value in enumerate(values)]
        hass.states.async_set(entity_id, "ready", {**attrs, "intervals": rows})

    entry = MockConfigEntry(domain=DOMAIN, data={
        BINDINGS: {
            PRIMARY: inputs.bind(UNASSIGNED),
            "thermostat": inputs.bind(THERMOSTAT),
            "grid_meter": inputs.bind(GRID),
            "demand_forecast": inputs.bind(demand),
            "import_tariff_forecast": inputs.bind(prices),
            "export_tariff_forecast": inputs.bind(prices),
        },
        SETTINGS: {"planning_efficiency_percent": 90},
        BATTERIES: [{
            BINDINGS: {"battery_power": inputs.bind("sensor.battery_power"), "battery_soc": inputs.bind("sensor.battery_state_of_charge")},
            "capacity": 5, "charge_limit": 2000, "discharge_limit": 2000, "reserve": 5,
            "power_sign": "positive_charge",
        }],
    })
    entry.add_to_hass(hass)
    hass.config.currency = "EUR"
    with patch("custom_components.lahems2.coordinator.utcnow", return_value=start):
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done(wait_background_tasks=True)
        plan = entry.runtime_data.snapshot_payload()["energy_balance"]["shadow_plan"]
        assert plan["status"] == "Available"
        assert len(plan["intervals"]) == 2
        assert plan["proposed_cost"] < plan["baseline_cost"]
        hass.states.async_set(prices, "unavailable")
        await hass.async_block_till_done()
        assert entry.runtime_data.snapshot_payload()["energy_balance"]["shadow_plan"]["status"] == "Waiting for forecasts"
    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_room_forecast_and_strategies_use_configured_space_heat_sources(hass, household):
    now = datetime.now(UTC)
    start = now.replace(minute=now.minute // 15 * 15, second=0, microsecond=0) + timedelta(minutes=15)
    inputs = Inputs(hass)
    outdoor = "sensor.outdoor_air"
    power = "sensor.space_heating_power"
    hass.states.async_set(outdoor, "16", {"device_class": "temperature", "unit_of_measurement": "°C"})
    hass.states.async_set(power, "0", {"device_class": "power", "unit_of_measurement": "W"})
    hass.states.async_set(THERMOSTAT, "heat", {"temperature": 20, "temperature_unit": "°C"})
    bindings = {
        PRIMARY: inputs.bind(UNASSIGNED), "thermostat": inputs.bind(THERMOSTAT),
        "outdoor_temperature": inputs.bind(outdoor), "heat_pump_power": inputs.bind(power),
    }
    for role, field, values, attrs in (
        ("demand_forecast", "power_w", [300, 1800, 300], {}),
        ("heat_pump_demand_forecast", "power_w", [0, 1500, 0], {}),
        ("import_tariff_forecast", "price_per_kwh", [0.05, 0.6, 0.15], {"unit_of_measurement": "EUR/kWh"}),
        ("export_tariff_forecast", "price_per_kwh", [0.02, 0.02, 0.02], {"unit_of_measurement": "EUR/kWh"}),
        ("outdoor_temperature_forecast", "temperature_c", [16, 16, 16], {}),
    ):
        entity_id = f"sensor.{role}"
        hass.states.async_set(entity_id, "ready", {**attrs, "intervals": [
            {
                "start": (start + timedelta(minutes=15 * index)).isoformat(),
                "end": (start + timedelta(minutes=15 * (index + 1))).isoformat(),
                field: value,
            }
            for index, value in enumerate(values)
        ]})
        bindings[role] = inputs.bind(entity_id)

    entry = MockConfigEntry(domain=DOMAIN, data={BINDINGS: bindings, SETTINGS: {HEAT_SHIFT: True}, BATTERIES: []})
    entry.add_to_hass(hass)
    hass.config.currency = "EUR"
    hass.config.components.add("recorder")
    model = ThermalModel(0.02, 0.2, 1500, 0.25, 100)
    with (
        patch("custom_components.lahems2.coordinator.utcnow", return_value=now),
        patch("custom_components.lahems2.coordinator.async_fit_from_history", return_value=model) as calibration,
    ):
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done(wait_background_tasks=True)
        plan = entry.runtime_data.snapshot_payload()["energy_balance"]["shadow_plan"]
        calibration.assert_awaited_once_with(hass, now, (UNASSIGNED, outdoor, power))
        assert plan["thermal"]["outdoor_source"] == "Outdoor forecast"
        assert plan["thermal"]["status"] == "Heating shifted"
        assert plan["intervals"][0]["proposed_within_comfort"]
        assert plan["alternatives"]["baseline"]["intervals"][0]["household_demand_w"] == 300
    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_pellet_stove_monitors_multiple_room_sources_without_switch(hass, household):
    inputs = Inputs(hass)
    stock = "sensor.pellet_hopper"
    hass.states.async_set(stock, "unavailable", {"unit_of_measurement": "%"})
    entry = MockConfigEntry(domain=DOMAIN, data={
        BINDINGS: {
            PRIMARY: inputs.bind(UNASSIGNED),
            "thermostat": inputs.bind(THERMOSTAT),
            "grid_meter": inputs.bind(GRID),
        },
        SETTINGS: {},
        BATTERIES: [],
    })
    entry.add_to_hass(hass)
    manager = hass.config_entries.options
    result = await choose(manager, entry, "pellet_source")
    result = await submit(manager, result, "pellet_source", {})
    result = await submit(manager, result, "pellet_stove", {
        "pellet_enabled": True, "pellet_room_temperatures": [UNASSIGNED, household[1]["living_room_air"]],
        "pellet_room_thermostats": [THERMOSTAT], "pellet_stock": stock, "pellet_hopper_capacity_kg": 12,
    })
    assert result["type"] == FlowResultType.CREATE_ENTRY
    assert RELAY not in entry.data[BINDINGS]
    assert entry.data[BINDINGS]["thermostat"] == inputs.bind(THERMOSTAT)
    await hass.async_block_till_done()
    entity_id = er.async_get(hass).async_get_entity_id("sensor", DOMAIN, f"{entry.entry_id}_pellet_stove")
    assert hass.states.get(entity_id).state == "Stock unknown"
    hass.states.async_set(stock, "25", {"unit_of_measurement": "%"})
    await hass.async_block_till_done()
    assert hass.states.get(entity_id).attributes["stock_kg"] == 3
    assert len(entry.runtime_data.snapshot_payload()["actual"]["pellet_stove"]["rooms"]) == 3
    device = dr.async_get(hass).async_get_device_by_identifier(
        (DOMAIN, f"{entry.entry_id}_pellet_stove"), entry.entry_id,
    )
    assert device.name == "Pellet stove"
    hass.states.async_set(stock, "0", {"unit_of_measurement": "%"})
    await hass.async_block_till_done()
    assert hass.states.get(entity_id).state == "Stock estimate: empty"
    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_battery_schedule_remains_readable_when_current_power_is_unavailable(hass, household):
    source = "sensor.sessy_power_schedule"
    now = datetime.now(UTC)
    start = now.replace(minute=now.minute // 15 * 15, second=0, microsecond=0) + timedelta(minutes=15)
    hass.states.async_set(source, "unavailable", {
        "dynamic_schedule": {start.isoformat(): -650}, "unit_of_measurement": "W",
    })
    inputs = Inputs(hass)
    profile = {BATTERIES: [{
        BINDINGS: {
            "battery_power": inputs.bind("sensor.battery_power"),
            "battery_soc": inputs.bind("sensor.battery_state_of_charge"),
            "battery_schedule": inputs.bind(source),
        },
        "capacity": 5, "schedule_minutes": "15", "schedule_sign": "positive_discharge",
    }]}
    snapshot = inputs.snapshot(profile)
    schedule, = snapshot["energy"]["battery_schedules"]
    assert snapshot["roles"]["Battery 1 · External power schedule"]["status"] == "Unavailable"
    assert schedule["entity_id"] == source
    assert schedule["status"] == "Available"
    assert schedule["intervals"] == [{
        "start": start.isoformat(), "end": (start + timedelta(minutes=15)).isoformat(), "power_w": 650,
    }]


async def test_configured_sources_are_read_only_device_entities(hass, household):
    inputs = Inputs(hass)
    indoor = household[1]["living_room_air"]
    entry = MockConfigEntry(domain=DOMAIN, data={
        BINDINGS: {
            PRIMARY: inputs.bind(indoor),
            "thermostat": inputs.bind(THERMOSTAT),
            "grid_meter": inputs.bind(GRID),
            "ev_power": inputs.bind("sensor.ev_power"),
            RELAY: inputs.bind(RELAY_ENTITY),
            "pellet_room_temperatures": [inputs.bind(indoor)],
        },
        BATTERIES: [{BINDINGS: {
            "battery_power": inputs.bind("sensor.battery_power"),
            "battery_soc": inputs.bind("sensor.battery_state_of_charge"),
        }}],
        SETTINGS: {"pellet_enabled": True},
    })
    entry.add_to_hass(hass)
    with patch.object(type(hass.services), "async_call", autospec=True) as service:
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
        devices = dr.async_get(hass)
        registry = er.async_get(hass)
        readings = {}
        for item in er.async_entries_for_config_entry(registry, entry.entry_id):
            state = hass.states.get(item.entity_id)
            if state and "source_entity_id" in state.attributes:
                group = devices.async_get(item.device_id).name
                readings[group, state.attributes["source_entity_id"]] = state
        assert readings["Pellet stove", RELAY_ENTITY].state == "off"
        assert float(readings["Pellet stove", indoor].state) == 19.5
        assert readings["Heat pump", THERMOSTAT].attributes["comfort_target"] == 21
        battery_name = f"LAHEMS {hass.states.get('sensor.battery_power').name}"
        mirrored_soc = readings[battery_name, "sensor.battery_state_of_charge"]
        assert float(mirrored_soc.state) == 64
        mirrored_entity = registry.async_get(mirrored_soc.entity_id)
        assert mirrored_entity.translation_key == "input_battery_soc"
        assert mirrored_entity.original_name == "State of charge"
        power = entry.data[BATTERIES][0][BINDINGS]["battery_power"]
        soc = entry.data[BATTERIES][0][BINDINGS]["battery_soc"]
        assert mirrored_entity.unique_id == (
            f"{entry.entry_id}_configured_input_battery_{sensor._binding_key(power)}"
            f"_battery_soc_{sensor._binding_key(soc)}"
        )
        room = registry.async_get(readings["Pellet stove", indoor].entity_id)
        assert room.translation_key == "input_pellet_room_temperatures"
        assert room.original_name == "Pellet stove room temperature 1"
        assert registry.async_get(readings["Heat pump", THERMOSTAT].entity_id).original_name == "Heat pump thermostat"
        assert mirrored_entity.entity_id.startswith("sensor.lahems_")
        devices.async_update_device(mirrored_entity.device_id, name_by_user="My EcoFlow")
        registry.async_update_entity(mirrored_entity.entity_id, name="Custom SoC")
        assert float(readings["Electric vehicle", "sensor.ev_power"].state) == 800
        relay_mirror = readings["Pellet stove", RELAY_ENTITY].entity_id
        hass.states.async_set(RELAY_ENTITY, "on")
        await hass.async_block_till_done()
        assert hass.states.get(relay_mirror).state == "on"
        bindings = {key: val for key, val in entry.data[BINDINGS].items() if key != RELAY}
        hass.config_entries.async_update_entry(entry, data={**entry.data, BINDINGS: bindings})
        assert await hass.config_entries.async_reload(entry.entry_id)
        await hass.async_block_till_done()
        assert registry.async_get(relay_mirror) is None
        assert registry.async_get(RELAY_ENTITY) is not None
        assert registry.async_get(mirrored_soc.entity_id).name == "Custom SoC"
        assert devices.async_get(mirrored_entity.device_id).name_by_user == "My EcoFlow"
        service.assert_not_called()


async def test_duplicate_battery_names_are_disambiguated(hass):
    inputs = Inputs(hass)
    for source in ("sensor.battery_power_left", "sensor.battery_power_right"):
        hass.states.async_set(source, 0, {"friendly_name": "Storage"})
    batteries = [
        {BINDINGS: {"battery_power": inputs.bind(source)}}
        for source in ("sensor.battery_power_left", "sensor.battery_power_right")
    ]
    assert inputs.battery_names(batteries) == ["LAHEMS Storage · 1", "LAHEMS Storage · 2"]


async def test_phase_meter_binding_can_be_changed_to_another_provider(hass, household):
    inputs = Inputs(hass)
    hass.states.async_set("sensor.provider_a_net", 500, {"unit_of_measurement": "W"})
    hass.states.async_set("sensor.provider_b_in", 0.3, {"unit_of_measurement": "kW"})
    hass.states.async_set("sensor.provider_b_out", 600, {"unit_of_measurement": "W"})
    grid_binding = inputs.bind(GRID)
    entry = MockConfigEntry(domain=DOMAIN, data={
        BINDINGS: {"grid_meter": grid_binding, "phase_l1_power": inputs.bind("sensor.provider_a_net")},
        SETTINGS: {},
        BATTERIES: [],
    })
    entry.add_to_hass(hass)
    manager = hass.config_entries.options
    with patch("custom_components.lahems2.sources.async_get_manager", return_value=SimpleNamespace(data={})):
        result = await choose(manager, entry, "phase_meter_device")
        result = await submit(manager, result, "phase_meter_device", {})
        assert result["data_schema"]({}) == {"l1": "net", "l2": "none", "l3": "none"}
        result = await submit(manager, result, "meter_power_modes", {"l1": "split", "l2": "none", "l3": "none"})
        fields = {key.schema for key in result["data_schema"].schema}
        assert {"phase_l1_import", "phase_l1_export", "phase_l1_current"} <= fields
        assert "phase_l1_power" not in fields
        result = await submit(manager, result, "phase_meters", {
            "grid_meter": GRID,
            "phase_l1_import": "sensor.provider_b_in",
            "phase_l1_export": "sensor.provider_b_out",
            "phase_meter_max_age_minutes": 1,
        })
        for entity_id in (GRID, "sensor.provider_b_in", "sensor.provider_b_out"):
            state = hass.states.get(entity_id)
            hass.states.async_set(entity_id, state.state, state.attributes)
        result = await finish_meter_review(manager, result, "save")
    assert result["type"] == FlowResultType.CREATE_ENTRY
    assert entry.data[BINDINGS]["grid_meter"] == grid_binding
    assert "phase_l1_power" not in entry.data[BINDINGS]
    assert inputs.snapshot(entry.data)["energy"]["phase_measurements"] == {
        "l1": {"current_a": None, "net_power_w": -300},
    }
    await hass.async_block_till_done()
    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_backup_meter_keeps_primary_binding_and_normalizes_the_backup(hass, household):
    inputs = Inputs(hass)
    hass.states.async_set(GRID, "unavailable", {"unit_of_measurement": "W", "device_class": "power"})
    hass.states.async_set("sensor.backup_grid", "-1.2", {"unit_of_measurement": "kW"})
    primary = inputs.bind(GRID)
    entry = MockConfigEntry(domain=DOMAIN, data={BINDINGS: {"grid_meter": primary}, SETTINGS: {}, BATTERIES: []})
    entry.add_to_hass(hass)
    saved = deepcopy(dict(entry.data))
    manager = hass.config_entries.options
    with patch("custom_components.lahems2.sources.async_get_manager", return_value=SimpleNamespace(data={})):
        result = await choose(manager, entry, "backup_meter_device")
        result = await submit(manager, result, "backup_meter_device", {})
        result = await submit(manager, result, "meter_power_modes", {})
        result = await submit(manager, result, "backup_meter", {
            "backup_grid_meter": GRID, "meter_recovery_seconds": 30,
        })
        assert result["errors"] == {"backup_grid_meter": "shared_meter_source"}
        result = await submit(manager, result, "backup_meter", {
            "backup_grid_meter": "sensor.backup_grid", "backup_grid_positive_export": True,
            "meter_recovery_seconds": 30,
        })
        blocked = await manager.async_configure(result["flow_id"], {"action": "save"})
        assert blocked["type"] == FlowResultType.EXTERNAL_STEP
        assert entry.data == saved
        result = await finish_meter_review(manager, result, "save", override=True)
    assert result["type"] == FlowResultType.CREATE_ENTRY
    assert entry.data[BINDINGS]["grid_meter"] == primary
    energy = inputs.snapshot(entry.data)["energy"]
    assert energy["grid_w"] == 1200
    assert energy["grid_meter_status"]["source"] == "backup"
    await hass.async_block_till_done()
    devices = dr.async_get(hass)
    registry = er.async_get(hass)
    for group, source, name in (
        ("grid", "primary", "Primary P1 meter"),
        ("backup_grid", "backup", "Backup P1 meter"),
    ):
        device = devices.async_get_device_by_identifier((DOMAIN, f"{entry.entry_id}_{group}"), entry.entry_id)
        assert device.name == name
        status_id = registry.async_get_entity_id("sensor", DOMAIN, f"{entry.entry_id}_p1_status_{source}")
        assert registry.async_get(status_id).device_id == device.id
        assert hass.states.get(status_id).state == (
            "source_unavailable" if source == "primary" else "active"
        )
    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_device_meter_suggestions_are_editable_and_check_fresh_reports(hass, household):
    demo = MockConfigEntry(domain="demo")
    demo.add_to_hass(hass)
    device = dr.async_get(hass).async_get_or_create(
        config_entry_id=demo.entry_id, identifiers={("demo", "p1")}, name="P1 device"
    )
    registry = er.async_get(hass)
    sources = {}
    for key, name, unit, value in (
        ("total", "p1_total_power", "W", 100),
        ("current", "p1_current_phase_1", "A", 0),
        ("import", "p1_power_consumed_phase_2", "W", 50),
        ("export", "p1_power_produced_phase_2", "W", 0),
        ("energy", "p1_total_energy", "kWh", 10),
        ("ambiguous_1", "p1_l3_power", "W", 50),
        ("ambiguous_2", "p1_phase_3_power", "W", 50),
    ):
        source = registry.async_get_or_create(
            "sensor", "demo", name, suggested_object_id=name, device_id=device.id, config_entry=demo,
        )
        attrs = {"unit_of_measurement": unit}
        if unit == "W":
            attrs["device_class"] = "power"
        sources[key] = (source.entity_id, value, attrs)
        hass.states.async_set(*sources[key])
    entry = MockConfigEntry(domain=DOMAIN, data={
        BINDINGS: {"grid_meter": Inputs(hass).bind(GRID)}, SETTINGS: {}, BATTERIES: [],
    })
    entry.add_to_hass(hass)
    saved = deepcopy(dict(entry.data))
    manager = hass.config_entries.options
    with patch("custom_components.lahems2.sources.async_get_manager", return_value=SimpleNamespace(data={})):
        result = await choose(manager, entry, "phase_meter_device")
        result = await submit(manager, result, "phase_meter_device", {"device": device.id})
        assert result["data_schema"]({}) == {"l1": "none", "l2": "split", "l3": "none"}
        result = await submit(manager, result, "meter_power_modes", {})
        suggested = {key.schema: key.description.get("suggested_value")
                     for key in result["data_schema"].schema if key.description}
        assert result["description_placeholders"]["suggestions"].startswith("> **Automatically suggested**")
        assert suggested["grid_meter"] == sources["total"][0]
        assert suggested["phase_l1_current"] == sources["current"][0]
        assert suggested["phase_l2_import"] == sources["import"][0]
        assert suggested["phase_l2_export"] == sources["export"][0]
        assert not suggested.get("phase_l3_power")
        result = await submit(manager, result, "phase_meters", {
            "grid_meter": sources["total"][0], "phase_l1_current": sources["current"][0],
            "phase_l2_import": sources["import"][0], "phase_l2_export": sources["export"][0],
            "phase_meter_max_age_minutes": 1,
        })
        assert result["step_id"] == "meter_review"
        assert entry.data == saved
        flow = reviews(hass)[result["flow_id"]]
        assert not flow.meter_review_snapshot()["ready"]
        for key in ("total", "current", "import", "export"):
            hass.states.async_set(*sources[key])
        snapshot = flow.meter_review_snapshot()
        assert snapshot["ready"]
        produced = next(row for row in snapshot["readings"] if row["group"] == "export")
        assert produced["received"] and produced["reading"] == "0" and produced["age_seconds"] == 0
        result = await finish_meter_review(manager, result, "modes")
        result = await submit(manager, result, "meter_power_modes", {"l2": "net"})
        fields = {key.schema for key in result["data_schema"].schema}
        assert "phase_l2_power" in fields
        assert not {"phase_l2_import", "phase_l2_export"} & fields
    manager.async_abort(result["flow_id"])


def test_all_input_roles_have_mirror_names():
    path = Path(sensor.__file__).with_name("translations") / "en.json"
    names = json.loads(path.read_text(encoding="utf-8"))["entity"]["sensor"]
    for key, role in (sensor.ROLES | BATTERY_ROLES).items():
        name = names[f"input_{key}"]["name"]
        assert name and ("{number}" in name) == role.multiple


def test_enum_sensor_options_match_translations():
    path = Path(sensor.__file__).with_name("translations") / "en.json"
    translations = json.loads(path.read_text(encoding="utf-8"))["entity"]["sensor"]
    # Home Assistant exposes these cached properties on entity instances.
    entities = (
        object.__new__(cls)
        for cls in vars(sensor).values()
        if isinstance(cls, type)
        and cls.__module__ == sensor.__name__
        and issubclass(cls, sensor.SensorEntity)
    )
    translated_states = {
        key: set(entity["state"])
        for key, entity in translations.items()
        if "state" in entity
    }
    enum_keys = set()
    for entity in entities:
        if entity.device_class == SensorDeviceClass.ENUM:
            assert set(entity.options) == translated_states[entity.translation_key]
            enum_keys.add(entity.translation_key)
    assert enum_keys == translated_states.keys()
    assert {"data_status", "actual", "p1_status"} <= enum_keys


async def test_data_status_and_temperature_fallback(hass, household):
    """Keep usable inputs when other roles go offline, move or disappear."""
    (living, bedroom), entities = household
    indoor = entities["living_room_air"]
    backup = entities["bedroom_air"]
    registry = er.async_get(hass)
    entry = MockConfigEntry(domain=DOMAIN, data={
        BINDINGS: {
            PRIMARY: {"entity_id": indoor, "registry_id": registry.async_get(indoor).id, "area": living.id},
            BACKUP: {"entity_id": backup, "registry_id": registry.async_get(backup).id, "area": bedroom.id},
        },
    })
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    hass.states.async_set(backup, "unavailable", {"device_class": "temperature"})
    await hass.async_block_till_done()
    status_id = registry.async_get_entity_id("sensor", DOMAIN, f"{entry.entry_id}_data_status")
    assert hass.states.get(status_id).state == "check_inputs"
    attrs = status(hass, entry)
    assert attrs["roles"]["Backup indoor temperature"]["status"] == "Unavailable"
    assert attrs["roles"]["Import price"]["status"] == "Missing source"
    assert attrs["active_indoor_source"] == "Primary"

    registry.async_update_entity(indoor, area_id=bedroom.id)
    await hass.async_block_till_done()
    attrs = status(hass, entry)
    assert attrs["roles"]["Primary indoor temperature"]["status"] == "Moved to a different area"
    assert attrs["active_indoor_source"] == "Primary"

    hass.states.async_set(backup, "18.5", {"device_class": "temperature"})
    hass.states.async_set(indoor, "unavailable", {"device_class": "temperature"})
    await hass.async_block_till_done()
    assert status(hass, entry)["active_indoor_source"] == "Backup"

    registry.async_update_entity(backup, disabled_by=er.RegistryEntryDisabler.USER)
    registry.async_remove(indoor)
    await hass.async_block_till_done()
    attrs = status(hass, entry)
    assert attrs["roles"]["Primary indoor temperature"]["status"] == "Entity removed"
    assert attrs["roles"]["Backup indoor temperature"]["status"] == "Entity disabled"
    assert attrs["active_indoor_source"] is None


async def test_freshness_defaults_and_overrides(hass, household):
    """Apply independent limits to old profiles and honor explicit settings."""
    primary = household[1]["living_room_air"]
    tariff = "sensor.import_price"
    inputs = Inputs(hass)
    profile = {BINDINGS: {
        PRIMARY: inputs.bind(primary),
        BACKUP: inputs.bind(UNASSIGNED),
        "import_price": inputs.bind(tariff),
    }}
    now = max(hass.states.get(entity).last_reported for entity in (primary, UNASSIGNED, tariff))
    with patch("custom_components.lahems2.inputs.utcnow", return_value=now + timedelta(minutes=15)):
        default = inputs.snapshot(profile)
        assert default["roles"]["Import price"]["status"] == "Stale reading"
        assert default["roles"]["Primary indoor temperature"]["status"] == "Stale reading"
        stale = default["roles"]["Backup indoor temperature"]
        assert stale["status"] == "Stale reading"
        assert stale["entity_id"] == UNASSIGNED
        assert stale["reading"] == "20"
        assert stale["last_reported"] == hass.states.get(UNASSIGNED).last_reported.isoformat()
        assert stale["max_age_minutes"] == 15
        assert default["active_indoor_source"] is None
        profile[SETTINGS] = {TEMPERATURE_MAX_AGE: 30, TARIFF_MAX_AGE: 15}
        adjusted = inputs.snapshot(profile)
        assert adjusted["roles"]["Import price"]["status"] == "Stale reading"
        assert adjusted["active_indoor_source"] == "Primary"


async def test_actual_and_proposed_update_without_device_calls(hass, household):
    """Update the dashboard entities from thermostat, temperature and tariff changes."""
    (living, _), entities = household
    indoor = entities["living_room_air"]
    hass.config.currency = "EUR"
    inputs = Inputs(hass)
    entry = MockConfigEntry(domain=DOMAIN, data={
        "area": living.id,
        BINDINGS: {
            PRIMARY: inputs.bind(indoor),
            "thermostat": inputs.bind(THERMOSTAT),
            "import_price": inputs.bind("sensor.import_price"),
            RELAY: inputs.bind(RELAY_ENTITY),
        },
        SETTINGS: {"pellet_price_threshold": 0.30},
    })
    entry.add_to_hass(hass)
    with patch.object(type(hass.services), "async_call", autospec=True) as call_service:
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
        registry = er.async_get(hass)
        actual_id = registry.async_get_entity_id("sensor", DOMAIN, f"{entry.entry_id}_actual")
        proposed_id = registry.async_get_entity_id("sensor", DOMAIN, f"{entry.entry_id}_proposed")
        assert hass.states.get(actual_id).state == "monitoring"
        assert hass.states.get(actual_id).attributes["indoor_temperature"] == "19.5"
        assert hass.states.get(proposed_id).state == "Heat pump is the baseline"

        hass.states.async_set("sensor.import_price", "0.40", {"unit_of_measurement": "EUR/kWh"})
        await hass.async_block_till_done()
        proposal = hass.states.get(proposed_id)
        assert proposal.state == "Review pellet heat"
        assert proposal.attributes["comfort_gap_celsius"] == 1.5

        hass.states.async_set("sensor.import_price", "40", {"unit_of_measurement": "ct/kWh"})
        await hass.async_block_till_done()
        assert hass.states.get(proposed_id).state == "Waiting for import tariff"

        hass.states.async_set(THERMOSTAT, "off", {"temperature": 21, "temperature_unit": "°C"})
        await hass.async_block_till_done()
        assert hass.states.get(proposed_id).state == "Review thermostat mode"

        hass.states.async_set(indoor, "69.8", {"device_class": "temperature", "unit_of_measurement": "°F"})
        await hass.async_block_till_done()
        assert hass.states.get(proposed_id).state == "At or above setpoint"

        hass.states.async_set(indoor, "unavailable", {"device_class": "temperature"})
        await hass.async_block_till_done()
        assert hass.states.get(actual_id).state == "indoor_temperature_unavailable"
        assert hass.states.get(proposed_id).state == "Waiting for comfort inputs"
        assert hass.states.get(RELAY_ENTITY).state == "off"
        call_service.assert_not_called()


async def test_energy_balance_and_external_schedule(hass, household):
    """Expose an externally owned plan and keep EV export separate from PV."""
    from homeassistant.util.dt import utcnow

    now = utcnow()
    quarter = timedelta(minutes=15)
    current_quarter = now.replace(minute=now.minute // 15 * 15, second=0, microsecond=0)
    start = current_quarter + quarter
    end = start + quarter
    hass.states.async_set(GRID, "-1", {"device_class": "power", "unit_of_measurement": "kW"})
    hass.states.async_set("sensor.ev_power", "-1500", {"device_class": "power", "unit_of_measurement": "W"})
    change = start + timedelta(minutes=5)
    hass.states.async_set("sensor.ev_plan", "active", {"intervals": [
        {"start": start.isoformat(), "end": change.isoformat(), "power_w": -3000},
        {"start": change.isoformat(), "end": end.isoformat(), "power_w": 1500},
        {"start": end.isoformat(), "end": (end + quarter).isoformat(), "power_w": -1500},
        {"start": (end + quarter).isoformat(), "end": (end + 2 * quarter).isoformat(), "power_w": 2000},
    ]})
    inputs = Inputs(hass)
    entry = MockConfigEntry(domain=DOMAIN, data={
        BINDINGS: {key: inputs.bind(entity) for key, entity in {
            "grid_meter": GRID, "ev_power": "sensor.ev_power", "ev_schedule": "sensor.ev_plan",
        }.items()},
    })
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    entity_id = er.async_get(hass).async_get_entity_id("sensor", DOMAIN, f"{entry.entry_id}_energy_balance")
    assert frontend.async_panel_exists(hass, "lahems2-overview")
    assert frontend.async_panel_exists(hass, "lahems2-batteries")
    attributes = hass.states.get(entity_id).attributes
    assert attributes["lahems2_view"] == "energy_balance"
    assert attributes["grid_w"] == -1000
    assert attributes["ev_w"] == -1500
    assert attributes["pv_w"] is None
    assert attributes["unallocated_load_w"] == 500
    assert entry.runtime_data.snapshot_payload()["energy_balance"]["external_ev_schedule"] == [
        {"start": start.isoformat(), "end": end.isoformat(), "power_w": 0},
        {"start": end.isoformat(), "end": (end + quarter).isoformat(), "power_w": -1500},
        {"start": (end + quarter).isoformat(), "end": (end + 2 * quarter).isoformat(), "power_w": 2000},
    ]

    hass.states.async_set("sensor.ev_plan", "unavailable", {"intervals": []})
    await hass.async_block_till_done()
    state = hass.states.get(entity_id)
    assert state.state == "Unavailable"
    assert entry.runtime_data.snapshot_payload()["energy_balance"]["external_ev_schedule"] == []

    hass.states.async_set("sensor.ev_plan", "active", {"intervals": [
        {"start": (current_quarter - quarter).isoformat(), "end": current_quarter.isoformat(), "power_w": 1500},
    ]})
    await hass.async_block_till_done()
    state = hass.states.get(entity_id)
    assert state.state == "Expired"
    assert entry.runtime_data.snapshot_payload()["energy_balance"]["external_ev_schedule"] == []

    assert await hass.config_entries.async_unload(entry.entry_id)
    assert not frontend.async_panel_exists(hass, "lahems2-overview")
    assert not frontend.async_panel_exists(hass, "lahems2-batteries")


async def test_forecast_defaults_accept_weather_and_keep_existing_wood_settings(hass, household):
    inputs = Inputs(hass)
    weather = "weather.control_met_no_avw155"
    hass.states.async_set(weather, "cloudy", {"temperature_unit": "°C"})
    export_price = "sensor.export_price"
    hass.states.async_set(export_price, "0.12", {"unit_of_measurement": "EUR/kWh"})
    wood = {"wood_price_per_kg": 0.6, "wood_useful_heat_kwh_per_kg": 4}
    entry = MockConfigEntry(domain=DOMAIN, data={
        BINDINGS: {
            PRIMARY: inputs.bind(UNASSIGNED), "thermostat": inputs.bind(THERMOSTAT),
            "grid_meter": inputs.bind(GRID), "import_price": inputs.bind("sensor.import_price"),
            "export_price": inputs.bind(export_price),
        },
        SETTINGS: {**wood, OPERATING_MODE: LIVE},
        BATTERIES: [],
    })
    entry.add_to_hass(hass)
    manager = hass.config_entries.options
    result = await choose(manager, entry, "shadow_planning")
    assert result["description_placeholders"]["import"] == "`sensor.import_price`"
    assert result["description_placeholders"]["export"] == f"`{export_price}`"
    assert GRID in result["description_placeholders"]["household"]
    assert all(key.schema not in wood for key in result["data_schema"].schema)
    result = await submit(manager, result, "shadow_planning", {
        "planning_efficiency_percent": 90, "outdoor_temperature_forecast": weather,
    })
    assert result["type"] == FlowResultType.CREATE_ENTRY
    assert entry.data[BINDINGS]["outdoor_temperature_forecast"]["entity_id"] == weather
    assert all(entry.data[SETTINGS][key] == value for key, value in wood.items())
    assert entry.data[SETTINGS][OPERATING_MODE] == LIVE
    await hass.async_block_till_done()
    device_registry = dr.async_get(hass)
    identifier = (DOMAIN, f"{entry.entry_id}_wood_stove")
    assert device_registry.async_get_device_by_identifier(identifier, entry.entry_id).name == "Wood stove"
    result = await choose(manager, entry, "wood_stove")
    result = await submit(manager, result, "wood_stove", {})
    assert result["type"] == FlowResultType.CREATE_ENTRY
    assert entry.data[SETTINGS].keys().isdisjoint(wood)
    assert entry.data[SETTINGS][OPERATING_MODE] == LIVE
    await hass.async_block_till_done()
    assert device_registry.async_get_device_by_identifier(identifier, entry.entry_id) is None


@pytest.mark.parametrize(
    ("bindings", "expected"),
    [
        ({}, {"import": None, "export": None}),
        ({"import_price": "sensor.buy_tariff"}, {"import": "sensor.buy_tariff", "export": None}),
        (
            {
                "import_price": "sensor.buy_tariff",
                "import_tariff_forecast": "sensor.buy_forecast",
                "export_price": "sensor.sell_tariff",
            },
            {"import": "sensor.buy_forecast", "export": "sensor.sell_tariff"},
        ),
    ],
)
async def test_energy_balance_exposes_configured_tariff_ids(hass, household, bindings, expected):
    inputs = Inputs(hass)
    entry = MockConfigEntry(domain=DOMAIN, data={
        BINDINGS: {role: inputs.bind(entity_id) for role, entity_id in bindings.items()},
    })
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    entity_id = er.async_get(hass).async_get_entity_id("sensor", DOMAIN, f"{entry.entry_id}_energy_balance")
    assert hass.states.get(entity_id).attributes["tariff_entity_ids"] == expected


@pytest.mark.parametrize("mode", [LIVE, SHADOW])
async def test_snapshot_repairs(hass, household, mode):
    """Report and clear problems independently without changing mode."""
    inputs = Inputs(hass)
    entry = MockConfigEntry(domain=DOMAIN, data={
        SETTINGS: {OPERATING_MODE: mode},
        BINDINGS: {PRIMARY: inputs.bind(UNASSIGNED), "grid_meter": inputs.bind(GRID)},
    })
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    registry = ir.async_get(hass)

    def issue(key):
        return registry.async_get_issue(DOMAIN, f"{key}_{entry.entry_id}")

    assert issue("missing_recorder")
    with patch.object(hass.config, "components", hass.config.components | {"recorder"}):
        entry.runtime_data._update_repairs(entry.runtime_data.data["snapshot"]["roles"])
        assert issue("missing_recorder") is None

    with patch("custom_components.lahems2.inputs.utcnow", return_value=datetime.now(UTC) + timedelta(days=1)):
        entry.runtime_data._refresh()
        assert bool(issue("stale_live_inputs")) == (mode == LIVE)
    entry.runtime_data._refresh()
    assert issue("stale_live_inputs") is None

    hass.states.async_remove(GRID)
    await hass.async_block_till_done()
    assert issue("removed_entities").translation_placeholders == {"entities": GRID}
    hass.states.async_set(GRID, "240", {"device_class": "power", "unit_of_measurement": "W"})
    await hass.async_block_till_done()
    assert issue("removed_entities") is None
    assert entry.data[SETTINGS][OPERATING_MODE] == mode
    assert await hass.config_entries.async_unload(entry.entry_id)
    assert issue("missing_recorder") is None
