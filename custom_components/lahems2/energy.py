"""Normalize measurements and externally owned schedules for Shadow Mode."""

from collections.abc import Mapping
from datetime import UTC, datetime, timedelta
from math import sqrt

from .const import BATTERIES, PHASE_LABELS, PHASE_METER_ROLES, ROLES, SETTINGS
from .model import numeric_value

QUARTER = timedelta(minutes=15)


def quarter_start_at_or_after(now):
    start = now.replace(minute=now.minute // 15 * 15, second=0, microsecond=0)
    return start + QUARTER if start < now else start


def timestamp(value: object) -> datetime | None:
    """Accept absolute ISO timestamps only."""
    if isinstance(value, str):
        try:
            parsed = datetime.fromisoformat(value)
            if parsed.utcoffset() is not None:
                return parsed.astimezone(UTC)
        except (ValueError, OverflowError):
            pass
    return None


def watts(value: object, unit: str | None) -> float | None:
    factor = {"W": 1, "kW": 1000}.get(unit)
    number = numeric_value(value)
    return numeric_value(number * factor) if factor is not None and number is not None else None


def phase_measurements(readings: dict, positive_export: bool) -> dict:
    """Normalize user-selected phase meters. Keep incomplete or stale measurements empty."""
    def source(phase, kind):
        return readings.get(PHASE_METER_ROLES[f"phase_{phase}_{kind}"].label) or {}

    def power(row):
        return watts(row["reading"], row["unit"]) if row.get("usable") else None

    measurements = {}
    for phase in PHASE_LABELS:
        current, net, imported, exported = (source(phase, kind) for kind in ("current", "power", "import", "export"))
        if not any(row.get("entity_id") for row in (current, net, imported, exported)):
            continue
        amps = None
        if current.get("usable"):
            factor = {"A": 1, "mA": 0.001}.get(current["unit"])
            value = numeric_value(current["reading"])
            if factor is not None and value is not None:
                amps = abs(value * factor)
        net_w = power(net)
        if net_w is not None and positive_export:
            net_w = -net_w
        if not net.get("entity_id"):
            left, right = power(imported), power(exported)
            if left is not None and right is not None and min(left, right) >= 0:
                net_w = left - right
        measurements[phase] = {"current_a": amps, "net_power_w": net_w}
    return measurements


def phase_diagnostics(readings: dict, measurements: dict, now: datetime) -> dict:
    """Explain missing phase measurements using the selected meter's bindings."""
    diagnostics = {}
    for phase in PHASE_LABELS:
        sources = {
            kind: readings.get(PHASE_METER_ROLES[f"phase_{phase}_{kind}"].label) or {}
            for kind in ("current", "power", "import", "export")
        }
        values = measurements.get(phase, {})
        problems = {}
        if values.get("net_power_w") is None:
            if sources["power"].get("entity_id"):
                problems["power"] = sources["power"]
            elif any(sources[kind].get("entity_id") for kind in ("import", "export")):
                problems.update((kind, sources[kind]) for kind in ("import", "export")
                                if not sources[kind].get("usable"))
            else:
                problems["power"] = {}
        if values.get("current_a") is None and sources["current"].get("entity_id"):
            problems["current"] = sources["current"]
        details = []
        for kind, row in problems.items():
            reported = timestamp(row.get("last_reported"))
            age = int((now - reported).total_seconds()) if reported is not None and reported <= now else None
            details.append({
                "kind": kind, "entity_id": row.get("entity_id"),
                "status": row.get("status", "Unavailable") if row.get("entity_id") else "Not configured",
                "last_reported": row.get("last_reported"), "age_seconds": age,
            })
        if details:
            diagnostics[phase] = details
    return diagnostics


def quarter_hours(rows: object, now: datetime, sign: int) -> tuple[str, list[dict]]:
    """Average external power over fully covered upcoming UTC quarters."""
    if not isinstance(rows, (list, tuple)) or not rows:
        return "No timestamped schedule", []
    intervals = []
    for row in rows:
        if not isinstance(row, Mapping):
            return "Invalid schedule", []
        start = timestamp(row.get("start"))
        end = timestamp(row.get("end"))
        power = numeric_value(row.get("power_w"))
        if start is None or end is None or end <= start or power is None:
            return "Invalid schedule", []
        intervals.append((start, end, power * sign))
    intervals.sort()
    if any(left[1] > right[0] for left, right in zip(intervals, intervals[1:])):
        return "Overlapping schedule intervals", []
    if intervals[-1][1] <= now:
        return "Expired", []

    start = now.replace(minute=now.minute // 15 * 15, second=0, microsecond=0)
    result = []
    index = 0
    for _ in range(192):
        end = start + QUARTER
        while index < len(intervals) and intervals[index][1] <= start:
            index += 1
        covered = weighted = 0.0
        cursor = index
        while cursor < len(intervals):
            left, right, power = intervals[cursor]
            cursor += 1
            if left >= end:
                break
            seconds = (min(end, right) - max(start, left)).total_seconds()
            covered += seconds
            weighted += power * (seconds / 900)
        if covered == 900 and numeric_value(weighted) is not None:
            result.append({"start": start.isoformat(), "end": end.isoformat(), "power_w": round(weighted, 3)})
        start = end
    return ("Available" if result else "No fully covered quarters"), result


def battery_schedule(attributes: Mapping, battery: dict, now: datetime, percent, efficiency) -> dict:
    """Read an external schedule and project SoC over contiguous covered time."""
    rows = attributes.get("intervals")
    if rows is None and "dynamic_schedule" in attributes:
        schedule = attributes["dynamic_schedule"]
        minutes = battery.get("schedule_minutes")
        if minutes not in {"15", "60"}:
            return {"status": "Choose the controller's 15- or 60-minute interval length", "intervals": []}
        if not isinstance(schedule, Mapping):
            return {"status": "Invalid dynamic schedule", "intervals": []}
        rows = []
        for key, value in schedule.items():
            start = timestamp(key.isoformat() if isinstance(key, datetime) else key)
            power = watts(value, attributes.get("unit_of_measurement", "W"))
            if start is None or power is None:
                return {"status": "Invalid dynamic schedule", "intervals": []}
            rows.append({"start": start.isoformat(), "end": (start + timedelta(minutes=int(minutes))).isoformat(),
                         "power_w": power})
    sign = -1 if battery.get("schedule_sign") == "positive_discharge" else 1
    status, intervals = quarter_hours(rows, now, sign)

    capacity = numeric_value(battery.get("capacity"))
    efficiency = numeric_value(efficiency)
    if percent is not None and capacity and capacity > 0 and efficiency and 0 < efficiency <= 100:
        factor = sqrt(efficiency / 100)
        covered_until = now
        energy = percent * capacity / 100
        for row in intervals:
            start = timestamp(row["start"])
            end = timestamp(row["end"])
            if start > covered_until:
                break
            start = max(start, now)
            power = row["power_w"]
            change = power * (end - start).total_seconds() / 3_600_000
            row["start_soc_percent"] = round(energy * 100 / capacity, 3)
            energy = min(capacity, max(0, energy + change * (factor if change >= 0 else 1 / factor)))
            row["end_soc_percent"] = round(energy * 100 / capacity, 3)
            covered_until = end
    return {"status": status, "intervals": intervals}


def energy_snapshot(readings: dict, profile: dict, schedule_rows: object, now: datetime, meter=None) -> dict:
    """Report measured flows and constraints without dispatching any asset."""
    settings = profile.get(SETTINGS, {})

    def role(key):
        return readings[ROLES[key].label]

    def measured(reading, sign=1):
        power = watts(reading["reading"], reading["unit"]) if reading["usable"] else None
        return power * sign if power is not None else None

    def percent(reading):
        value = numeric_value(reading["reading"]) if reading["usable"] and reading["unit"] == "%" else None
        return value if value is not None and 0 <= value <= 100 else None

    ev_sign = -1 if settings.get("ev_positive_discharge") else 1
    grid = (meter["grid_w"] if meter is not None
            else measured(role("grid_meter"), -1 if settings.get("grid_positive_export") else 1))
    ev = measured(role("ev_power"), ev_sign)
    pv = [
        measured(reading) for label, reading in readings.items()
        if label.startswith(ROLES["pv_power"].label + " ")
    ]
    batteries = []
    for index, battery in enumerate(profile.get(BATTERIES, []), 1):
        prefix = f"Battery {index} · "
        power_reading = readings[prefix + "Measured power"]
        soc_reading = readings[prefix + "State of charge"]
        batteries.append({
            "power_w": measured(power_reading, -1 if battery.get("power_sign") == "positive_discharge" else 1),
            "soc_percent": percent(soc_reading),
            "power_entity_id": power_reading.get("entity_id"),
            "soc_entity_id": soc_reading.get("entity_id"),
            "capacity_kwh": battery.get("capacity"),
            "reserve_percent": battery.get("reserve"),
            "charge_limit_w": battery.get("charge_limit"),
            "discharge_limit_w": battery.get("discharge_limit"),
            "controller": battery.get("controller"),
            "phase": battery.get("phase"),
        })

    components = pv + [battery["power_w"] for battery in batteries]
    if role("ev_power")["entity_id"]:
        components.append(ev)
    residual = None
    if grid is not None and all(value is not None for value in components) and all(value >= 0 for value in pv):
        residual = numeric_value(grid + sum(pv) - sum(battery["power_w"] for battery in batteries) - (ev or 0))

    schedule = role("ev_schedule")
    schedule_status, intervals = (
        quarter_hours(schedule_rows, now, ev_sign) if schedule["usable"] else (schedule["status"], [])
    )
    connection = role("ev_connected")
    departure = role("ev_departure")
    deadline = timestamp(departure["reading"]) if departure["usable"] else None
    if connection["usable"] and connection["reading"] == "off":
        schedule_status, intervals = "EV disconnected", []
    phases = (meter["phase_measurements"] if meter is not None
              else phase_measurements(readings, settings.get("phase_power_positive_export", False)))
    return {
        "grid_w": grid,
        "pv_w": numeric_value(sum(pv)) if pv and all(value is not None and value >= 0 for value in pv) else None,
        "ev_w": ev,
        "batteries": batteries,
        "phase_measurements": phases,
        "phase_diagnostics": (meter["phase_diagnostics"] if meter is not None
                              else phase_diagnostics(readings, phases, now)),
        **({"grid_meter_status": meter["grid_meter_status"]} if meter is not None else {}),
        "unallocated_load_w": residual,
        "import_limit_w": settings.get("import_limit_w"),
        "export_limit_w": settings.get("export_limit_w"),
        "ev_connected": {"on": True, "off": False}.get(connection["reading"]) if connection["usable"] else None,
        "ev_soc_percent": percent(role("ev_soc")),
        "ev_departure": deadline.isoformat() if deadline and deadline > now else None,
        "ev_required_soc_percent": settings.get("ev_required_soc_percent"),
        "ev_schedule_status": schedule_status,
        "external_ev_schedule": intervals,
    }
