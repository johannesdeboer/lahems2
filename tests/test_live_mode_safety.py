"""Live Mode needs explicit confirmation; a fleet lease survives a restart."""

from datetime import timedelta
from unittest.mock import patch

from homeassistant.data_entry_flow import FlowResultType
from homeassistant.util.dt import utcnow
from pytest_homeassistant.common import MockConfigEntry

from custom_components.lahems2.battery_control import async_clear_lease, async_restore_lease, async_save_lease
from custom_components.lahems2.const import DOMAIN, FLEET_LEASE, LIVE, OPERATING_MODE, SETTINGS, SHADOW


async def _entry(hass, mode):
    entry = MockConfigEntry(domain=DOMAIN, data={SETTINGS: {OPERATING_MODE: mode}})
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
    assert (entry.options or entry.data)[SETTINGS][OPERATING_MODE] == SHADOW

    manager, result = await _operating_mode(hass, entry, LIVE)
    result = await manager.async_configure(result["flow_id"], {"confirm": True})
    assert result["type"] == FlowResultType.CREATE_ENTRY
    assert entry.options[SETTINGS][OPERATING_MODE] == LIVE


async def test_staying_in_live_mode_needs_no_new_confirmation(hass):
    entry = await _entry(hass, LIVE)
    _, result = await _operating_mode(hass, entry, LIVE)
    assert result["type"] == FlowResultType.CREATE_ENTRY


async def test_saved_lease_blocks_battery_mode_after_restart_until_expiry(hass, hass_ws_client):
    entry = await _entry(hass, LIVE)
    expires = utcnow() + timedelta(minutes=15)
    await async_save_lease(hass, entry, expires)
    hass.data.pop(FLEET_LEASE)  # a restart loses hass.data; only the Store remains
    client = await hass_ws_client(hass)
    command = {"type": "lahems2/battery_mode", "battery": "sensor.battery_power", "mode": "pause"}

    await client.send_json({**command, "id": 1})
    assert (await client.receive_json())["error"]["code"] == "busy"
    assert hass.data[FLEET_LEASE] == expires

    with patch("custom_components.lahems2.battery_control.utcnow", return_value=expires + timedelta(seconds=1)):
        await client.send_json({**command, "id": 2})
        assert (await client.receive_json())["error"]["code"] == "mode_unavailable"

    await async_clear_lease(hass, entry)
    await async_restore_lease(hass, entry)
    assert FLEET_LEASE not in hass.data
