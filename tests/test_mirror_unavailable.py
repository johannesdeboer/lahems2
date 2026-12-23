"""Mirror sensors follow their source into and out of unavailable."""

from unittest.mock import patch

import pytest
from homeassistant.const import STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.core import callback
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.debounce import Debouncer
from pytest_homeassistant.common import MockConfigEntry

from custom_components.lahems2.const import BATTERIES, BINDINGS, DOMAIN, SETTINGS
from custom_components.lahems2.inputs import Inputs

SOURCE = "sensor.ev_power"


@pytest.fixture(autouse=True)
def immediate_snapshot_updates():
    """Rebuild the snapshot on every source change."""
    class ImmediateDebouncer(Debouncer):
        @callback
        def async_schedule_call(self):
            if self.function is not None:
                self.function()

    with patch("custom_components.lahems2.coordinator.Debouncer", ImmediateDebouncer):
        yield


async def test_mirror_unavailable_when_source_is_unavailable_or_missing(hass):
    hass.states.async_set(SOURCE, "800", {"device_class": "power", "unit_of_measurement": "W"})
    entry = MockConfigEntry(domain=DOMAIN, data={
        BINDINGS: {"ev_power": Inputs(hass).bind(SOURCE)}, BATTERIES: [], SETTINGS: {},
    })
    entry.add_to_hass(hass)
    with patch.object(type(hass.services), "async_call", autospec=True):
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()

    mirror = next(
        item.entity_id for item in er.async_entries_for_config_entry(er.async_get(hass), entry.entry_id)
        if "_configured_input_" in item.unique_id
    )
    assert float(hass.states.get(mirror).state) == 800

    hass.states.async_set(SOURCE, STATE_UNAVAILABLE)
    await hass.async_block_till_done()
    assert hass.states.get(mirror).state == STATE_UNAVAILABLE

    hass.states.async_set(SOURCE, STATE_UNKNOWN)
    await hass.async_block_till_done()
    assert hass.states.get(mirror).state == STATE_UNKNOWN

    hass.states.async_set(SOURCE, "650", {"device_class": "power", "unit_of_measurement": "W"})
    await hass.async_block_till_done()
    assert float(hass.states.get(mirror).state) == 650

    hass.states.async_remove(SOURCE)
    await hass.async_block_till_done()
    assert hass.states.get(mirror).state == STATE_UNAVAILABLE
