"""Evaluate shared battery setpoints in Shadow Mode."""

from datetime import timedelta
from math import floor, sqrt

from .const import BATTERY_READING_MAX_AGE, FRESHNESS_DEFAULTS, PHASE_LABELS, PHASE_LIMITS, PHASE_METER_MAX_AGE, ROLES
from .energy import QUARTER, timestamp
from .model import numeric_value
from .shadow_plan import phase_power

FLEET_MODES = {
    "trading": "Maximise profit", "zero_grid": "NoM", "pause": "Pause",
    "max_buy": "Max charge", "max_sell": "Max discharge",
}
GRID_LIMITS = ("import_limit_w", "export_limit_w", *PHASE_LIMITS)


def _fresh(reported, now, limit):
    stamp = timestamp(reported)
    return stamp is not None and timedelta(0) <= now - stamp < limit


def preview_dispatch(snapshot, plan, settings, now):
    """Check battery and EV assumptions against live power before previewing setpoints."""
    energy, roles = snapshot["energy"], snapshot["roles"]
    batteries = energy["batteries"]
    if not batteries:
        return {mode: _hold("Configure a home battery first.") for mode in FLEET_MODES}
    limits = tuple(numeric_value(settings.get(key)) for key in GRID_LIMITS)
    if None in limits:
        reason = "Configure total and per-phase import and export limits."
    else:
        reason = _live_block(energy, roles, batteries, settings, now)

    if reason:
        return {mode: _hold(reason) for mode in FLEET_MODES}
    previews = {
        strategy: _scenario_preview(scenario, energy, roles, batteries, settings, limits, now)
        for strategy, scenario in (("trading", plan), ("zero_grid", plan.get("alternatives", {}).get("zero_grid", {})))
    }
    for mode in ("pause", "max_buy", "max_sell"):
        previews[mode] = _manual_preview(mode, energy, roles, batteries, settings, limits, now)
    return previews


def _hold(reason):
    return {"status": "Hold", "reason": reason}


def _manual_preview(mode, energy, roles, batteries, settings, limits, now):
    start = now.replace(minute=now.minute // 15 * 15, second=0, microsecond=0) + QUARTER
    expected_ev = next((row["power_w"] for row in energy["external_ev_schedule"]
                        if timestamp(row["start"]) == start), 0)
    if energy["ev_connected"] is False:
        expected_ev = 0
    levels = [battery["soc_percent"] for battery in batteries]
    slot = {"start": start.isoformat(), "end": (start + QUARTER).isoformat(), "ev_power_w": expected_ev}
    scenario = {"status": "Available", "intervals": [slot], "battery_start_soc_percent": levels}
    rte = numeric_value(settings.get("planning_efficiency_percent", 90))
    if not rte or not 0 < rte <= 100:
        return _hold("Configure a valid battery efficiency.")
    efficiency = sqrt(rte / 100)

    def at_scale(scale):
        rounding_sign = -1 if mode == "max_sell" else 1
        powers = [rounding_sign * floor(cap * scale) for cap in caps]
        slot["battery_power_w"] = powers
        slot["battery_end_soc_percent"] = [
            level + (power * (efficiency if power >= 0 else 1 / efficiency) / 40 / capacity if power else 0)
            for level, power, capacity in zip(levels, powers, capacities, strict=True)
        ]
        preview = _scenario_preview(scenario, energy, roles, batteries, settings, limits, now)
        if preview["status"] == "Preview ready" and transition_exceeds_limits(energy, powers, expected_ev, settings, limits):
            return _hold("A partial transition would exceed a grid limit.")
        return preview

    capacities = [numeric_value(battery.get("capacity_kwh")) for battery in batteries]
    caps = [0] * len(batteries)
    paused = at_scale(0)
    if mode == "pause" or paused["status"] != "Preview ready":
        return paused
    for index, (battery, capacity, level) in enumerate(zip(batteries, capacities, levels, strict=True)):
        limit_key = "charge_limit_w" if mode == "max_buy" else "discharge_limit_w"
        limit = numeric_value(battery.get(limit_key))
        if capacity is None or capacity <= 0 or limit is None or limit < 0:
            return _hold(f'{battery["name"]}: configure usable capacity and power limits.')
        energy_room = (100 - level) / efficiency if mode == "max_buy" else (level - battery["reserve_percent"]) * efficiency
        caps[index] = min(limit, max(0, energy_room * capacity * 40))
    maximum = at_scale(1)
    if maximum["status"] == "Preview ready":
        return maximum if any(row["target_w"] for row in maximum["batteries"]) else _hold(
            "No battery has headroom in this direction."
        )
    if "EV is exporting" in maximum["reason"]:
        return maximum
    # All targets move in the same direction from the verified zero-power point.
    low, high, best = 0.0, 1.0, paused
    for _ in range(14):
        scale = (high + low) / 2
        candidate = at_scale(scale)
        if candidate["status"] == "Preview ready":
            low, best = scale, candidate
        else:
            high = scale
    if not any(row["target_w"] for row in best["batteries"]):
        return _hold("No battery has headroom in this direction.")
    best["reason"] = "Scaled together to fit battery and grid limits."
    return best


def transition_exceeds_limits(energy, targets, expected_ev, settings, limits):
    """Bound intermediate states, including a partial application or a return to zero."""
    low = [energy["phase_measurements"][phase]["net_power_w"] for phase in PHASE_LABELS]
    high = low.copy()
    total_low = total_high = energy["grid_w"]
    changes = [
        (battery["phase"], (0, target - battery["power_w"], -battery["power_w"]))
        for target, battery in zip(targets, energy["batteries"], strict=True)
    ]
    ev_delta = expected_ev - (energy["ev_w"] or 0) if energy["ev_connected"] is not False else 0
    changes.append((settings.get("ev_phase"), (0, ev_delta)))
    for phase, values in changes:
        smallest, largest = min(values), max(values)
        total_low += smallest
        total_high += largest
        low = [current + delta for current, delta in zip(low, phase_power(smallest, phase), strict=True)]
        high = [current + delta for current, delta in zip(high, phase_power(largest, phase), strict=True)]
    imported, exported, phase_import, phase_export = limits
    return (
        max(high) > phase_import or min(low) < -phase_export
        or max(total_high, sum(max(0, watts) for watts in high)) > imported
        or max(-total_low, sum(max(0, -watts) for watts in low)) > exported
    )


def _live_block(energy, roles, batteries, settings, now):
    age = settings.get(PHASE_METER_MAX_AGE, FRESHNESS_DEFAULTS[PHASE_METER_MAX_AGE])
    max_age = timedelta(minutes=age)
    meter = energy.get("grid_meter_status")
    if meter and meter["quality"] != "complete":
        return "The selected grid meter has incomplete live data."
    stamp = (meter or roles[ROLES["grid_meter"].label]).get("last_reported")
    if energy["grid_w"] is None or not _fresh(stamp, now, max_age):
        return "No fresh total grid power measurement."
    if any(energy["phase_measurements"].get(phase, {}).get("net_power_w") is None for phase in PHASE_LABELS):
        return "Fresh signed net power is needed on all three phases."
    for index, battery in enumerate(batteries, 1):
        if battery["phase"] not in {*PHASE_LABELS, "balanced"}:
            return f'{battery["name"]}: confirm the wired phase or balanced three-phase connection.'
        for field, role in (("power_w", "Measured power"), ("soc_percent", "State of charge")):
            reading = roles[f"Battery {index} · {role}"]
            if battery[field] is None or not _fresh(reading.get("last_reported"), now, BATTERY_READING_MAX_AGE):
                return f'{battery["name"]}: no fresh {role.lower()} measurement.'
        reserve = numeric_value(battery["reserve_percent"])
        if reserve is None or battery["soc_percent"] < reserve:
            return f'{battery["name"]}: battery reserve is not available.'
    return None


def _scenario_preview(scenario, energy, roles, batteries, settings, limits, now):
    hold = {"status": "Hold"}
    if scenario.get("status") != "Available" or not scenario.get("intervals"):
        return {**hold, "reason": scenario.get("reason") or "Waiting for a feasible battery plan."}
    slot = scenario["intervals"][0]
    start, end = timestamp(slot["start"]), timestamp(slot["end"])
    if not start or not end or not now < start <= now + QUARTER or end - start != QUARTER:
        return {**hold, "reason": "Waiting for a plan for the next full quarter."}
    targets = slot["battery_power_w"]
    starts = scenario["battery_start_soc_percent"]
    ends = slot["battery_end_soc_percent"]
    if not len(targets) == len(starts) == len(ends) == len(batteries):
        return {**hold, "reason": "The plan does not match the configured batteries."}
    for battery, before, after in zip(batteries, starts, ends, strict=True):
        projected = battery["soc_percent"] + after - before
        if projected < float(battery["reserve_percent"]) - 0.001 or projected > 100.001:
            return {**hold, "reason": f'{battery["name"]}: the plan no longer fits the measured charge level.'}

    ev = roles[ROLES["ev_power"].label]
    ev_delta = 0
    if slot["ev_power_w"] and (not ev["entity_id"] or energy["ev_connected"] is False):
        return {**hold, "reason": "The planned EV power does not match the current EV connection."}
    if ev["entity_id"] and energy["ev_connected"] is not False:
        measured = energy["ev_w"]
        accepted = next((row for row in energy["external_ev_schedule"]
                         if timestamp(row["start"]) == start), None)
        if measured is None or not _fresh(ev.get("last_reported"), now, timedelta(minutes=2)):
            return {**hold, "reason": "The EV charger power measurement is missing or stale."}
        if (
            not accepted or accepted["power_w"] != slot["ev_power_w"]
            or not _fresh(roles[ROLES["ev_schedule"].label].get("last_reported"), now, timedelta(hours=24))
        ):
            return {**hold, "reason": "The next quarter is not confirmed by the accepted EV schedule."}
        if min(measured, slot["ev_power_w"]) < 0 and any(power > 0 for power in targets):
            return {**hold, "reason": "A battery would charge while the EV is exporting."}
        ev_delta = slot["ev_power_w"] - measured
        if ev_delta and settings.get("ev_phase") not in {*PHASE_LABELS, "balanced"}:
            return {**hold, "reason": "Confirm the EV charger phase to account for its upcoming power change."}

    # Start with live P1 load and simulate replacing current battery and EV power with the next plan.
    phase_net = [energy["phase_measurements"][phase]["net_power_w"] for phase in PHASE_LABELS]
    deltas = [phase_power(target - battery["power_w"], battery["phase"])
              for target, battery in zip(targets, batteries, strict=True)]
    deltas.append(phase_power(ev_delta, settings.get("ev_phase")))
    predicted = [sum(column) for column in zip(phase_net, *deltas, strict=True)]
    estimated_total = energy["grid_w"] + sum(map(sum, deltas))
    total_import, total_export, phase_import, phase_export = limits
    exceeds = (
        any(power > phase_import or power < -phase_export for power in predicted)
        or max(estimated_total, sum(max(0, power) for power in predicted)) > total_import
        or max(-estimated_total, sum(max(0, -power) for power in predicted)) > total_export
    )
    return {
        "status": "Hold" if exceeds else "Preview ready",
        "reason": "The plan would exceed a grid limit at current load." if exceeds else "Checked against live grid power.",
        "start": slot["start"], "end": slot["end"],
        "phase_w": dict(zip(PHASE_LABELS, predicted, strict=True)),
        "grid_w": estimated_total,
        "ev_w": slot["ev_power_w"],
        "batteries": [{"name": battery["name"], "measured_w": battery["power_w"], "target_w": target}
                      for target, battery in zip(targets, batteries, strict=True)],
    }
