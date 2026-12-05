"""Build quarter-hour demand estimates from Home Assistant Recorder."""

from collections import defaultdict
from datetime import timedelta
from statistics import median

from homeassistant.components.recorder import get_instance, history

from .energy import QUARTER, watts
from .model import numeric_value
from .recorder_series import RecordedSeries

_HISTORY_LENGTH = timedelta(days=7)
_MIN_DAYS = 2


def _local_slot(time, zone):
    local = time.astimezone(zone)
    return (local.weekday() >= 5, local.hour, local.minute), local.date()


def time_profile(values, zone):
    """Use the median of comparable local-time quarters from distinct days."""
    slots = defaultdict(dict)
    for start, value in values.items():
        slot, day = _local_slot(start, zone)
        slots[slot][day] = value
    return {slot: median(days.values()) for slot, days in slots.items() if len(days) >= _MIN_DAYS}


def project(profile, start, zone):
    """Look up matching quarters and leave gaps where history was insufficient."""
    quarters = (start + index * QUARTER for index in range(96))
    return {quarter: profile[slot] for quarter in quarters if (slot := _local_slot(quarter, zone)[0]) in profile}


def _profiles_from_history(hass, end, zone, household, heat_pump):
    start = end - _HISTORY_LENGTH
    source_ids = {row[0] for row in household}
    if heat_pump:
        source_ids.add(heat_pump)
    states = history.get_significant_states(
        hass, start, end, sorted(source_ids), significant_changes_only=False,
    )

    def recorded(entity_id, nonnegative=False):
        def power(state):
            value = watts(state.state, state.attributes.get("unit_of_measurement"))
            return value if value is not None and (not nonnegative or value >= 0) else None

        return RecordedSeries(states.get(entity_id, ()), power)

    meters = [(recorded(entity_id, nonnegative), sign) for entity_id, sign, nonnegative in household]
    heating = recorded(heat_pump, True) if heat_pump else None
    demand_values, heating_values = {}, {}
    while (next_quarter := start + QUARTER) <= end:
        readings = [meter.average(start, next_quarter) for meter, _ in meters]
        if readings and None not in readings:
            total = numeric_value(sum(power * sign for power, (_, sign) in zip(readings, meters, strict=True)))
            if total is not None and total >= 0:
                demand_values[start] = total
        if heating is not None and (power := heating.average(start, next_quarter)) is not None:
            heating_values[start] = power
        start = next_quarter
    return time_profile(demand_values, zone), time_profile(heating_values, zone)


async def async_demand_profiles(hass, now, zone, household, heat_pump):
    end = now.replace(minute=now.minute // 15 * 15, second=0, microsecond=0)
    return await get_instance(hass).async_add_executor_job(
        _profiles_from_history, hass, end, zone, household, heat_pump,
    )
