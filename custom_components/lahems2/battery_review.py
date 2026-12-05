"""Freeze quarter-hour forecasts and compare them with Recorder on demand."""

from collections import defaultdict
from datetime import timedelta
from statistics import median

from .energy import QUARTER, timestamp
from .model import numeric_value

RETENTION = timedelta(days=7)
RECORDER_SETTLE = timedelta(minutes=2)
MIN_LEARNING_SAMPLES = 8


def state_of_charge(value):
    """Return a usable battery percentage."""
    number = numeric_value(value)
    return number if number is not None and 0 <= number <= 100 else None


def source_key(row):
    """Separate history from a different sensor, power sign or capacity."""
    return row["soc"], row["power"], row["sign"], row["capacity"]


def freeze_prediction(plan, batteries, now, predictions):
    """Freeze the first valid Trading forecast for the next full quarter."""
    if plan.get("status") != "Available" or not plan.get("intervals"):
        return False
    slot = plan["intervals"][0]
    start, end = timestamp(slot["start"]), timestamp(slot["end"])
    if not start or not end or not now < start <= now + QUARTER or end - start != QUARTER:
        return False
    if slot["end"] in predictions:
        return False
    initial = plan.get("battery_start_soc_percent", ())
    if not len(initial) == len(batteries) == len(slot["battery_end_soc_percent"]) == len(slot["battery_power_w"]):
        return False
    rows = []
    for index, battery in enumerate(batteries):
        before = state_of_charge(initial[index])
        after = state_of_charge(slot["battery_end_soc_percent"][index])
        power = numeric_value(slot["battery_power_w"][index])
        if all((battery["soc"], battery["power"], battery["capacity"])) and None not in (before, after, power):
            rows.append({**battery, "before": before, "after": after, "target_w": power})
    if not rows:
        return False
    predictions[slot["end"]] = {"start": slot["start"], "frozen_at": now.isoformat(), "batteries": rows}
    return True


def compare_predictions(predictions, states, soc_series, power_series, now, batteries):
    """Calculate errors and a bounded correction from comparable quarters."""
    series = {}
    samples = defaultdict(list)
    for end_string, quarter in sorted(predictions.items()):
        end, start = timestamp(end_string), timestamp(quarter["start"])
        if not now - RETENTION <= end <= now - RECORDER_SETTLE:
            continue
        for row in quarter["batteries"]:
            key = source_key(row)
            if key not in series:
                series[key] = (soc_series(states.get(row["soc"], ())), power_series(states.get(row["power"], ())))
            soc, power = series[key]
            actual = soc.at(end)
            if actual is None:
                continue
            start_soc = soc.at(start)
            average = power.average(start, end)
            target = row["target_w"]
            measured = average * row["sign"] if average is not None else None
            expected_change = row["after"] - row["before"]
            followed = (
                start_soc is not None and measured is not None
                and measured * target > 0 and abs(measured - target) <= max(80, abs(target) * 0.15)
                and abs(expected_change) >= 1
            )
            samples[key].append({
                "end": end_string, "frozen_at": quarter["frozen_at"],
                "forecast_soc": row["after"], "actual_soc": actual,
                "error_pp": round(actual - row["after"], 3),
                "direction": "charge" if target > 0 else "discharge",
                "comparable": followed,
                "residual": actual - start_soc - expected_change if followed else None,
            })
    result = []
    for battery in batteries:
        rows = samples[source_key(battery)]
        learned = {}
        for direction in ("charge", "discharge"):
            residuals = [row["residual"] for row in rows if row["direction"] == direction and row["comparable"]]
            correction = max(-2, min(2, median(residuals))) if len(residuals) >= MIN_LEARNING_SAMPLES else None
            learned[direction] = {"samples": len(residuals), "correction_pp": round(correction, 3) if correction is not None else None}
        result.append({
            "soc_entity_id": battery["soc"],
            "samples": len(rows),
            "mae_pp": round(sum(abs(row["error_pp"]) for row in rows) / len(rows), 2) if rows else None,
            "learning": learned,
            "recent": [{key: value for key, value in row.items() if key != "residual"} for row in reversed(rows[-4:])],
        })
    return result
