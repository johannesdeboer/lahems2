"""Select a coherent grid-meter profile with automatic failover and recovery."""

from dataclasses import dataclass
from datetime import datetime

from .const import (
    BACKUP_METER_ROLES, DEFAULT_METER_RECOVERY_SECONDS, METER_RECOVERY_SECONDS,
    PHASE_LABELS, PHASE_METER_ROLES, ROLES,
)
from .energy import phase_diagnostics, phase_measurements, timestamp, watts


@dataclass(frozen=True)
class MeterSample:
    """Normalized measurements from one source profile."""

    grid_w: float | None
    phases: dict
    grid_stamp: datetime | None
    complete_stamp: datetime | None
    phase_diagnostics: dict

    @property
    def quality(self) -> str:
        if self.grid_w is None:
            return "unavailable"
        return "complete" if self.complete_stamp is not None else "total_only"


def _meter_rows(readings, prefix):
    rows = {
        key: readings[(BACKUP_METER_ROLES[f"backup_{key}"] if prefix else role).label]
        for key, role in PHASE_METER_ROLES.items()
    }
    rows["grid_meter"] = readings[ROLES["backup_grid_meter" if prefix else "grid_meter"].label]
    return rows


def _sample(rows, required, settings, now, prefix=""):
    def report(row):
        stamp = timestamp(row.get("last_reported"))
        return stamp if row.get("usable") and stamp is not None and stamp <= now else None

    total = rows["grid_meter"]
    total_stamp = report(total)
    grid = watts(total["reading"], total["unit"]) if total_stamp else None
    if grid is not None and settings.get(f"{prefix}grid_positive_export"):
        grid = -grid

    phase_rows = {}
    for key, row in rows.items():
        if key == "grid_meter":
            continue
        if row.get("usable") and report(row) is None:
            row = {**row, "usable": False, "status": "No valid report time"}
        phase_rows[PHASE_METER_ROLES[key].label] = row
    phases = phase_measurements(phase_rows, settings.get(
        "backup_phase_positive_export" if prefix else "phase_power_positive_export", False
    ))
    reports = [report(row) for key, row in rows.items() if key == "grid_meter" or row.get("entity_id")]
    entity_ids = [row["entity_id"] for row in rows.values() if row.get("entity_id")]
    complete = grid is not None and (
        all(stamp is not None for stamp in reports)
        and len(set(entity_ids)) == len(entity_ids)
        and all(phases.get(phase, {}).get(kind) is not None for phase, kind in required)
        and all(
            values["net_power_w"] is not None or not any(
                rows[f"phase_{phase}_{kind}"].get("entity_id") for kind in ("power", "import", "export")
            )
            for phase, values in phases.items()
        )
    )
    return MeterSample(
        grid, phases, total_stamp, min(reports) if complete else None,
        phase_diagnostics(phase_rows, phases, now),
    )


class GridMeterFailover:
    """Prefer the primary profile and require fresh reports before returning to it."""

    def __init__(self):
        self._on_primary = True
        self._recovery_started = None
        self._first_recovery_report = None

    def update(self, readings: dict, settings: dict, now: datetime) -> dict:
        primary_rows = _meter_rows(readings, "")
        backup_rows = _meter_rows(readings, "backup_")
        # Match the primary's measurement types, even when the backup provides
        # them through a different HA integration or a pair of power sensors.
        required = {
            (phase, "current_a" if kind == "current" else "net_power_w")
            for phase in PHASE_LABELS
            for kind in ("current", "power", "import", "export")
            if primary_rows[f"phase_{phase}_{kind}"].get("entity_id")
        }
        primary = _sample(primary_rows, required, settings, now)
        backup = _sample(backup_rows, required, settings, now, "backup_")
        primary_ids = {row["entity_id"] for row in primary_rows.values() if row.get("entity_id")}
        backup_ids = {row["entity_id"] for row in backup_rows.values() if row.get("entity_id")}
        shared_sources = bool(primary_ids & backup_ids)
        if shared_sources:
            backup = MeterSample(None, {}, None, None, {})

        stamp = primary.complete_stamp
        if stamp is None:
            self._on_primary = False
            self._recovery_started = self._first_recovery_report = None
        elif not self._on_primary:
            if self._recovery_started is None:
                self._recovery_started = now
                self._first_recovery_report = stamp
            elapsed = (now - self._recovery_started).total_seconds()
            if elapsed >= settings.get(METER_RECOVERY_SECONDS, DEFAULT_METER_RECOVERY_SECONDS) and (
                stamp > self._first_recovery_report
            ):
                self._on_primary = True
                self._recovery_started = self._first_recovery_report = None

        source, selected, complete = None, None, False
        if self._on_primary:
            source, selected, complete = "primary", primary, True
        elif backup.complete_stamp is not None:
            source, selected, complete = "backup", backup, True
        elif backup.grid_w is not None:
            source, selected = "backup", backup
        elif primary.grid_w is not None:
            source, selected = "primary", primary

        phases = selected.phases if selected else {}
        last_reported = selected.complete_stamp if complete else selected.grid_stamp if selected else None
        return {
            "grid_w": selected.grid_w if selected else None,
            "phase_measurements": phases,
            "phase_diagnostics": selected.phase_diagnostics if selected else {},
            "grid_meter_status": {
                "source": source,
                "entity_id": (
                    (primary_rows if source == "primary" else backup_rows)["grid_meter"]["entity_id"]
                    if source else None
                ),
                "quality": "complete" if complete else "total_only" if selected else "unavailable",
                "primary_quality": primary.quality,
                "backup_quality": "shared_sources" if shared_sources else backup.quality,
                "primary_recovering": self._recovery_started is not None,
                "phase_data_complete": complete and all(
                    phases.get(phase, {}).get(kind) is not None
                    for phase in PHASE_LABELS for kind in ("current_a", "net_power_w")
                ),
                "last_reported": last_reported.isoformat() if last_reported else None,
            },
        }
