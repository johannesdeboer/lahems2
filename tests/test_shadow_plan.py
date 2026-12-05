"""Exercise dispatch constraints for the read-only battery comparison."""

from datetime import UTC, datetime

import pytest

from custom_components.lahems2.energy import QUARTER, battery_schedule, phase_measurements
from custom_components.lahems2.forecast_sources import entsoe_prices, hourly_solar_power
from custom_components.lahems2.pellet import Pellet, stock_kg
from custom_components.lahems2.shadow_plan import Battery, QuarterInput, compare, compare_strategies, forecast
from custom_components.lahems2.thermal import Observation, ThermalModel, ThermalScenario, fit

START = datetime(2026, 11, 23, 0, 0, tzinfo=UTC)


def test_sessy_start_only_schedule_requires_explicit_cadence_and_keeps_gaps():
    attributes = {"dynamic_schedule": {START: -1, (START + 2 * QUARTER).isoformat(): 0.8},
                  "unit_of_measurement": "kW"}
    assert battery_schedule(attributes, {}, START, 50, 100)["intervals"] == []
    battery = {"capacity": 4, "schedule_minutes": "15", "schedule_sign": "positive_discharge"}
    result = battery_schedule(attributes, battery, START + QUARTER / 2, 50, 100)
    assert result["status"] == "Available"
    first, after_gap = result["intervals"]
    assert first["power_w"] == 1000
    assert first["start_soc_percent"] == 50
    assert first["end_soc_percent"] == 53.125
    assert after_gap["start"] == (START + 2 * QUARTER).isoformat()
    assert after_gap["power_w"] == -800
    assert "end_soc_percent" not in after_gap


def test_external_schedule_handles_fall_dst_and_zero_without_guessing():
    first = {"start": "2026-10-25T02:00:00+02:00", "end": "2026-10-25T02:00:00+01:00", "power_w": 0}
    second = {"start": first["end"], "end": "2026-10-25T02:15:00+01:00", "power_w": 1000}
    now = datetime.fromisoformat(first["start"])
    result = battery_schedule({"intervals": [first, second]}, {"capacity": 4}, now, 25, 100)
    assert [row["power_w"] for row in result["intervals"]] == [0, 0, 0, 0, 1000]
    assert result["intervals"][-1]["end_soc_percent"] == 31.25
    assert battery_schedule({"intervals": [second, second]}, {}, now, None, 90)["status"] == (
        "Overlapping schedule intervals"
    )


def test_provider_forecasts_preserve_resolution_signs_and_gaps():
    prices = [{"time": (START + index * QUARTER).isoformat(), "price": value}
              for index, value in ((0, -0.05), (1, 0.2), (3, 0.4))]
    assert entsoe_prices({"prices": prices}) == {
        START: -0.05, START + QUARTER: 0.2, START + 3 * QUARTER: 0.4,
    }
    assert entsoe_prices({"prices": [prices[0], {"time": (START + 4 * QUARTER).isoformat(), "price": 0.2}]}) == {}
    assert hourly_solar_power({"wh_period": {
        "2026-11-23T01:00:00+01:00": 1200,
        "2026-11-23T03:00:00+01:00": 0,
    }}) == {START + interval * QUARTER: power for interval, power in (
        (0, 1200), (1, 1200), (2, 1200), (3, 1200), (8, 0), (9, 0), (10, 0), (11, 0),
    )}
    half_hour_zone = hourly_solar_power({"wh_period": {"2026-11-23T06:00:00+05:30": 800}})
    assert half_hour_zone == {START + index * QUARTER: 800 for index in range(2, 6)}


def test_room_model_calibrates_heating_and_cooling_and_checks_later_history():
    actual = ThermalModel(0.025, 0.25, 2400, 0, 0)
    indoor = 20
    records = []
    for index in range(160):
        outdoor = 8 + index % 4
        power = actual.max_power_w if index % 8 < 4 else 0
        indoor_next = actual.step(indoor, outdoor, power)
        records.append(Observation(START + index * QUARTER, indoor, outdoor, power, indoor_next))
        indoor = indoor_next
    learned = fit(records)
    assert learned.loss == pytest.approx(actual.loss)
    assert learned.gain_per_kw == pytest.approx(actual.gain_per_kw)
    assert learned.validation_mae_c == pytest.approx(0)
    assert fit(records[:70]) is None
    disturbed = records[:120] + [
        Observation(row.start, row.indoor_c, row.outdoor_c, row.heat_w, row.end_c + 0.8)
        for row in records[120:]
    ]
    assert fit(disturbed) is None


def test_heat_can_shift_earlier_and_keeps_comfort_and_the_accepted_ev_schedule():
    model = ThermalModel(0.02, 0.2, 1500, 0.25, 100)
    thermal = ThermalScenario(model, 20.0, 20.0, 0.5, (16.0, 16.0, 16.0), "Outdoor forecast")
    slots = [
        QuarterInput(START, 300, 0, 0, 0.05, 0.02, 0),
        QuarterInput(START + QUARTER, 1800, 0, 400, 0.6, 0.02, 1500),
        QuarterInput(START + 2 * QUARTER, 300, 0, -100, 0.15, 0.08, 0),
    ]
    plan = compare_strategies(slots, [], "EUR", thermal=thermal, heat_costs=(3, 0.5, 4, 0.3, 3))
    rows = plan["intervals"]
    assert plan["thermal"]["status"] == "Heating shifted"
    assert [row["heat_pump_proposed_w"] for row in rows] == [1500, 0, 0]
    assert [row["ev_power_w"] for row in rows] == [0, 400, -100]
    assert sum(row["household_demand_w"] for row in rows) == sum(slot.demand_w for slot in slots)
    assert all(row["proposed_within_comfort"] for row in rows)
    assert plan["proposed_cost"] < plan["baseline_cost"]
    assert plan["heating_costs"]["wood_fuel_cost"] == pytest.approx(0.1125)
    assert plan["heating_costs"]["pellet_fuel_cost"] == pytest.approx(0.1406)
    assert plan["totals"]["ev_charge_cost"] == pytest.approx(0.06)
    assert plan["totals"]["ev_discharge_value"] == pytest.approx(0.00375, abs=0.00006)

    limited = compare(slots, [], "EUR", import_limit=2250,
                      thermal=ThermalScenario(model, 20, 20, 0.1, (4, 4, 4), "Outdoor forecast"))
    assert limited["thermal"]["status"] == "Baseline heat-pump timing retained"
    assert not limited["intervals"][0]["baseline_within_comfort"]


def test_strategy_for_zero_grid_exchange_avoids_trading_through_the_grid():
    slots = [
        QuarterInput(START, 500, 0, 0, 0.04, 0.02),
        QuarterInput(START + QUARTER, 500, 0, 0, 0.3, 0.2),
    ]
    battery = Battery(capacity_kwh=4, start_kwh=2, reserve_kwh=0, charge_limit_w=2000, discharge_limit_w=2000)
    plan = compare_strategies(slots, [battery], "EUR", 1)
    baseline = plan["alternatives"]["baseline"]
    zero_grid = plan["alternatives"]["zero_grid"]
    exchange = lambda strategy: sum(strategy["totals"][field] for field in ("import_kwh", "export_kwh"))
    assert plan["proposed_cost"] < zero_grid["proposed_cost"]
    assert exchange(zero_grid) < exchange(plan)
    assert exchange(zero_grid) == pytest.approx(exchange(baseline))
    assert all(row["battery_power_w"] == [0] for row in baseline["intervals"])

def test_batteries_do_not_charge_from_ev_export_and_preserve_starting_charge():
    slots = [
        QuarterInput(START, 300, 0, 0, 0.04, 0.03),
        QuarterInput(START + QUARTER, 300, 0, -4000, 0.55, 0.50),
        QuarterInput(START + 2 * QUARTER, 2800, 0, 0, 0.65, 0.45),
        QuarterInput(START + 3 * QUARTER, 300, 0, 0, 0.05, 0.04),
    ]
    battery = Battery(capacity_kwh=4, start_kwh=2, reserve_kwh=1, charge_limit_w=1800, discharge_limit_w=2000)
    plan = compare(slots, [battery, battery], "EUR", 0.9)
    rows = plan["intervals"]
    assert plan["status"] == "Available"
    assert plan["proposed_cost"] < plan["baseline_cost"]
    assert rows[1]["ev_power_w"] == -4000
    assert all(power <= 0 for power in rows[1]["battery_power_w"])
    assert rows[-1]["battery_end_soc_percent"] == [50, 50]
    for row in rows:
        assert all(-2000 <= power <= 1800 for power in row["battery_power_w"])
        assert all(25 <= soc <= 100 for soc in row["battery_end_soc_percent"])
        assert not min(row["battery_power_w"]) < 0 < max(row["battery_power_w"])
    ac_energy = sum(sum(row["battery_power_w"]) / 4000 for row in rows)
    assert ac_energy > 0  # Conversion losses consume energy over the complete cycle.


def test_infeasible_grid_limit_keeps_reference_cost_only():
    slots = [QuarterInput(START, 3500, 0, 0, 0.30, 0.20)]
    battery = Battery(capacity_kwh=4, start_kwh=2, reserve_kwh=1, charge_limit_w=1800, discharge_limit_w=2000)
    plan = compare(slots, [battery], "EUR", import_limit=1000)
    assert plan["status"] == "No feasible proposal found"
    assert plan["baseline_cost"] == pytest.approx(0.2625)
    assert plan["proposed_cost"] is None
    assert plan["intervals"] == []


def test_ev_charge_uses_headroom_on_its_phase_and_battery_uses_its_own_phase():
    slots = [
        QuarterInput(START, 1500, 0, 2300, 0.02, 0.01, phase_grid_w=(2800, 1000, 0)),
        QuarterInput(START + QUARTER, 2000, 0, 0, 0.60, 0.40, phase_grid_w=(1000, 1000, 0)),
    ]
    l1 = compare(slots, [Battery(4, 2, 0, 2000, 2000, "l1")], "EUR", 1, 5000, 5000, phase_limits=(3000, 3000))
    l2 = compare(slots, [Battery(4, 2, 0, 2000, 2000, "l2")], "EUR", 1, 5000, 5000, phase_limits=(3000, 3000))
    assert l1["intervals"][0]["battery_power_w"] == [0]
    assert l2["intervals"][0]["battery_power_w"][0] > 0
    assert l2["intervals"][0]["phase_max_w"][0] == 2800
    assert l2["intervals"][0]["total_import_upper_w"] <= 5000


def test_total_limits_check_import_and_export_separately_across_phases():
    slot = QuarterInput(START, 2500, 2500, 0, 0.20, 0.10, phase_grid_w=(2500, -2500, 0))
    for limits in [(2000, 5000), (5000, 2000)]:
        plan = compare_strategies([slot], [], "EUR", 1, *limits, phase_limits=(3000, 3000))
        assert plan["intervals"] == []
        baseline = plan["alternatives"]["baseline"]["intervals"][0]
        assert baseline["total_import_upper_w"] == baseline["total_export_upper_w"] == 2500


def test_missing_phase_distribution_uses_worst_case_for_load_and_pv():
    slot = QuarterInput(
        START, 1500, 500, 700, 0.20, 0.15,
        phase_grid_w=(700, 0, 0), phase_distribution_unknown=True,
    )
    plan = compare_strategies([slot], [], "EUR", 1, 5000, 5000, phase_limits=(2000, 2000))
    assert plan["intervals"] == []
    baseline = plan["alternatives"]["baseline"]["intervals"][0]
    assert baseline["phase_max_w"] == [2200, 1500, 1500]
    assert baseline["phase_min_w"] == [200, -500, -500]


def test_phase_meter_sources_normalize_units_and_never_treat_a_stale_meter_as_zero():
    def reading(entity_id, value, unit, usable=True):
        return {"entity_id": entity_id, "reading": value, "unit": unit, "usable": usable}

    readings = {
        "L1 current": reading("sensor.input_a", "-4250", "mA"),
        "L1 net power": reading("sensor.input_b", "0.6", "kW"),
        "L2 import power": reading("sensor.input_c", "220", "W"),
        "L2 export power": reading("sensor.input_d", "0.3", "kW"),
        "L3 import power": reading("sensor.input_e", "720", "W"),
        "L3 export power": reading("sensor.input_f", "0", "W", usable=False),
    }
    assert phase_measurements(readings, positive_export=True) == {
        "l1": {"current_a": 4.25, "net_power_w": -600},
        "l2": {"current_a": None, "net_power_w": -80},
        "l3": {"current_a": None, "net_power_w": None},
    }


def test_forecast_keeps_negative_prices_and_rejects_ambiguous_or_unaligned_rows():
    row = {"start": START.isoformat(), "end": (START + QUARTER).isoformat(), "price_per_kwh": -0.12}
    assert forecast([row], "price_per_kwh") == {START: -0.12}
    assert forecast([row, row], "price_per_kwh") == {START: None}
    assert forecast([row], "price_per_kwh", nonnegative=True) == {START: None}
    assert not forecast([{**row, "end": (START + 2 * QUARTER).isoformat()}], "price_per_kwh")


def test_local_heat_uses_stock_on_most_valuable_quarter_then_returns_to_heat_pump():
    slots = [
        QuarterInput(START, 3500, 0, 0, 0.10, 0.05, heat_pump_w=2500),
        QuarterInput(START + QUARTER, 3500, 0, -500, 0.80, 0.35, heat_pump_w=2500),
        QuarterInput(START + 2 * QUARTER, 3500, 0, 0, 0.60, 0.30, heat_pump_w=2500),
        QuarterInput(START + 3 * QUARTER, 3500, 0, 0, 0.90, 0.35),
    ]
    plan = compare(slots, [], "EUR", pellet=Pellet(0.25, 0.5, 4, 4, 2))
    rows = plan["intervals"]
    assert [row["pellet_used_kg"] for row in rows] == [0, 0.25, 0, 0]
    assert [row["pellet_remaining_kg"] for row in rows] == [0.25, 0, 0, 0]
    assert rows[1]["ev_power_w"] == -500
    assert rows[1]["heat_pump_proposed_w"] == 500
    assert rows[2]["heat_pump_proposed_w"] == 2500
    assert rows[3]["heat_pump_proposed_w"] is None
    assert plan["pellet_cost"] == 0.125
    assert plan["baseline_cost"] - plan["proposed_cost"] == pytest.approx(0.275)


def test_hopper_percent_requires_capacity_and_preserves_confirmed_zero():
    reading = {"usable": True, "reading": "25", "unit": "%"}
    assert stock_kg(reading, 12) == 3
    assert stock_kg(reading, None) is None
    assert stock_kg({**reading, "reading": "0"}, 12) == 0
    assert stock_kg({**reading, "usable": False}, 12) is None
