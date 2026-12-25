"""Live Mode needs explicit confirmation; a fleet lease survives a restart."""

from datetime import timedelta
from unittest.mock import patch

import pytest
from homeassistant.core import SupportsResponse
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.util.dt import utcnow
from pytest_homeassistant.common import MockConfigEntry

from custom_components.lahems2.battery_control import (
    COMMISSIONING, CONTROL, async_clear_lease, async_restore_lease, async_save_lease, battery_controls, fingerprint,
)
from custom_components.lahems2.const import BATTERIES, BINDINGS, DOMAIN, LIVE, OPERATING_MODE, SETTINGS, SHADOW, get_state, live_mode_enabled


async def _entry(hass, mode):
    # Live Mode can only be chosen with a grid meter (T-038).
    grid = {BINDINGS: {"grid_meter": {"entity_id": "sensor.grid_power"}}}
    entry = MockConfigEntry(domain=DOMAIN, data={SETTINGS: {OPERATING_MODE: mode}, **grid})
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


async def _operating_mode(hass, entry, mode):
    manager = hass.config_entries.options
    result = await manager.async_init(entry.entry_id)
    result = await manager.async_configure(result["flow_id"], {"next_step_id": "operating_mode"})
    return manager, await manager.async_configure(result["flow_id"], {OPERATING_MODE: mode})


async def test_live_mode_without_confirmation_keeps_shadow_mode(hass):
    entry = await _entry(hass, SHADOW)
    manager, result = await _operating_mode(hass, entry, LIVE)
    assert result["type"] == FlowResultType.FORM
    assert result["step_id"] == "live_mode_confirm"
    result = await manager.async_configure(result["flow_id"], {"confirm": False})
    assert result["type"] == FlowResultType.ABORT
    assert result["reason"] == "live_mode_not_confirmed"
    assert entry.data[SETTINGS][OPERATING_MODE] == SHADOW

    manager, result = await _operating_mode(hass, entry, LIVE)
    result = await manager.async_configure(result["flow_id"], {"confirm": True})
    assert result["type"] == FlowResultType.CREATE_ENTRY
    assert entry.data[SETTINGS][OPERATING_MODE] == LIVE


async def test_staying_in_live_mode_needs_no_new_confirmation(hass):
    entry = await _entry(hass, LIVE)
    _, result = await _operating_mode(hass, entry, LIVE)
    assert result["type"] == FlowResultType.CREATE_ENTRY


async def test_v1_entry_moves_options_profile_into_data_and_keeps_live_mode(hass):
    saved = {SETTINGS: {OPERATING_MODE: LIVE}, BINDINGS: {"grid_meter": {"entity_id": "sensor.grid_power"}}}
    entry = MockConfigEntry(domain=DOMAIN, version=1, data={SETTINGS: {OPERATING_MODE: SHADOW}}, options=saved)
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.version == 2
    assert dict(entry.data) == saved
    assert not entry.options
    assert live_mode_enabled(entry.data)
    _, result = await _operating_mode(hass, entry, LIVE)
    assert result["type"] == FlowResultType.CREATE_ENTRY
    assert entry.data[BINDINGS] == saved[BINDINGS] and live_mode_enabled(entry.data) and not entry.options


async def test_newer_entry_version_is_not_loaded(hass):
    entry = MockConfigEntry(domain=DOMAIN, version=3, data={SETTINGS: {OPERATING_MODE: LIVE}})
    entry.add_to_hass(hass)
    assert not await hass.config_entries.async_setup(entry.entry_id)
    assert dict(entry.data) == {SETTINGS: {OPERATING_MODE: LIVE}}


async def test_saved_lease_blocks_battery_mode_after_restart_until_expiry(hass, hass_ws_client):
    entry = await _entry(hass, LIVE)
    expires = utcnow() + timedelta(minutes=15)
    await async_save_lease(hass, entry, expires)
    client = await hass_ws_client(hass)
    command = {"type": "lahems2/battery_mode", "battery": "sensor.battery_power", "mode": "pause"}

    await client.send_json({**command, "id": 1})
    assert (await client.receive_json())["error"]["code"] == "busy"
    assert get_state(hass).fleet_lease == expires

    with patch("custom_components.lahems2.battery_control.utcnow", return_value=expires + timedelta(seconds=1)):
        await client.send_json({**command, "id": 2})
        assert (await client.receive_json())["error"]["code"] == "mode_unavailable"

    await async_clear_lease(hass, entry)
    await async_restore_lease(hass, entry)
    assert get_state(hass).fleet_lease is None


@pytest.mark.parametrize("change", ["shadow_mode", "inputs"])
async def test_change_while_the_lease_is_written_stops_the_dispatch(hass, hass_ws_client, change):
    entry = await _entry(hass, LIVE)
    start = utcnow() + timedelta(minutes=5)
    offer = {"reason": None, "request_id": "reviewed", "request": {
        "request_id": "reviewed", "start": start.isoformat(), "expires_at": (start + timedelta(minutes=15)).isoformat()}}
    calls = []

    async def script(call):
        calls.append(call)
        return {"request_id": "reviewed", "accepted": True}

    async def save_then_change(*args):
        await async_save_lease(*args)
        if change == "inputs":
            offer["request_id"] = "different inputs"
        else:
            hass.config_entries.async_update_entry(entry, data={SETTINGS: {OPERATING_MODE: SHADOW}})

    hass.services.async_register("script", "fleet", script, supports_response=SupportsResponse.ONLY)
    client = await hass_ws_client(hass)
    with (
        patch.object(entry.runtime_data, "fresh_fleet_offers", side_effect=lambda: ("script.fleet", {"zero_grid": offer})),
        patch("custom_components.lahems2.fleet_dispatch.async_save_lease", save_then_change),
    ):
        await client.send_json({"id": 1, "type": "lahems2/fleet_dispatch", "mode": "zero_grid", "request_id": "reviewed"})
        assert (await client.receive_json())["error"]["code"] == "plan_changed"
    assert not calls
    await async_restore_lease(hass, entry)
    assert get_state(hass).fleet_lease is None


async def test_battery_and_fleet_commands_share_lock(hass, hass_ws_client):
    await _entry(hass, LIVE)
    client = await hass_ws_client(hass)

    async with get_state(hass).command_lock:
        await client.send_json({
            "id": 1, "type": "lahems2/battery_mode", "battery": "sensor.battery_power", "mode": "pause",
        })
        assert (await client.receive_json())["error"]["code"] == "busy"
        await client.send_json({
            "id": 2, "type": "lahems2/fleet_dispatch", "mode": "zero_grid", "request_id": "reviewed",
        })
        assert (await client.receive_json())["error"]["code"] == "busy"


async def _controlled_battery(hass, domain):
    """A Live Mode entry with one battery whose mode select records every service call."""
    controller = f"{domain}.battery_mode"
    calls = []

    def select_option(call):
        calls.append(call.data["option"])
        hass.states.async_set(controller, call.data["option"], {"options": ["Pause", "Max charge"]})

    hass.states.async_set(controller, "Pause", {"options": ["Pause", "Max charge"]})
    hass.services.async_register(domain, "select_option", select_option)
    control = {"enabled": True, "entity": {"entity_id": controller}, "modes": {"pause": "Pause", "max_buy": "Max charge"}}
    if domain == "input_select":
        hass.states.async_set("automation.battery_mode", "on")
        control["guard"] = {"entity_id": "automation.battery_mode"}
    battery = {BINDINGS: {"battery_power": {"entity_id": "sensor.battery_power"},
                          "battery_soc": {"entity_id": "sensor.battery_soc"}}, CONTROL: control}
    battery[COMMISSIONING] = {"fingerprint": fingerprint(battery)}
    entry = MockConfigEntry(domain=DOMAIN, data={SETTINGS: {OPERATING_MODE: LIVE}, BATTERIES: [battery]})
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry, calls


@pytest.mark.parametrize("domain", ["select", "input_select"])
@pytest.mark.parametrize(("power", "soc", "reason"), [
    (None, "50", "No fresh measured power reading"),
    ("unavailable", "50", "No fresh measured power reading"),
    ("stale", "50", "No fresh measured power reading"),
    ("-800", None, "No fresh state of charge reading"),
    ("-800", "unknown", "No fresh state of charge reading"),
    ("-800", "stale", "No fresh state of charge reading"),
])
async def test_manual_mode_needs_fresh_battery_power_and_soc(hass, hass_ws_client, domain, power, soc, reason):
    entry, calls = await _controlled_battery(hass, domain)
    old = (utcnow() - timedelta(minutes=2, seconds=1)).timestamp()
    for entity_id, value in (("sensor.battery_power", power), ("sensor.battery_soc", soc)):
        if value is not None:
            hass.states.async_set(entity_id, "40" if value == "stale" else value,
                                  timestamp=old if value == "stale" else None)
    control = battery_controls(hass, entry.data[BATTERIES])[0]
    assert control["reason"] == reason
    assert all(mode["reason"] == reason for mode in control["modes"].values())

    client = await hass_ws_client(hass)
    await client.send_json({"id": 1, "type": "lahems2/battery_mode", "battery": "sensor.battery_power", "mode": "max_buy"})
    error = (await client.receive_json())["error"]
    assert (error["code"], error["message"]) == ("mode_unavailable", reason)
    assert not calls
    assert hass.states.get(f"{domain}.battery_mode").state == "Pause"


@pytest.mark.parametrize("domain", ["select", "input_select"])
async def test_fresh_manual_mode_still_honours_lock_and_lease(hass, hass_ws_client, domain):
    entry, calls = await _controlled_battery(hass, domain)
    hass.states.async_set("sensor.battery_power", "-800")
    hass.states.async_set("sensor.battery_soc", "50")
    assert battery_controls(hass, entry.data[BATTERIES])[0]["reason"] is None
    client = await hass_ws_client(hass)
    command = {"type": "lahems2/battery_mode", "battery": "sensor.battery_power", "mode": "max_buy"}

    async with get_state(hass).command_lock:
        await client.send_json({**command, "id": 1})
        assert (await client.receive_json())["error"]["code"] == "busy"
    await async_save_lease(hass, entry, utcnow() + timedelta(minutes=15))
    await client.send_json({**command, "id": 2})
    assert (await client.receive_json())["error"]["code"] == "busy"
    assert not calls

    await async_clear_lease(hass, entry)
    await client.send_json({**command, "id": 3})
    assert (await client.receive_json())["result"] == {
        "reported": True, "option": "Max charge", "helper": domain == "input_select"}
    assert calls == ["Max charge"]


async def test_live_entry_without_a_battery_record_must_confirm_again(hass, hass_ws_client):
    """Migration: Live entries saved before commissioning keep Live Mode but cannot command until checked."""
    battery = {BINDINGS: {"battery_power": {"entity_id": "sensor.battery_power"}},
               "control": {"enabled": True, "entity": {"entity_id": "select.battery_mode"}, "modes": {"pause": "idle"}}}
    hass.states.async_set("select.battery_mode", "charge", {"options": ["idle", "charge"]})
    hass.services.async_register("select", "select_option", lambda call: pytest.fail("command sent"))
    entry = MockConfigEntry(domain=DOMAIN, data={
        SETTINGS: {OPERATING_MODE: LIVE}, "batteries": [battery],
        BINDINGS: {"grid_meter": {"entity_id": "sensor.grid_power"}},  # Live Mode needs a grid meter (T-038).
    })
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    client = await hass_ws_client(hass)
    await client.send_json({"id": 1, "type": "lahems2/battery_mode", "battery": "sensor.battery_power", "mode": "pause"})
    assert (await client.receive_json())["error"]["code"] == "mode_unavailable"

    _, result = await _operating_mode(hass, entry, LIVE)
    assert result["step_id"] == "live_mode_confirm"
    assert "Measured power is missing" in result["description_placeholders"]["readiness"]
