"""Evaluate shared battery setpoints in Shadow Mode."""

from datetime import timedelta

from .const import FRESHNESS_DEFAULTS, PHASE_LABELS, PHASE_LIMITS, PHASE_METER_MAX_AGE, ROLES
from .energy import QUARTER, timestamp
from .model import numeric_value
from .shadow_plan import phase_power


def _fresh(reported, now, limit):
    stamp = timestamp(reported)
    return stamp is not None and timedelta(0) <= now - stamp < limit


def preview_dispatch(snapshot, plan, settings, now):
    """Check battery and EV assumptions against live power before previewing setpoints."""
    energy, roles = snapshot["energy"], snapshot["roles"]
    batteries = energy["batteries"]
    if not batteries:
        return {"trading": {"status": "Hold", "reason": "Configure a home battery first."},
                "zero_grid": {"status": "Hold", "reason": "Configure a home battery first."}}
    limits = tuple(numeric_value(settings.get(key)) for key in ("import_limit_w", "export_limit_w", *PHASE_LIMITS))
    if None in limits:
        reason = "Configure total and per-phase import and export limits."
    else:
        reason = _live_block(energy, roles, batteries, settings, now)

    return {
        strategy: ({"status": "Hold", "reason": reason} if reason
                   else _scenario_preview(scenario, energy, roles, batteries, settings, limits, now))
        for strategy, scenario in (("trading", plan), ("zero_grid", plan.get("alternatives", {}).get("zero_grid", {})))
    }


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
            if battery[field] is None or not _fresh(reading.get("last_reported"), now, timedelta(minutes=2)):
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
