"""Tests for the battery forecast Store and the Recorder compare path."""

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import patch

from homeassistant.core import State

from custom_components.lahems2.battery_recorder import BatteryRecorder
from custom_components.lahems2.const import BATTERIES

NOW = datetime(2026, 12, 1, 12, 0, tzinfo=UTC)
START, END = NOW + timedelta(minutes=15), NOW + timedelta(minutes=30)
KEY = "lahems2.entry1.battery_predictions"
ENERGY = {"batteries": [
    {"soc_entity_id": "sensor.home_soc", "power_entity_id": "sensor.home_power", "capacity_kwh": 10},
    {"soc_entity_id": "sensor.shed_soc", "power_entity_id": "sensor.shed_power", "capacity_kwh": 5},
]}
PROFILE = {BATTERIES: [{"power_sign": "positive_discharge"}, {}]}
PLAN = {"status": "Available", "battery_start_soc_percent": [50, 40], "intervals": [{
    "start": START.isoformat(), "end": END.isoformat(),
    "battery_end_soc_percent": [52, 41], "battery_power_w": [1000, 500],
}]}


def recorder(hass):
    return BatteryRecorder(hass, SimpleNamespace(entry_id="entry1"), PROFILE)


def state(entity_id, value, unit, at):
    return State(entity_id, value, {"unit_of_measurement": unit}, last_updated=at)


async def test_load_empty_and_saved_store(hass, hass_storage):
    battery = recorder(hass)
    await battery.async_load()
    assert battery.predictions == {}

    hass_storage[KEY] = {"version": 1, "key": KEY, "data": {"x": {"start": "y"}}}
    await battery.async_load()
    assert battery.predictions == {"x": {"start": "y"}}


def test_sources_map_power_sign(hass):
    sources = recorder(hass).sources(ENERGY)
    assert [(row["soc"], row["power"], row["sign"], row["capacity"]) for row in sources] == [
        ("sensor.home_soc", "sensor.home_power", -1, 10),
        ("sensor.shed_soc", "sensor.shed_power", 1, 5),
    ]


async def test_freeze_saves_new_forecast_and_prunes_old(hass, hass_storage):
    battery = recorder(hass)
    old = (NOW - timedelta(days=8)).isoformat()
    battery.predictions = {old: {"start": old, "batteries": []}}

    await battery.async_freeze(PLAN, ENERGY, NOW)
    assert list(battery.predictions) == [END.isoformat()]
    assert hass_storage[KEY]["data"] == battery.predictions
    assert [row["target_w"] for row in battery.predictions[END.isoformat()]["batteries"]] == [1000, 500]

    # Same quarter again: nothing changes, so the Store is not written.
    del hass_storage[KEY]
    await battery.async_freeze(PLAN, ENERGY, NOW)
    assert KEY not in hass_storage


async def test_compare_without_elapsed_forecast_skips_recorder(hass):
    battery = recorder(hass)
    await battery.async_freeze(PLAN, ENERGY, NOW)
    with patch("custom_components.lahems2.battery_recorder.get_instance") as instance:
        assert await battery.async_compare(ENERGY, NOW) == []
    instance.assert_not_called()


async def test_compare_reads_recorder_history(hass):
    battery = recorder(hass)
    await battery.async_freeze(PLAN, ENERGY, NOW)
    later = END + timedelta(minutes=5)
    history = {
        "sensor.home_soc": [state("sensor.home_soc", "50", "%", NOW), state("sensor.home_soc", "52.5", "%", END)],
        # Discharge-positive sensor: -1 kW means charging at 1000 W.
        "sensor.home_power": [state("sensor.home_power", "-1", "kW", NOW)],
        # A SoC sensor without "%" is not usable.
        "sensor.shed_soc": [state("sensor.shed_soc", "41", "kWh", NOW)],
        "sensor.shed_power": [state("sensor.shed_power", "500", "W", NOW)],
    }
    executor = SimpleNamespace(async_add_executor_job=hass.async_add_executor_job)
    with (
        patch("custom_components.lahems2.battery_recorder.get_instance", return_value=executor),
        patch("custom_components.lahems2.battery_recorder.history.get_significant_states",
              return_value=history) as significant,
    ):
        home, shed = await battery.async_compare(ENERGY, later)

    _, start, now, ids = significant.call_args.args[:4]
    assert (start, now) == (START, later)
    assert ids == sorted(history)
    assert significant.call_args.kwargs == {"significant_changes_only": False}

    assert home["soc_entity_id"] == "sensor.home_soc"
    assert home["samples"] == 1
    assert home["mae_pp"] == 0.5
    assert home["recent"][0]["comparable"] is True
    assert home["recent"][0]["direction"] == "charge"
    assert home["learning"]["charge"] == {"samples": 1, "correction_pp": None}
    assert shed["samples"] == 0
    assert shed["mae_pp"] is None
