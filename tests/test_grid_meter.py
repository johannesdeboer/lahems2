"""Verify meter outages, partial reserve profiles and delayed recovery."""

from datetime import UTC, datetime, timedelta

from custom_components.lahems2.const import BACKUP_METER_ROLES, PHASE_METER_ROLES, ROLES
from custom_components.lahems2.grid_meter import GridMeterFailover

NOW = datetime(2026, 12, 4, 17, tzinfo=UTC)
PRIMARY = ROLES["grid_meter"].label
BACKUP = ROLES["backup_grid_meter"].label
L1 = PHASE_METER_ROLES["phase_l1_power"].label
BACKUP_L1_IMPORT = BACKUP_METER_ROLES["backup_phase_l1_import"].label
BACKUP_L1_EXPORT = BACKUP_METER_ROLES["backup_phase_l1_export"].label


def reading(name, value, unit="W", *, at=NOW, usable=True):
    return {"entity_id": name, "reading": value, "unit": unit, "last_reported": at.isoformat(), "usable": usable}


def inputs():
    return {
        **{role.label: {} for role in (*PHASE_METER_ROLES.values(), *BACKUP_METER_ROLES.values())},
        PRIMARY: reading("sensor.main", 1700),
        L1: reading("sensor.main_l1", 700),
        BACKUP: reading("sensor.reserve", -1.6, "kW"),
        BACKUP_L1_IMPORT: reading("sensor.reserve_l1_import", 1.0, "kW"),
        BACKUP_L1_EXPORT: reading("sensor.reserve_l1_export", 400),
    }


def test_switches_total_and_phases_together_and_waits_for_a_new_primary_report():
    failover, rows = GridMeterFailover(), inputs()
    settings = {"backup_grid_positive_export": True, "meter_recovery_seconds": 10}
    assert failover.update(rows, settings, NOW)["grid_w"] == 1700
    rows[L1]["usable"] = False
    switched = failover.update(rows, settings, NOW)
    assert switched["grid_meter_status"]["source"] == "backup"
    assert switched["grid_meter_status"]["entity_id"] == "sensor.reserve"
    assert switched["grid_w"] == 1600
    assert switched["phase_measurements"]["l1"]["net_power_w"] == 600

    start = NOW + timedelta(seconds=2)
    rows[PRIMARY].update(last_reported=start.isoformat())
    rows[L1].update(last_reported=start.isoformat(), usable=True)
    recovering = failover.update(rows, settings, start)
    assert recovering["grid_meter_status"]["primary_recovering"]
    recovered = start + timedelta(seconds=10)
    assert failover.update(rows, settings, recovered)["grid_w"] == 1600
    for label in (PRIMARY, L1):
        rows[label]["last_reported"] = recovered.isoformat()
    assert failover.update(rows, settings, recovered)["grid_w"] == 1700


def test_partial_backup_and_both_totals_missing_are_distinguishable():
    failover, rows = GridMeterFailover(), inputs()
    rows[PRIMARY]["usable"] = False
    rows[BACKUP_L1_EXPORT]["usable"] = False
    result = failover.update(rows, {}, NOW)
    assert result["grid_w"] == -1600
    assert result["phase_measurements"] == {}
    assert result["grid_meter_status"]["quality"] == "total_only"
    assert not result["grid_meter_status"]["phase_data_complete"]

    rows[BACKUP]["usable"] = False
    result = failover.update(rows, {}, NOW)
    assert result["grid_w"] is None
    assert result["phase_measurements"] == {}
    assert result["grid_meter_status"]["quality"] == "unavailable"


def test_profile_with_a_shared_source_cannot_supply_a_backup():
    rows = inputs()
    rows[L1]["entity_id"] = rows[BACKUP_L1_IMPORT]["entity_id"]
    rows[PRIMARY]["usable"] = False
    result = GridMeterFailover().update(rows, {}, NOW)
    assert result["grid_w"] is None
    assert result["grid_meter_status"]["backup_quality"] == "shared_sources"
