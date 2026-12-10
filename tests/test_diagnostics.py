"""Diagnostics keep entity ids and redact names, areas, places and secrets."""

import json

from homeassistant.components.diagnostics import REDACTED
from pytest_homeassistant.common import MockConfigEntry

from custom_components.lahems2.battery_coordination import FLEET_MODES
from custom_components.lahems2.const import AREA, BATTERIES, BINDINGS, DOMAIN, SETTINGS
from custom_components.lahems2.diagnostics import async_get_config_entry_diagnostics
from custom_components.lahems2.inputs import Inputs


async def test_diagnostics_redacts_profile_and_reports_fleet_test(hass):
    hass.states.async_set("sensor.grid_power", "240", {"device_class": "power", "unit_of_measurement": "W"})
    hass.states.async_set("sensor.battery_power", "-120", {"device_class": "power", "unit_of_measurement": "W"})
    hass.states.async_set("sensor.battery_state_of_charge", "64", {"unit_of_measurement": "%"})
    inputs = Inputs(hass)
    entry = MockConfigEntry(domain=DOMAIN, data={
        AREA: "area_living_room",
        BINDINGS: {"grid_power": inputs.bind("sensor.grid_power")},
        BATTERIES: [{"name": "Garage battery", BINDINGS: {
            "battery_power": inputs.bind("sensor.battery_power"),
            "battery_soc": inputs.bind("sensor.battery_state_of_charge"),
        }}],
        SETTINGS: {"latitude": 52.1, "longitude": 5.1, "api_token": "abc", "Password": "secret"},
    })
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    result = await async_get_config_entry_diagnostics(hass, entry)

    profile = result["profile"]
    assert profile[AREA] == REDACTED
    assert profile[BATTERIES][0]["name"] == REDACTED
    assert profile[BATTERIES][0][BINDINGS]["battery_power"] == entry.data[BATTERIES][0][BINDINGS]["battery_power"]
    assert profile[BINDINGS] == entry.data[BINDINGS]
    assert all(profile[SETTINGS][key] == REDACTED for key in ("latitude", "longitude", "api_token", "Password"))
    assert result["snapshot"]["data_status"]["roles"]
    assert result["fleet_test"].keys() == FLEET_MODES.keys()
    assert all(report["dry_run"] for report in result["fleet_test"].values())
    battery = result["fleet_test"]["pause"]["batteries"][0]
    assert battery["name"] == REDACTED and battery["power_entity_id"] == "sensor.battery_power"
    dump = json.dumps(result, default=str)
    assert "Garage battery" not in dump and "secret" not in dump and "abc" not in dump


async def test_diagnostics_without_runtime_data_returns_profile_only(hass):
    entry = MockConfigEntry(domain=DOMAIN, data={AREA: "area_living_room"})
    entry.add_to_hass(hass)

    result = await async_get_config_entry_diagnostics(hass, entry)

    assert result == {"profile": {AREA: REDACTED}, "snapshot": None, "fleet_test": None}
