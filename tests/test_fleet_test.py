"""Tests for the read-only fleet test report and its websocket command."""

from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import patch

from homeassistant.components import websocket_api
from homeassistant.config_entries import ConfigEntryState
from homeassistant.helpers import device_registry as dr, entity_registry as er
from homeassistant.setup import async_setup_component
from pytest_homeassistant.common import MockConfigEntry

from custom_components.lahems2 import fleet_test
from custom_components.lahems2.const import BATTERIES, DOMAIN, ROLES
from custom_components.lahems2.fleet_test import (
    _candidate_entities, fleet_test_report, websocket_fleet_test,
)

NOW = datetime(2026, 12, 23, 12, 0, tzinfo=UTC)


def battery_device(hass):
    """Register a battery device with a power sensor and possible controllers."""
    entry = MockConfigEntry(domain="battery_vendor")
    entry.add_to_hass(hass)
    device = dr.async_get(hass).async_get_or_create(
        config_entry_id=entry.entry_id, identifiers={("battery_vendor", "a")})
    registry = er.async_get(hass)

    def add(domain, object_id, **kwargs):
        return registry.async_get_or_create(
            domain, "battery_vendor", object_id, suggested_object_id=object_id,
            config_entry=entry, device_id=device.id, **kwargs).entity_id

    power = add("sensor", "battery_power")
    watts = add("number", "battery_target")
    kilowatts = add("number", "battery_limit")
    add("number", "battery_percent")
    add("number", "battery_disabled", disabled_by=er.RegistryEntryDisabler.USER)
    add("switch", "battery_switch")
    select = add("select", "battery_mode")
    hass.states.async_set(watts, "100", {"unit_of_measurement": "W", "min": -800, "max": 800, "step": 10})
    hass.states.async_set(kilowatts, "1.5", {"unit_of_measurement": "kW"})
    hass.states.async_set("number.battery_percent", "20", {"unit_of_measurement": "%"})
    return power, watts, kilowatts, select


async def test_candidates_need_a_registered_power_entity_on_a_device(hass):
    registry = er.async_get(hass)
    no_device = registry.async_get_or_create("sensor", "battery_vendor", "loose").entity_id
    assert _candidate_entities(hass, None) == []
    assert _candidate_entities(hass, "sensor.unknown") == []
    assert _candidate_entities(hass, no_device) == []


async def test_candidates_list_enabled_power_numbers_and_selects_sorted(hass):
    power, watts, kilowatts, select = battery_device(hass)
    assert _candidate_entities(hass, power) == [
        {"entity_id": kilowatts, "state": "1.5", "unit_of_measurement": "kW"},
        {"entity_id": watts, "state": "100", "unit_of_measurement": "W", "min": -800, "max": 800, "step": 10},
        # A select without a state is still offered; its state is unknown.
        {"entity_id": select, "state": None},
    ]


def snapshot(meter):
    """Snapshot with one battery and only an L1 phase measurement."""
    return {
        "energy": {
            "grid_meter_status": meter, "grid_w": 250, "phase_measurements": {"l1": {"power_w": 90}},
            "phase_diagnostics": {"l1": "ok"}, "ev_connected": True, "ev_w": 1400,
            "ev_schedule_status": "charging",
            "batteries": [{
                "name": "Battery A", "power_entity_id": "sensor.battery_a", "soc_entity_id": "sensor.soc_a",
                "phase": "l1", "power_w": -300, "soc_percent": 55, "reserve_percent": 10,
            }],
        },
        "roles": {
            ROLES["grid_meter"].label: {"entity_id": "sensor.grid_power", "last_reported": "t-total"},
            "Battery 1 · Measured power": {"last_reported": "t-battery"},
        },
    }


def report(hass, meter, rehearsal_result, actual, script=None):
    """Build a report with fleet dispatch and battery controls stubbed out."""
    previews = {"pause": {"reason": "Hold.", "ev_w": 1400}}
    profile = {BATTERIES: [{"name": "Battery A"}]}
    calls = []

    def offers(*args, rehearsal=False):
        calls.append(rehearsal)
        return (None, {"pause": rehearsal_result}) if rehearsal else (script, {"pause": actual})

    with (
        patch.object(fleet_test, "fleet_offers", side_effect=offers),
        patch.object(fleet_test, "battery_controls", return_value=[{"status": "manual"}]) as controls,
    ):
        result = fleet_test_report(hass, profile, snapshot(meter), previews, "pause", NOW)
    assert calls == [True, False]
    controls.assert_called_once_with(hass, profile[BATTERIES])
    return result


async def test_report_without_meter_status_uses_total_role_and_fails_rehearsal(hass):
    result = report(hass, None, {"reason": "Fresh current readings are required on all phases."},
                    {"reason": "Not reviewed."})
    assert result["captured_at"] == NOW.isoformat()
    assert result["mode"] == "Pause"
    assert result["dry_run"] is True
    assert result["grid"] == {
        "net_w": 250, "meter": None, "total_entity_id": "sensor.grid_power", "last_reported": "t-total",
        "phases": {"l1": {"power_w": 90}, "l2": {}, "l3": {}}, "diagnostics": {"l1": "ok"},
    }
    assert result["ev"] == {"connected": True, "measured_w": 1400, "schedule_status": "charging", "planned_w": 1400}
    assert result["batteries"] == [{
        "name": "Battery A", "power_entity_id": "sensor.battery_a", "soc_entity_id": "sensor.soc_a",
        "phase": "l1", "measured_w": -300, "soc_percent": 55, "reserve_percent": 10,
        "control": {"status": "manual"}, "candidates": [], "power_last_reported": "t-battery",
    }]
    assert result["preview"] == {"reason": "Hold.", "ev_w": 1400}
    assert result["rehearsal"] == {
        "passed": False, "reason": "Fresh current readings are required on all phases.", "payload": {},
    }
    assert result["live_handoff"] == {"script": None, "reason": "Not reviewed."}


async def test_report_with_meter_status_passes_rehearsal_without_request_id(hass):
    meter = {"entity_id": "sensor.grid_meter", "last_reported": "t-meter"}
    request = {"request_id": "abc", "mode": "pause", "targets": []}
    result = report(hass, meter, {"reason": "Ready.", "request": request}, {"reason": "Ready."},
                    script="script.fleet")
    assert result["grid"]["meter"] == meter
    assert result["grid"]["total_entity_id"] == "sensor.grid_meter"
    assert result["grid"]["last_reported"] == "t-meter"
    assert result["rehearsal"] == {"passed": True, "reason": "Ready.", "payload": {"mode": "pause", "targets": []}}
    assert result["live_handoff"] == {"script": "script.fleet", "reason": "Ready."}


async def ws_client(hass, hass_ws_client):
    assert await async_setup_component(hass, "websocket_api", {})
    websocket_api.async_register_command(hass, websocket_fleet_test)
    return await hass_ws_client(hass)


async def test_websocket_reports_unavailable_without_one_loaded_entry(hass, hass_ws_client):
    MockConfigEntry(domain=DOMAIN).add_to_hass(hass)  # not loaded
    client = await ws_client(hass, hass_ws_client)
    await client.send_json({"id": 1, "type": "lahems2/fleet_test", "mode": "pause"})
    response = await client.receive_json()
    assert not response["success"]
    assert response["error"] == {"code": "unavailable", "message": "LAHEMS2 is unavailable."}


async def test_websocket_returns_the_loaded_entry_report(hass, hass_ws_client):
    entry = MockConfigEntry(domain=DOMAIN)
    entry.add_to_hass(hass)
    entry.mock_state(hass, ConfigEntryState.LOADED)
    modes = []
    entry.runtime_data = SimpleNamespace(fresh_fleet_test=lambda mode: modes.append(mode) or {"dry_run": True})
    client = await ws_client(hass, hass_ws_client)
    await client.send_json({"id": 1, "type": "lahems2/fleet_test", "mode": "max_sell"})
    response = await client.receive_json()
    assert response["success"]
    assert response["result"] == {"dry_run": True}
    assert modes == ["max_sell"]


async def test_websocket_rejects_unknown_mode_and_non_admin(hass, hass_ws_client, hass_read_only_access_token):
    client = await ws_client(hass, hass_ws_client)
    await client.send_json({"id": 1, "type": "lahems2/fleet_test", "mode": "boost"})
    assert (await client.receive_json())["error"]["code"] == "invalid_format"
    read_only = await hass_ws_client(hass, hass_read_only_access_token)
    await read_only.send_json({"id": 2, "type": "lahems2/fleet_test", "mode": "pause"})
    assert (await read_only.receive_json())["error"]["code"] == "unauthorized"
