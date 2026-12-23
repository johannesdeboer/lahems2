"""Check how Recorder history becomes thermal fit observations."""

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from custom_components.lahems2 import thermal_history
from custom_components.lahems2.energy import QUARTER
from custom_components.lahems2.thermal_history import (
    _fit_from_history,
    _pellet_request,
    _power,
    _temperature,
    async_fit_from_history,
)

END = datetime(2026, 12, 5, 12, tzinfo=UTC)
START = END - timedelta(days=3)
SOURCES = ("sensor.indoor", "climate.heat_pump", "sensor.heat_power")


def _row(value, time=START, unit=None):
    return SimpleNamespace(state=value, attributes={"unit_of_measurement": unit}, last_updated=time)


def _fit(rows, sources=SOURCES) -> list:
    """Run the history read with made-up rows; return the observations given to fit."""
    with (
        patch.object(thermal_history.history, "get_significant_states", return_value=rows) as read,
        patch.object(thermal_history, "fit", side_effect=lambda observations: observations),
    ):
        observations = _fit_from_history(None, END, sources)
    read.assert_called_once_with(None, START, END, list(sources), significant_changes_only=False)
    return observations


def test_temperature_converts_units_and_rejects_implausible_values():
    assert _temperature(_row("21.5", unit="°C")) == 21.5
    assert _temperature(_row("50", unit="°F")) == 10
    assert _temperature(_row("-60", unit="°C")) == -60
    assert _temperature(_row("65", unit="°C")) == 65
    assert _temperature(_row("-61", unit="°C")) is None
    assert _temperature(_row("66", unit="°C")) is None
    assert _temperature(_row("unavailable", unit="°C")) is None


def test_power_converts_units_and_rejects_implausible_values():
    assert _power(_row("1.5", unit="kW")) == 1500
    assert _power(_row("0", unit="W")) == 0
    assert _power(_row("30000", unit="W")) == 30000
    assert _power(_row("-1", unit="W")) is None
    assert _power(_row("30001", unit="W")) is None
    assert _power(_row("500", unit="Wh")) is None


def test_pellet_request_maps_only_on_and_off():
    assert _pellet_request(_row("off")) == 0
    assert _pellet_request(_row("on")) == 1
    assert _pellet_request(_row("unavailable")) is None


def test_every_complete_quarter_becomes_an_observation():
    rows = {
        "sensor.indoor": [_row("20", unit="°C"), _row("20.5", START + timedelta(hours=1), "°C")],
        "climate.heat_pump": [_row("5", unit="°C")],
        "sensor.heat_power": [_row("2", unit="kW")],
    }
    observations = _fit(rows)
    assert len(observations) == 3 * 24 * 4
    first, fourth, fifth = observations[0], observations[3], observations[4]
    assert (first.start, first.indoor_c, first.outdoor_c, first.heat_w, first.end_c) == (START, 20, 5, 2000, 20)
    assert (fourth.indoor_c, fourth.end_c) == (20, 20.5)
    assert fifth.start == START + timedelta(hours=1)
    assert observations[-1].start == END - QUARTER


def test_quarters_with_missing_values_or_jumps_are_skipped():
    rows = {
        "sensor.indoor": [
            _row("20", unit="°C"),
            _row("22", START + timedelta(hours=1), "°C"),  # jump of 2 °C: quarter before it is skipped
            _row("unavailable", START + timedelta(hours=2), "°C"),
            _row("22", START + timedelta(hours=3), "°C"),
        ],
        "climate.heat_pump": [_row("5", unit="°C")],
        # Power starts one quarter late, so the first quarter has no average.
        "sensor.heat_power": [_row("500", START + QUARTER, "W")],
    }
    starts = {row.start for row in _fit(rows)}
    assert START not in starts
    assert START + QUARTER in starts
    assert START + timedelta(minutes=45) not in starts
    assert START + timedelta(hours=1) in starts
    assert not any(START + timedelta(minutes=105) <= start < START + timedelta(hours=3) for start in starts)
    assert START + timedelta(hours=3) in starts


def test_missing_entities_give_no_observations():
    assert _fit({}) == []


def test_pellet_stove_quarters_are_excluded_unless_it_is_off_all_quarter():
    sources = (*SOURCES, "binary_sensor.pellet_stove")
    rows = {
        "sensor.indoor": [_row("20", unit="°C")],
        "climate.heat_pump": [_row("5", unit="°C")],
        "sensor.heat_power": [_row("0", unit="W")],
        "binary_sensor.pellet_stove": [
            _row("off"),
            _row("on", START + timedelta(minutes=20)),  # partly on: quarter 1 excluded
            _row("off", START + timedelta(hours=1)),
            _row("unknown", START + timedelta(hours=2)),  # unknown: excluded
        ],
    }
    starts = [row.start for row in _fit(rows, sources)]
    assert starts == [START] + [START + timedelta(hours=1) + index * QUARTER for index in range(4)]


async def test_async_fit_rounds_now_down_to_the_quarter_and_uses_the_recorder_executor():
    recorder = SimpleNamespace(async_add_executor_job=AsyncMock(return_value="model"))
    now = datetime(2026, 12, 5, 12, 44, 59, 123, tzinfo=UTC)
    with patch.object(thermal_history, "get_instance", return_value=recorder) as instance:
        assert await async_fit_from_history("hass", now, SOURCES) == "model"
    instance.assert_called_once_with("hass")
    recorder.async_add_executor_job.assert_awaited_once_with(
        _fit_from_history, "hass", datetime(2026, 12, 5, 12, 30, tzinfo=UTC), SOURCES,
    )
