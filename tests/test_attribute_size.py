"""Verify bounded entity attributes and the panel snapshot subscription."""

import json
from asyncio import timeout
from datetime import timedelta
from unittest.mock import patch

from homeassistant.helpers import entity_registry as er
from homeassistant.util.dt import utcnow
from pytest_homeassistant.common import MockConfigEntry, async_fire_time_changed_exact

from custom_components.lahems2.const import BATTERIES, BINDINGS, DOMAIN, SETTINGS
from custom_components.lahems2.energy import quarter_start_at_or_after
from custom_components.lahems2.inputs import Inputs
from custom_components.lahems2.coordinator import fleet_offers

GRID = "sensor.grid_power"
POWER_ATTRS = {"device_class": "power", "unit_of_measurement": "W"}


async def test_sensor_attributes_and_snapshot_subscription(hass, hass_ws_client):
    """Keep a whole day of two-battery planning out of HA states."""
    now = utcnow()
    start = quarter_start_at_or_after(now)
    quarter = timedelta(minutes=15)
    inputs = Inputs(hass)
    hass.config.currency = "EUR"
    hass.states.async_set(GRID, "1000", POWER_ATTRS)
    bindings = {"grid_meter": inputs.bind(GRID)}
    for role, field, value, attrs in (
        ("demand_forecast", "power_w", 1000, {}),
        ("import_tariff_forecast", "price_per_kwh", 0.3, {"unit_of_measurement": "EUR/kWh"}),
        ("export_tariff_forecast", "price_per_kwh", 0.1, {"unit_of_measurement": "EUR/kWh"}),
    ):
        entity_id = f"sensor.{role}"
        hass.states.async_set(entity_id, "ready", {**attrs, "intervals": [
            {
                "start": (start + index * quarter).isoformat(),
                "end": (start + (index + 1) * quarter).isoformat(),
                field: value,
            }
            for index in range(96)
        ]})
        bindings[role] = inputs.bind(entity_id)

    batteries = []
    for index in range(2):
        power, soc = f"sensor.battery_{index}_power", f"sensor.battery_{index}_soc"
        hass.states.async_set(power, "0", POWER_ATTRS)
        hass.states.async_set(soc, "50", {"unit_of_measurement": "%"})
        batteries.append({
            BINDINGS: {"battery_power": inputs.bind(power), "battery_soc": inputs.bind(soc)},
            "capacity": 5, "reserve": 10, "charge_limit": 2000, "discharge_limit": 2000,
            "power_sign": "positive_charge",
        })

    entry = MockConfigEntry(domain=DOMAIN, data={
        BINDINGS: bindings,
        BATTERIES: batteries,
        SETTINGS: {"pellet_enabled": True, "wood_price_per_kg": 1, "wood_useful_heat_kwh_per_kg": 4},
    })
    entry.add_to_hass(hass)
    with (
        patch("custom_components.lahems2.coordinator.utcnow", return_value=now),
        patch("custom_components.lahems2.coordinator.fleet_offers", wraps=fleet_offers) as offers,
    ):
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done(wait_background_tasks=True)
        client = await hass_ws_client(hass)
        await client.send_json({"id": 1, "type": "lahems2/subscribe_snapshot"})
        assert (await client.receive_json())["success"]
        async with timeout(2):
            message = await client.receive_json()
        assert message["id"] == 1
        energy = message["event"]["energy_balance"]
        assert len(energy["shadow_plan"]["intervals"]) == 96
        assert len(energy["batteries"]) == 2

        offers.reset_mock()
        hass.states.async_set(GRID, "1100", POWER_ATTRS)
        await hass.async_block_till_done()
        async_fire_time_changed_exact(hass, utcnow() + timedelta(seconds=2.1))
        async with timeout(2):
            update = await client.receive_json()
        assert update["event"]["energy_balance"]["shadow_plan"] == energy["shadow_plan"]
        assert any(
            row["entity_id"] == GRID and row["reading"] == "1100"
            for row in update["event"]["data_status"]["roles"].values()
        )
        registry_entries = er.async_entries_for_config_entry(er.async_get(hass), entry.entry_id)
        assert registry_entries
        for registered in registry_entries:
            state = hass.states.get(registered.entity_id)
            assert len(json.dumps(dict(state.attributes)).encode()) < 2048, registered.entity_id
        offers.assert_called_once()

        await client.send_json({"id": 2, "type": "unsubscribe_events", "subscription": 1})
        async with timeout(2):
            result = await client.receive_json()
            while result["id"] == 1:
                result = await client.receive_json()
        assert result["id"] == 2 and result["success"]
        assert await hass.config_entries.async_unload(entry.entry_id)


async def test_input_burst_rebuilds_once_then_refreshes_latest_state(hass):
    hass.states.async_set(GRID, "0", POWER_ATTRS)
    entry = MockConfigEntry(domain=DOMAIN, data={BINDINGS: {"grid_meter": Inputs(hass).bind(GRID)}})
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    coordinator = entry.runtime_data
    inputs = coordinator._inputs
    now = utcnow()
    async_fire_time_changed_exact(hass, now + timedelta(seconds=2.1))
    await hass.async_block_till_done()
    async_fire_time_changed_exact(hass, now + timedelta(seconds=4.2))
    await hass.async_block_till_done()

    with patch.object(inputs, "snapshot", wraps=inputs.snapshot) as rebuild:
        for index in range(1, 11):
            hass.states.async_set(GRID, str(index), POWER_ATTRS)
            await hass.async_block_till_done()
            async_fire_time_changed_exact(hass, now + timedelta(milliseconds=index * 90))
        await hass.async_block_till_done()
        rebuild.assert_called_once()

        async_fire_time_changed_exact(hass, now + timedelta(seconds=2.1))
        await hass.async_block_till_done()
        assert rebuild.call_count == 2
        assert coordinator.data["snapshot"]["energy"]["grid_w"] == 10

    assert await hass.config_entries.async_unload(entry.entry_id)
