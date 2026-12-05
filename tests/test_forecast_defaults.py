"""Check the automatic history and hourly weather forecast inputs."""

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import patch
from zoneinfo import ZoneInfo

from custom_components.lahems2.demand_history import _profiles_from_history, project
from custom_components.lahems2.energy import QUARTER
from custom_components.lahems2.forecast_sources import hourly_outdoor_temperature


def test_weather_converts_hourly_values_without_filling_gaps():
    entity = "weather.home"
    start = datetime(2026, 12, 5, 10, tzinfo=UTC)
    rows = {entity: {"forecast": [
        {"datetime": start.isoformat(), "temperature": 50},
        {"datetime": (start + timedelta(hours=2)).isoformat(), "temperature": 41},
    ]}}
    series = hourly_outdoor_temperature(rows, entity, "°F")
    assert [series[start + index * QUARTER] for index in range(4)] == [10] * 4
    assert start + timedelta(hours=1) not in series
    assert series[start + timedelta(hours=2)] == 5


def test_historical_demand_uses_local_quarters_signed_flows_and_distinct_days():
    zone = ZoneInfo("Europe/Amsterdam")
    start = datetime(2026, 12, 1, 7, tzinfo=UTC)  # Tuesday, 08:00 local
    rows = {}
    for entity, power in {
        "sensor.grid": "0.8", "sensor.pv": "0.2", "sensor.ev": "0.3",
        "sensor.battery": "-0.1", "sensor.heat": "0.4",
    }.items():
        rows[entity] = [
            SimpleNamespace(
                state=value, attributes={"unit_of_measurement": "kW"},
                last_updated=start + timedelta(days=day) + offset,
            )
            for day in (0, 1)
            for offset, value in ((timedelta(), power), (QUARTER, "unavailable"))
        ]
    meters = (
        ("sensor.grid", 1, False), ("sensor.pv", 1, True),
        ("sensor.ev", -1, False), ("sensor.battery", -1, False),
    )
    with patch("custom_components.lahems2.demand_history.history.get_significant_states", return_value=rows):
        household, heating = _profiles_from_history(
            None, start + timedelta(days=3), zone, meters, "sensor.heat",
        )
    thursday = start + timedelta(days=2)
    assert project(household, thursday, zone) == {thursday: 800}
    assert project(heating, thursday, zone) == {thursday: 400}
    assert project(household, start + timedelta(days=4), zone) == {}
