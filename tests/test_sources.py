"""Exercise Energy-based source suggestions against HA device and entity registries."""

import pytest
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant.common import MockConfigEntry

from custom_components.lahems2.const import BATTERY_ROLES
from custom_components.lahems2.inputs import Inputs
from custom_components.lahems2.sources import _V2G_POWER, V2G_INPUTS, Sources, meter_channel

POWER = {"device_class": "power", "unit_of_measurement": "W"}
SOC = {"device_class": "battery", "unit_of_measurement": "%"}


@pytest.mark.parametrize(("name", "unit", "channel"), [
    ("l1 l2 power", "W", None),
    ("grid voltage", "V", None),
    ("phase 1 current", "A", "phase_l1_current"),
    ("current", "A", None),
    ("l2 import export", "W", None),
    ("l2 import", "W", "phase_l2_import"),
    ("l3 power", "kW", "phase_l3_power"),
    ("grid power", "kW", "grid_meter"),
    ("grid import", "W", None),
    ("max power", "W", None),
])
def test_meter_channel(name, unit, channel):
    assert meter_channel(name, unit) == channel


def device_with(hass, name, entities, *, name_by_user=None):
    """Create one device with registry entries and states; return the device and entity ids."""
    entry = MockConfigEntry(domain="test")
    entry.add_to_hass(hass)
    device = dr.async_get(hass).async_get_or_create(
        config_entry_id=entry.entry_id, identifiers={("test", name)}, name=name,
    )
    if name_by_user:
        device = dr.async_get(hass).async_update_device(device.id, name_by_user=name_by_user)
    registry = er.async_get(hass)
    ids = {}
    for object_id, (attributes, disabled) in entities.items():
        domain, _, object_id = object_id.partition(".")
        entity = registry.async_get_or_create(
            domain, "test", f"{name}_{object_id}", suggested_object_id=object_id, device_id=device.id,
            disabled_by=er.RegistryEntryDisabler.USER if disabled else None,
        )
        hass.states.async_set(entity.entity_id, "1", attributes)
        ids[object_id] = entity.entity_id
    return device, ids


def sources(hass, **prefs):
    return Sources(Inputs(hass), prefs)


async def test_compatible_requires_percent_soc(hass):
    hass.states.async_set("sensor.soc", "50", SOC)
    hass.states.async_set("sensor.soc_raw", "50", {"device_class": "battery"})
    source = sources(hass)
    assert source._compatible("sensor.soc", "battery_soc")
    assert not source._compatible("sensor.soc_raw", "ev_soc")


async def test_defaults_fall_back_to_grid_energy_counter(hass):
    hass.states.async_set("sensor.grid_energy", "1", {"device_class": "energy", "unit_of_measurement": "kWh"})
    grid = {"type": "grid", "stat_energy_from": "sensor.grid_energy"}
    assert sources(hass, energy_sources=[grid]).defaults() == {"grid_meter": "sensor.grid_energy"}


async def test_defaults_prefer_combined_reading_of_one_meter(hass):
    """Treat tariff counters on one device as one grid connection."""
    _, ids = device_with(hass, "p1", {
        "sensor.p1_low": ({"device_class": "energy"}, False), "sensor.p1_high": ({"device_class": "energy"}, False),
        "sensor.p1_power": (POWER, False), "sensor.p1_net": (POWER, False),
    })
    grid = [
        {"type": "grid", "stat_energy_from": ids["p1_low"], "stat_rate": ids["p1_power"]},
        {"type": "grid", "stat_energy_from": ids["p1_high"], "stat_rate": ids["p1_net"],
         "power_config": {"stat_rate_from": "sensor.a", "stat_rate_to": "sensor.b"}},
    ]
    assert sources(hass, energy_sources=grid).defaults() == {"grid_meter": ids["p1_net"]}


async def test_device_defaults_pick_unique_device_roles(hass):
    """Ignore limits and targets; require schedules and plug sensors to look the part."""
    device, ids = device_with(hass, "store", {
        "sensor.store_power": (POWER, False),
        "sensor.store_max_charge_power": (POWER, False),
        "sensor.store_soc": (SOC, False),
        "sensor.store_target_soc": (SOC, False),
        "sensor.store_schedule": ({"intervals": []}, False),
        "sensor.store_status": ({}, False),
    })
    source = sources(hass)
    assert source.device_defaults(device.id, BATTERY_ROLES) == {
        "battery_power": ids["store_power"], "battery_soc": ids["store_soc"],
        "battery_schedule": ids["store_schedule"],
    }
    charger, ids = device_with(hass, "charger", {
        "binary_sensor.charger_plugged": ({}, False),
        "binary_sensor.charger_fault": ({}, False),
        "sensor.charger_departure": ({"device_class": "timestamp"}, False),
    })
    assert source.device_defaults(charger.id, ("ev_connected", "ev_departure")) == {
        "ev_connected": ids["charger_plugged"], "ev_departure": ids["charger_departure"],
    }
    assert source.device_defaults(None, BATTERY_ROLES) == {}


async def test_meter_defaults_skip_disabled_and_other_domains(hass):
    """Keep phase import/export only as complete pairs on a sensor device."""
    device, ids = device_with(hass, "meter", {
        "sensor.meter_power": (POWER, False),
        "sensor.meter_power_l1": (POWER, True),
        "binary_sensor.meter_l2_power": (POWER, False),
        "sensor.meter_l2_import": (POWER, False),
        "sensor.meter_l2_export": (POWER, False),
        "sensor.meter_l3_import": (POWER, False),
    })
    source = sources(hass)
    assert source.meter_defaults(device.id) == {
        "grid_meter": ids["meter_power"],
        "phase_l2_import": ids["meter_l2_import"],
        "phase_l2_export": ids["meter_l2_export"],
    }
    assert source.meter_defaults(device.id, backup=True)["backup_grid_meter"] == ids["meter_power"]


async def test_storage_label_and_battery_defaults_use_the_device(hass):
    """Name storage by its device and merge Energy fields with device siblings."""
    device, ids = device_with(hass, "store", {
        "sensor.store_power": (POWER, False), "sensor.store_soc": (SOC, False),
    }, name_by_user="Garage battery")
    row = {"type": "battery", "stat_energy_from": "sensor.store_out", "stat_rate": ids["store_power"], "capacity": 10}
    source = sources(hass, energy_sources=[row])
    assert source.storage_label("sensor.store_out", row) == "Garage battery (sensor.store_out)"
    assert source.storage_label("sensor.other", {}) == "sensor.other"
    assert source.battery_defaults("sensor.store_out", None) == {
        "battery_power": ids["store_power"], "battery_soc": ids["store_soc"],
        "power_sign": "positive_discharge", "capacity": 10,
    }
    assert source.battery_defaults("sensor.unknown", device.id)["battery_power"] == ids["store_power"]


async def test_ev_defaults_prefer_energy_rows_and_v2g_power(hass):
    hass.states.async_set("sensor.ev_rate", "0", POWER)
    hass.states.async_set("sensor.ev_soc", "60", SOC)
    row = {"type": "battery", "stat_rate": "sensor.ev_rate", "stat_soc": "sensor.ev_soc"}
    source = sources(hass, energy_sources=[row])
    assert source.ev_defaults(False, "sensor.ev_rate", None) == {
        "ev_power": "sensor.ev_rate", "ev_positive_discharge": True, "ev_soc": "sensor.ev_soc",
    }
    hass.states.async_set(_V2G_POWER, "0", POWER)
    hass.states.async_set(V2G_INPUTS["ev_connected"], "on", {"device_class": "plug"})
    assert source.ev_defaults(True, "sensor.ev_rate", None) == {
        "ev_connected": V2G_INPUTS["ev_connected"], "ev_power": _V2G_POWER, "ev_positive_discharge": False,
    }


async def test_storage_identity_ignores_empty_ids(hass):
    source = sources(hass, energy_sources=[{"type": "battery", "stat_rate": "sensor.rate"}])
    assert source.storage_identity(None) is None
    assert not source.same_storage(None, "sensor.rate")
    assert source.same_storage("sensor.rate", "sensor.other", "sensor.rate")


async def test_profile_requires_metadata_and_unique_compatible_siblings(hass):
    device, _ = device_with(hass, "Storage", {})
    registry = er.async_get(hass)

    def sensor(unique_id, attributes, *, platform="sessy", disabled=False):
        entry = registry.async_get_or_create(
            "sensor", platform, unique_id, device_id=device.id,
            disabled_by=er.RegistryEntryDisabler.USER if disabled else None,
        )
        hass.states.async_set(entry.entity_id, "1", attributes)
        return entry.entity_id

    power = sensor("pack-sensor-power", POWER)
    soc = sensor("pack-sensor-stateofcharge", {"unit_of_measurement": "%"})
    sensor("other-sensor-power", POWER, platform="test")
    sensor("wrong-sensor-power", {**POWER, "unit_of_measurement": "kW"})
    sensor("disabled-sensor-power", POWER, disabled=True)
    sensor("auxiliary", POWER)
    source = sources(hass)
    source._profiles = await source.async_load_battery_profiles()
    assert source.single_battery_defaults(None) == {}
    assert source.device_defaults(device.id, BATTERY_ROLES) == {}
    dr.async_get(hass).async_update_device(device.id, manufacturer="Sessy", model="Sessy Battery")
    expected = {"battery_power": power, "battery_soc": soc}
    assert source.single_battery_defaults(None) == expected
    assert source.single_battery_defaults(power) == {}
    assert source.battery_defaults(None, device.id) == expected
    sensor("second-sensor-power", POWER)
    assert source.battery_defaults(None, device.id) == {"battery_soc": soc}


async def test_energy_storage_does_not_borrow_other_devices_or_rows(hass):
    first, ids = device_with(hass, "First", {
        "sensor.first_power": (POWER, False), "sensor.other_soc": (SOC, False),
    })
    second, _ = device_with(hass, "Second", {"sensor.second_soc": (SOC, False)})
    source = sources(hass, energy_sources=[
        {"type": "battery", "stat_rate": ids["first_power"]},
        {"type": "battery", "stat_rate": "sensor.other_power", "stat_soc": ids["other_soc"]},
    ])
    for device in (first, second):
        assert source.battery_defaults(ids["first_power"], device.id) == {
            "battery_power": ids["first_power"], "power_sign": "positive_discharge",
        }
