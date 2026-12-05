"""Compare stationary battery schedules against an idle-battery baseline."""

from bisect import bisect_left, bisect_right
from collections.abc import Mapping
from dataclasses import dataclass, replace
from datetime import datetime
from math import sqrt

from .energy import QUARTER, timestamp
from .model import numeric_value

_W_PER_QUARTER_KWH = 4000
_EPSILON = 1e-6


def forecast(rows, field, *, nonnegative=False):
    """Decode explicit timestamped quarters. Leave gaps and duplicate quarters unknown."""
    values = {}
    if not isinstance(rows, (list, tuple)):
        return values
    for row in rows:
        if not isinstance(row, Mapping):
            continue
        start, end = timestamp(row.get("start")), timestamp(row.get("end"))
        if not start or end != start + QUARTER or start.minute % 15 or start.second or start.microsecond:
            continue
        value = numeric_value(row.get(field))
        values[start] = value if start not in values and value is not None and (not nonnegative or value >= 0) else None
    return values


@dataclass(frozen=True)
class QuarterInput:
    start: datetime
    demand_w: float
    pv_w: float
    ev_w: float
    import_price: float
    export_price: float
    heat_pump_w: float | None = None
    phase_grid_w: tuple[float, float, float] | None = None
    phase_distribution_unknown: bool = False

    @property
    def grid_w(self):
        return self.demand_w - self.pv_w + self.ev_w


@dataclass(frozen=True)
class Battery:
    capacity_kwh: float
    start_kwh: float
    reserve_kwh: float
    charge_limit_w: float
    discharge_limit_w: float
    phase: str | None = None

    @classmethod
    def from_readings(cls, values):
        capacity, soc, reserve, charge, discharge = (
            numeric_value(values.get(key)) for key in (
                "capacity_kwh", "soc_percent", "reserve_percent", "charge_limit_w", "discharge_limit_w",
            )
        )
        if None in (capacity, soc, reserve, charge, discharge):
            return None
        if capacity <= 0 or not 0 <= reserve <= soc <= 100 or min(charge, discharge) < 0:
            return None
        return cls(capacity, capacity * soc / 100, capacity * reserve / 100, charge, discharge, values.get("phase"))


def phase_power(total: float, phase: str) -> tuple[float, float, float]:
    """Allocate grid-side power to the wired phase or a confirmed balanced inverter."""
    if phase == "balanced":
        return (total / 3,) * 3
    return tuple(total if label == phase else 0.0 for label in ("l1", "l2", "l3"))


def _cost(net, slot):
    return (max(0, net) * slot.import_price - max(0, -net) * slot.export_price) / _W_PER_QUARTER_KWH


def _limit_excess(net, import_limit, export_limit):
    return max(0, net - import_limit) + max(0, -net - export_limit)


def _phase_bounds(slot, phases):
    base = slot.phase_grid_w
    if slot.phase_distribution_unknown:
        # Without a distribution forecast, any one phase may carry the entire
        # non-storage load or solar generation for this quarter.
        return _add_phases(base, phases), -slot.pv_w, slot.demand_w
    # Assign discrepancies and heat shifts to any phase, conservatively.
    residual = slot.grid_w - sum(base)
    return _add_phases(base, phases), min(0, residual), max(0, residual)


def _grid_excess(slot, planned, phases, import_limit, export_limit, phase_limits):
    if phase_limits is None:
        return _limit_excess(slot.grid_w + planned, import_limit, export_limit)

    phase_import, phase_export = phase_limits
    loads, low, high = _phase_bounds(slot, phases)
    by_phase = sum(
        max(0, net + high - phase_import) + max(0, -net - low - phase_export)
        for net in loads
    )
    imported = sum(max(0, net) for net in loads) + high
    exported = sum(max(0, -net) for net in loads) - low
    return by_phase + max(0, imported - import_limit) + max(0, exported - export_limit)


def _add_phases(first, second):
    return tuple(left + right for left, right in zip(first, second, strict=True))


def _battery_plan(battery, slots, committed, phases, efficiency, import_limit, export_limit, objective, phase_limits):
    """Find the least-cost path through discrete energy levels for one battery."""
    step = (battery.capacity_kwh - battery.reserve_kwh) / 24
    levels = sorted({
        battery.start_kwh, battery.capacity_kwh,
        *(battery.reserve_kwh + index * step for index in range(24)),
    })
    initial = levels.index(battery.start_kwh)
    # Precompute allowed battery transitions. Limits are AC power limits.
    transitions = []
    charge_kwh = battery.charge_limit_w * efficiency / _W_PER_QUARTER_KWH
    discharge_kwh = battery.discharge_limit_w / efficiency / _W_PER_QUARTER_KWH
    for current in levels:
        low = bisect_left(levels, current - discharge_kwh - _EPSILON)
        high = bisect_right(levels, current + charge_kwh + _EPSILON)
        destinations = []
        for index in range(low, high):
            delta = levels[index] - current
            power = delta * _W_PER_QUARTER_KWH * (1 / efficiency if delta > 0 else efficiency)
            destinations.append((index, power))
        transitions.append(destinations)

    scores = {initial: (0.0, 0.0, 0.0, 0.0)}
    history = []
    for slot, other, other_phases in zip(slots, committed, phases, strict=True):
        next_scores = {}
        back = {}
        ev_safe_charge = max(0, slot.pv_w - slot.demand_w) - max(0, other)
        for origin, (excess, exchange, cost, throughput) in scores.items():
            for destination, power in transitions[origin]:
                if power * other < -_EPSILON:
                    continue  # Never transfer between stationary batteries.
                if slot.ev_w < 0 and power > max(0, ev_safe_charge) + _EPSILON:
                    continue  # Only independently available PV surplus can charge a battery.
                grid = slot.grid_w + other + power
                phase_load = (
                    _add_phases(other_phases, phase_power(power, battery.phase))
                    if phase_limits is not None else ()
                )
                score = (
                    excess + _grid_excess(slot, other + power, phase_load, import_limit, export_limit, phase_limits),
                    exchange + (abs(grid) if objective == "zero_grid" else 0),
                    cost + _cost(grid, slot),
                    throughput + abs(power),
                )
                if destination not in next_scores or score < next_scores[destination]:
                    next_scores[destination] = score
                    back[destination] = origin, power
        history.append(back)
        scores = next_scores

    # End where the baseline ends so energy drawn from the initial SoC is not counted as savings.
    target = initial
    path = []
    for back in reversed(history):
        previous, power = back[target]
        path.append((power, levels[target] / battery.capacity_kwh * 100))
        target = previous
    return list(reversed(path))


def _dispatch(slots, batteries, efficiency, import_limit, export_limit, objective, phase_limits):
    committed = [0.0] * len(slots)
    phases = [(0.0, 0.0, 0.0)] * len(slots)
    paths = []
    for battery in batteries:
        path = _battery_plan(battery, slots, committed, phases, efficiency, import_limit, export_limit, objective, phase_limits)
        paths.append(path)
        committed = [other + point[0] for other, point in zip(committed, path, strict=True)]
        if phase_limits is not None:
            phases = [_add_phases(other, phase_power(point[0], battery.phase))
                      for other, point in zip(phases, path, strict=True)]
    grid = [slot.grid_w + power for slot, power in zip(slots, committed, strict=True)]
    return paths, grid, phases


def _fuel_choices(slots, grid, pellet):
    """Use limited fuel first where local heat has the highest estimated value."""
    opportunities = []
    for index, (slot, net) in enumerate(zip(slots, grid, strict=True)):
        if not slot.heat_pump_w:
            continue
        displaced = min(slot.heat_pump_w, pellet.max_output_kw * 1000 / pellet.heat_pump_cop)
        kg = displaced * pellet.heat_pump_cop / (_W_PER_QUARTER_KWH * pellet.useful_heat_kwh_per_kg)
        savings = _cost(net, slot) - _cost(net - displaced, slot) - kg * pellet.price_per_kg
        if savings > _EPSILON:
            opportunities.append((savings / kg, index, displaced, kg))

    choices = {}
    remaining = pellet.stock_kg
    for _, index, watts, kg in sorted(opportunities, key=lambda row: (-row[0], row[1])):
        if kg <= remaining:
            choices[index] = watts, kg
            remaining -= kg
    return choices


def _shift_heat(slots, reference_grid, thermal, baseline_temperatures):
    """Move forecast heating to earlier quarters where it costs less within comfort bounds."""
    power = [slot.heat_pump_w for slot in slots]
    baseline = power.copy()
    shifted = [0.0] * len(slots)
    # Consume each quarter's original load at most once. Search up to two hours ahead.
    for donor in sorted(range(len(slots)), key=lambda index: (-slots[index].import_price, index)):
        remaining = min(power[donor], baseline[donor])
        best = None
        for receiver in range(max(0, donor - 8), donor):
            maximum = min(remaining, thermal.model.max_power_w - power[receiver])
            if maximum <= _EPSILON:
                continue
            buy = reference_grid[receiver] + shifted[receiver]
            sell = reference_grid[donor] + shifted[donor]
            for fraction in (1, 0.5, 0.25):
                amount = maximum * fraction
                savings = (
                    _cost(buy, slots[receiver]) + _cost(sell, slots[donor])
                    - _cost(buy + amount, slots[receiver]) - _cost(sell - amount, slots[donor])
                )
                if savings <= (best[0] if best else _EPSILON):
                    continue
                candidate = power.copy()
                candidate[donor] -= amount
                candidate[receiver] += amount
                temperatures = thermal.temperatures(candidate)
                if (
                    all(thermal.within_comfort(temp) for temp in temperatures)
                    and temperatures[-1] >= baseline_temperatures[-1] - 0.1
                ):
                    best = savings, receiver, amount
        if best:
            _, receiver, amount = best
            power[donor] -= amount
            power[receiver] += amount
            shifted[donor] -= amount
            shifted[receiver] += amount
    return power if power != baseline else None


def compare(
    slots, batteries, currency, round_trip_efficiency=0.9, import_limit=None, export_limit=None,
    pellet=None, thermal=None, heat_costs=None, phase_limits=None, *, objective="trading",
):
    """Compare dispatch, optional pellet heat, and a comfort-constrained heat-pump alternative."""
    import_limit = float("inf") if import_limit is None else import_limit
    export_limit = float("inf") if export_limit is None else export_limit
    efficiency = sqrt(round_trip_efficiency)
    planned_slots = slots
    if objective == "baseline":
        grid = [slot.grid_w for slot in slots]
        paths = [[(0, battery.start_kwh / battery.capacity_kwh * 100)] * len(slots) for battery in batteries]
        phases = [(0.0, 0.0, 0.0)] * len(slots)
    else:
        paths, grid, phases = _dispatch(slots, batteries, efficiency, import_limit, export_limit, objective, phase_limits)
    battery_only_grid = grid

    def feasible(candidate_slots, grid_power, phase_powers):
        return all(
            _grid_excess(slot, net - slot.grid_w, flow, import_limit, export_limit, phase_limits) <= _EPSILON
            for slot, net, flow in zip(candidate_slots, grid_power, phase_powers, strict=True)
        )

    def grid_cost(grid_power):
        return sum(_cost(net, slot) for net, slot in zip(grid_power, slots, strict=True))

    def score(grid_power, fuel_cost=0):
        exchange = sum(abs(net) for net in grid_power) if objective == "zero_grid" else 0
        return round(exchange, 6), round(grid_cost(grid_power) + fuel_cost, 6)

    fuel = {}
    if objective != "baseline" and pellet and (choices := _fuel_choices(slots, grid, pellet)):
        heated = [
            replace(slot, demand_w=slot.demand_w - choices[index][0]) if index in choices else slot
            for index, slot in enumerate(slots)
        ]
        combined_paths, combined_grid, combined_phases = _dispatch(
            heated, batteries, efficiency, import_limit, export_limit, objective, phase_limits
        )
        fuel_cost = sum(kg for _, kg in choices.values()) * pellet.price_per_kg
        if feasible(heated, combined_grid, combined_phases) and (
            not feasible(planned_slots, grid, phases) or score(combined_grid, fuel_cost) < score(grid)
        ):
            paths, grid, fuel = combined_paths, combined_grid, choices
            planned_slots, phases = heated, combined_phases

    heat_pump_power = [slot.heat_pump_w for slot in slots]
    baseline_temperatures, proposed_temperatures = [], []
    thermal_summary = None
    if thermal:
        count = len(thermal.outdoor_c)
        periods = slots[:count]
        baseline_temperatures = thermal.temperatures(heat_pump_power[:count])
        shifted = _shift_heat(periods, battery_only_grid, thermal, baseline_temperatures) if objective == "trading" else None
        accepted = False
        if shifted:
            rescheduled = [
                replace(slot, demand_w=slot.demand_w - slot.heat_pump_w + power, heat_pump_w=power)
                for slot, power in zip(periods, shifted, strict=True)
            ] + list(slots[count:])
            next_paths, next_grid, next_phases = _dispatch(
                rescheduled, batteries, efficiency, import_limit, export_limit, objective, phase_limits
            )
            fuel_cost = sum(kg for _, kg in fuel.values()) * pellet.price_per_kg if fuel else 0
            if feasible(rescheduled, next_grid, next_phases) and (
                not feasible(planned_slots, grid, phases) or grid_cost(next_grid) < grid_cost(grid) + fuel_cost - _EPSILON
            ):
                paths, grid, fuel = next_paths, next_grid, {}
                planned_slots, phases = rescheduled, next_phases
                heat_pump_power[:count] = shifted
                accepted = True
        if not any(index < count for index in fuel):
            proposed_temperatures = thermal.temperatures(heat_pump_power[:count])
        thermal_summary = {
            "status": "Heating shifted" if accepted else "Baseline heat-pump timing retained",
            "reason": (
                "The selected proposal uses pellet heat in the forecast window. Its indoor temperature is not modelled."
                if not proposed_temperatures else
                "An earlier heat-pump schedule reduces forecast grid cost within the configured comfort band."
                if accepted else
                "No earlier heat-pump schedule improved the complete comparison within the comfort and grid limits."
                if objective == "trading" else "Room forecast with the baseline heat-pump timing."
            ),
            "outdoor_source": thermal.outdoor_source,
            "comfort_min_c": round(thermal.lower_c, 2),
            "comfort_max_c": round(thermal.upper_c, 2),
            "validation_mae_c": round(thermal.model.validation_mae_c, 2),
            "sample_count": thermal.model.sample_count,
            "quarters": count,
        }

    remaining = pellet.stock_kg if pellet else None
    rows = []
    for index, (slot, proposed) in enumerate(zip(slots, grid, strict=True)):
        offset, kg = fuel.get(index, (0, 0))
        if remaining is not None:
            remaining = max(0, remaining - kg)
        phase_values = {}
        if phase_limits is not None:
            loads, low, high = _phase_bounds(planned_slots[index], phases[index])
            phase_values = {
                "phase_min_w": [round(load + low, 3) for load in loads],
                "phase_max_w": [round(load + high, 3) for load in loads],
                "total_import_upper_w": round(sum(max(0, load) for load in loads) + high, 3),
                "total_export_upper_w": round(sum(max(0, -load) for load in loads) - low, 3),
            }
        rows.append({
            "start": slot.start.isoformat(), "end": (slot.start + QUARTER).isoformat(),
            "ev_power_w": slot.ev_w, "baseline_grid_w": slot.grid_w, "proposed_grid_w": round(proposed, 3),
            "household_demand_w": round(slot.demand_w - (slot.heat_pump_w or 0) + (heat_pump_power[index] or 0) - offset, 3),
            "pv_power_w": slot.pv_w,
            "battery_power_w": [round(path[index][0], 3) for path in paths],
            "battery_end_soc_percent": [round(path[index][1], 3) for path in paths],
            "import_price": slot.import_price, "export_price": slot.export_price,
            "baseline_cost": _cost(slot.grid_w, slot), "proposed_cost": _cost(proposed, slot),
            "heat_pump_baseline_w": slot.heat_pump_w,
            "heat_pump_proposed_w": None if slot.heat_pump_w is None else round(heat_pump_power[index] - offset, 3),
            "pellet_used_kg": round(kg, 4),
            "pellet_remaining_kg": round(remaining, 4) if remaining is not None else None,
            **phase_values,
            **({
                "baseline_indoor_end_c": round(baseline_temperatures[index], 2),
                "baseline_within_comfort": thermal.within_comfort(baseline_temperatures[index]),
                "proposed_indoor_end_c": round(proposed_temperatures[index], 2) if proposed_temperatures else None,
                "proposed_within_comfort": thermal.within_comfort(proposed_temperatures[index]) if proposed_temperatures else None,
            } if index < len(baseline_temperatures) else {}),
        })
    valid = feasible(planned_slots, grid, phases)
    show_rows = valid or objective == "baseline"
    pellet_cost = sum(kg for _, kg in fuel.values()) * pellet.price_per_kg if pellet else 0
    return {
        "status": "Available" if valid else "Grid limits exceeded" if objective == "baseline" else "No feasible proposal found",
        "reason": (
            "EV power is fixed. Proposed batteries preserve their starting charge and cannot charge from EV export."
            if valid else "This schedule exceeds the configured grid limits."
        ),
        "currency": currency,
        "phase_limits_checked": phase_limits is not None,
        "phase_forecast_method": (
            "Conservative load and solar allocation" if any(slot.phase_distribution_unknown for slot in slots)
            else "Per-phase forecast" if phase_limits is not None
            else "Aggregate forecast"
        ),
        "round_trip_efficiency_percent": round_trip_efficiency * 100,
        "battery_start_soc_percent": [round(100 * battery.start_kwh / battery.capacity_kwh, 3) for battery in batteries],
        "baseline_cost": round(sum(row["baseline_cost"] for row in rows), 4),
        "proposed_cost": round(grid_cost(grid) + pellet_cost, 4) if show_rows else None,
        "pellet_cost": round(pellet_cost, 4) if valid and pellet else None,
        "intervals": rows if show_rows else [],
        "totals": _totals(slots, grid) if show_rows else None,
        **({"heating_costs": _heating_costs(slots, heat_costs)} if heat_costs is not None else {}),
        **({"thermal": thermal_summary} if thermal_summary else {}),
    }


def _totals(slots, grid):
    import_kwh = export_kwh = import_cost = export_income = charge_cost = discharge_value = 0.0
    for slot, net in zip(slots, grid, strict=True):
        imported, exported = max(0, net) / _W_PER_QUARTER_KWH, max(0, -net) / _W_PER_QUARTER_KWH
        import_kwh += imported
        export_kwh += exported
        import_cost += imported * slot.import_price
        export_income += exported * slot.export_price
        ev_delta = _cost(net, slot) - _cost(net - slot.ev_w, slot)
        if slot.ev_w > 0:
            charge_cost += ev_delta
        elif slot.ev_w < 0:
            discharge_value -= ev_delta
    return {
        "import_kwh": round(import_kwh, 3), "export_kwh": round(export_kwh, 3),
        "import_cost": round(import_cost, 4), "export_income": round(export_income, 4),
        "ev_charge_cost": round(charge_cost, 4), "ev_discharge_value": round(discharge_value, 4),
    }


def _heating_costs(slots, inputs):
    covered = [slot for slot in slots if slot.heat_pump_w is not None]
    if not covered:
        return None
    cop, pellet_price, pellet_yield, wood_price, wood_yield = inputs
    electric_kwh = sum(slot.heat_pump_w for slot in covered) / _W_PER_QUARTER_KWH
    useful_kwh = electric_kwh * cop if cop else None
    return {
        "quarters": len(covered),
        "electric_kwh": round(electric_kwh, 3),
        "useful_kwh": None if useful_kwh is None else round(useful_kwh, 3),
        "heat_pump_cost": round(sum(
            _cost(slot.grid_w, slot) - _cost(slot.grid_w - slot.heat_pump_w, slot) for slot in covered
        ), 4),
        "pellet_fuel_cost": round(useful_kwh / pellet_yield * pellet_price, 4)
        if useful_kwh is not None and pellet_yield and pellet_price is not None else None,
        "wood_fuel_cost": round(useful_kwh / wood_yield * wood_price, 4)
        if useful_kwh is not None and wood_yield and wood_price is not None else None,
    }


def compare_strategies(*request, **options):
    """Use the same forecasts and fixed EV plan for the three selectable strategies."""
    trading = compare(*request, **options)
    alternatives = {}
    for key in ("zero_grid", "baseline"):
        scenario = compare(*request, objective=key, **options)
        alternatives[key] = {field: scenario[field] for field in (
            "status", "reason", "proposed_cost", "pellet_cost", "intervals", "totals",
            "battery_start_soc_percent",
        )}
        if "thermal" in scenario:
            alternatives[key]["thermal"] = scenario["thermal"]
    return {**trading, "alternatives": alternatives}
