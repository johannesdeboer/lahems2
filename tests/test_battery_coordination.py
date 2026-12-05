"""Verify joint battery previews and learning against simulated Recorder values."""

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

from custom_components.lahems2.battery_coordination import preview_dispatch, transition_exceeds_limits
from custom_components.lahems2.battery_review import compare_predictions, freeze_prediction
from custom_components.lahems2.const import ROLES
from custom_components.lahems2.recorder_series import RecordedSeries


NOW = datetime(2026, 12, 5, 10, 5, tzinfo=UTC)
QUARTER = timedelta(minutes=15)
LIMITS = {"import_limit_w": 4000, "export_limit_w": 4000,
          "phase_import_limit_w": 2000, "phase_export_limit_w": 2000}
SOURCE = {"soc": "sensor.soc", "power": "sensor.power", "sign": -1, "capacity": 5}


def proposal(now, target=600, ev_power=0):
    start = now.replace(minute=now.minute // 15 * 15, second=0, microsecond=0) + QUARTER
    return {"status": "Available", "battery_start_soc_percent": [40], "intervals": [{
        "start": start.isoformat(), "end": (start + QUARTER).isoformat(),
        "battery_power_w": [target], "battery_end_soc_percent": [43], "ev_power_w": ev_power,
    }]}


def test_predictions_are_frozen_and_learn_only_from_matching_recorded_power():
    predictions = {}
    states = {"sensor.soc": [], "sensor.power": []}
    for i in range(10):
        now = NOW - timedelta(minutes=30 * (11 - i))
        plan = proposal(now)
        start = datetime.fromisoformat(plan["intervals"][0]["start"])
        end = start + QUARTER
        assert freeze_prediction(plan, [SOURCE], now, predictions)
        plan["intervals"][0]["battery_end_soc_percent"] = [91]
        assert not freeze_prediction(plan, [SOURCE], now + timedelta(minutes=1), predictions)
        states["sensor.soc"].extend([
            SimpleNamespace(last_updated=start, state=41),
            SimpleNamespace(last_updated=end, state=43 if i < 8 else 32),
        ])
        states["sensor.power"].append(SimpleNamespace(last_updated=start, state=-600 if i < 8 else 900))
    def series(rows):
        return RecordedSeries(rows, lambda row: row.state)
    accuracy, = compare_predictions(predictions, states, series, series, NOW, [SOURCE])
    assert accuracy["samples"] == 10
    assert accuracy["mae_pp"] == 2.2
    assert accuracy["learning"]["charge"] == {"samples": 8, "correction_pp": -1}
    assert accuracy["learning"]["discharge"]["correction_pp"] is None
    assert accuracy["recent"][0]["forecast_soc"] == 43
    assert not accuracy["recent"][0]["comparable"]


def snapshot():
    roles = {ROLES[key].label: {"last_reported": NOW.isoformat(), "entity_id": None}
             for key in ("grid_meter", "ev_power", "ev_schedule")}
    roles.update({f"Battery 1 · {name}": {"last_reported": NOW.isoformat()}
                  for name in ("Measured power", "State of charge")})
    return {"roles": roles, "energy": {
        "grid_w": 1000, "ev_connected": False, "ev_w": 0, "external_ev_schedule": [],
        "phase_measurements": {"l1": {"net_power_w": 700}, "l2": {"net_power_w": 200}, "l3": {"net_power_w": 100}},
        "batteries": [{"name": "Battery 1", "power_w": 100, "soc_percent": 40,
                       "reserve_percent": 20, "phase": "l1"}],
    }}


def test_dispatch_simulates_setpoint_replacement_and_blocks_stale_or_overloaded_inputs():
    values = snapshot()
    ready = preview_dispatch(values, proposal(NOW), LIMITS, NOW)["trading"]
    assert ready["status"] == "Preview ready"
    assert ready["grid_w"] == 1500
    assert ready["phase_w"] == {"l1": 1200, "l2": 200, "l3": 100}
    blocked = preview_dispatch(values, proposal(NOW, target=2000), LIMITS, NOW)["trading"]
    assert blocked["status"] == "Hold"
    assert "grid limit" in blocked["reason"]
    values["roles"][ROLES["grid_meter"].label]["last_reported"] = (NOW - timedelta(seconds=40)).isoformat()
    stale = preview_dispatch(values, proposal(NOW), LIMITS, NOW)["trading"]
    assert stale["status"] == "Hold"
    assert "fresh total grid power" in stale["reason"]


def test_dispatch_uses_fixed_ev_schedule_and_holds_during_export():
    values = snapshot()
    plan = proposal(NOW, ev_power=-300)
    roles = values["roles"]
    roles[ROLES["ev_power"].label]["entity_id"] = "sensor.charger"
    values["energy"].update(ev_connected=True, ev_w=0)
    assert "accepted EV schedule" in preview_dispatch(values, plan, LIMITS, NOW)["trading"]["reason"]
    values["energy"]["external_ev_schedule"] = [{"start": plan["intervals"][0]["start"], "power_w": -300}]
    values["energy"]["ev_w"] = -100
    assert "EV is exporting" in preview_dispatch(values, plan, LIMITS, NOW)["trading"]["reason"]


def test_dispatch_holds_when_phases_are_visible_while_primary_recovers():
    values = snapshot()
    values["energy"]["grid_meter_status"] = {
        "quality": "total_only", "primary_recovering": True, "last_reported": NOW.isoformat(),
    }
    assert preview_dispatch(values, proposal(NOW), LIMITS, NOW)["trading"] == {
        "status": "Hold", "reason": "The selected grid meter has incomplete live data.",
    }


def test_fleet_max_charge_shares_headroom_instead_of_sending_full_power_to_each_battery():
    values = snapshot()
    batteries = values["energy"]["batteries"]
    batteries[0].update(capacity_kwh=5, charge_limit_w=1500, discharge_limit_w=1500)
    batteries.append({**batteries[0], "name": "Battery 2", "power_w": 0})
    for role in ("Measured power", "State of charge"):
        values["roles"][f"Battery 2 · {role}"] = {"last_reported": NOW.isoformat()}
    plans = preview_dispatch(values, {}, LIMITS, NOW)
    assert plans["max_buy"]["status"] == "Preview ready"
    targets = [row["target_w"] for row in plans["max_buy"]["batteries"]]
    assert targets[0] == targets[1]
    assert 1390 <= sum(targets) <= 1400
    assert plans["max_buy"]["phase_w"]["l1"] <= 2000
    assert [row["target_w"] for row in plans["pause"]["batteries"]] == [0, 0]


def test_fleet_rejects_unsafe_partial_transition_even_when_final_net_power_is_unchanged():
    energy = snapshot()["energy"]
    energy["batteries"][0]["power_w"] = 1000
    energy["batteries"].append({**energy["batteries"][0], "power_w": -1000})
    assert transition_exceeds_limits(energy, [-1000, 1000], 0, {}, (4000, 4000, 2000, 2000))
