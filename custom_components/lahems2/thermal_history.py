"""Read Recorder history for the configured space-heating sources."""

from bisect import bisect_right
from datetime import timedelta

from homeassistant.components.recorder import get_instance, history

from .energy import QUARTER, watts
from .thermal import Observation, celsius, fit

_HISTORY_LENGTH = timedelta(days=3)


class _Series:
    """Piecewise constant Recorder values with explicit unknown periods."""

    def __init__(self, states, convert):
        self.times = [state.last_updated for state in states]
        self.values = [convert(state) for state in states]

    def at(self, time):
        index = bisect_right(self.times, time) - 1
        if index >= 0:
            return self.values[index]
        return None

    def average(self, start, end):
        value = self.at(start)
        total = 0.0
        cursor = start
        first, last = bisect_right(self.times, start), bisect_right(self.times, end)
        for index in range(first, last):
            time = self.times[index]
            if time == end:
                break
            if value is None:
                return None
            total += (time - cursor).total_seconds() * value
            cursor, value = time, self.values[index]
        if value is None:
            return None
        return (total + (end - cursor).total_seconds() * value) / QUARTER.total_seconds()


def _temperature(state):
    value = celsius(state.state, state.attributes.get("unit_of_measurement"))
    return value if value is not None and -60 <= value <= 65 else None


def _power(state):
    value = watts(state.state, state.attributes.get("unit_of_measurement"))
    return value if value is not None and 0 <= value <= 30000 else None


def _pellet_request(state):
    return {"off": 0, "on": 1}.get(state.state)


def _fit_from_history(hass, end, source_ids):
    start = end - _HISTORY_LENGTH
    states = history.get_significant_states(
        hass, start, end, list(source_ids), significant_changes_only=False,
    )
    indoor, outdoor, power = (
        _Series(states.get(entity_id, ()), convert)
        for entity_id, convert in zip(source_ids[:3], (_temperature, _temperature, _power), strict=True)
    )
    pellet = _Series(states.get(source_ids[3], ()), _pellet_request) if len(source_ids) == 4 else None
    observations = []
    while (next_quarter := start + QUARTER) <= end:
        values = indoor.at(start), outdoor.average(start, next_quarter), power.average(start, next_quarter), indoor.at(next_quarter)
        if None not in values and (pellet is None or pellet.average(start, next_quarter) == 0):
            if abs(values[3] - values[0]) <= 1:
                observations.append(Observation(start, *values))
        start = next_quarter
    return fit(observations)


async def async_fit_from_history(hass, now, source_ids):
    end = now.replace(minute=now.minute // 15 * 15, second=0, microsecond=0)
    return await get_instance(hass).async_add_executor_job(_fit_from_history, hass, end, source_ids)
