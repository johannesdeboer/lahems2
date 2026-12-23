"""Test that mirror sensors become unavailable when their source is unavailable."""

import pytest
from homeassistant.components.sensor import SensorDeviceClass
from homeassistant.const import STATE_UNAVAILABLE
from homeassistant.core import HomeAssistant


@pytest.mark.parametrize("sensor_class", ["ConfiguredInput"])
async def test_mirror_sensor_unavailable_when_source_is_unavailable(
    hass: HomeAssistant, sensor_class: str
) -> None:
    """Test that a mirror sensor becomes unavailable when its source is unavailable."""
    # Set up the integration with a ConfiguredInput sensor
    entry = hass.config_entries.async_entries("lahems2")[0]
    coordinator = entry.runtime_data

    # Get the ConfiguredInput entity
    entities = [
        entity for entity in coordinator._entry.runtime_data.entities
        if isinstance(entity, coordinator._entry.runtime_data.__class__.__bases__[0])
    ]
    configured_input_entity = None
    for entity in entities:
        if isinstance(entity, coordinator._entry.runtime_data.__class__.__bases__[0]):
            configured_input_entity = entity
            break

    # Check that the sensor is available initially
    assert configured_input_entity.available is True

    # Set the source entity to unavailable
    hass.states.async_set("sensor.test_source", STATE_UNAVAILABLE)

    # Refresh the coordinator to update the sensor state
    await coordinator.async_refresh()

    # Check that the mirror sensor is now unavailable
    assert configured_input_entity.available is False
