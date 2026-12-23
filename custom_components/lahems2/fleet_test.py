"""Read-only commissioning diagnostics for a real Home Assistant installation."""

import probatio as vol

from homeassistant.components import websocket_api
from homeassistant.config_entries import ConfigEntryState
from homeassistant.helpers import entity_registry as er

from .battery_control import battery_controls
from .battery_coordination import FLEET_MODES
from .const import BATTERIES, DOMAIN, PHASE_LABELS, ROLES
from .fleet_dispatch import fleet_offers

PANEL_PATH = "lahems2-fleet-test"


def _candidate_entities(hass, power_entity_id):
    """Find possible controller entities on the measured battery's HA device."""
    registry = er.async_get(hass)
    power = registry.async_get(power_entity_id) if power_entity_id else None
    if not power or not power.device_id:
        return []
    candidates = []
    for entry in er.async_entries_for_device(registry, power.device_id):
        if entry.domain not in {"number", "select"} or entry.disabled_by:
            continue
        state = hass.states.get(entry.entity_id)
        attributes = state.attributes if state else {}
        if entry.domain == "number" and attributes.get("unit_of_measurement") not in {"W", "kW"}:
            continue
        candidates.append({
            "entity_id": entry.entity_id, "state": state.state if state else None,
            **{key: attributes[key] for key in ("unit_of_measurement", "min", "max", "step", "options")
               if key in attributes},
        })
    return sorted(candidates, key=lambda row: row["entity_id"])


def fleet_test_report(hass, profile, snapshot, previews, mode, now):
    """Run the same fleet preflight and export diagnostic evidence without executing it."""
    energy, roles = snapshot["energy"], snapshot["roles"]
    _, rehearsal = fleet_offers(hass, profile, snapshot, {mode: previews[mode]}, now, rehearsal=True)
    script, actual = fleet_offers(hass, profile, snapshot, {mode: previews[mode]}, now)
    reviewed = rehearsal[mode]
    request = reviewed.get("request", {})
    meter = energy.get("grid_meter_status")
    total = roles[ROLES["grid_meter"].label]
    controls = battery_controls(hass, profile.get(BATTERIES, []))
    batteries = [
        {
            "name": battery["name"], "power_entity_id": battery["power_entity_id"],
            "soc_entity_id": battery["soc_entity_id"], "phase": battery["phase"],
            "measured_w": battery["power_w"], "soc_percent": battery["soc_percent"],
            "reserve_percent": battery["reserve_percent"], "control": control,
            "candidates": _candidate_entities(hass, battery["power_entity_id"]),
            "power_last_reported": roles[f"Battery {index} · Measured power"].get("last_reported"),
        }
        for index, (battery, control) in enumerate(zip(energy["batteries"], controls, strict=True), 1)
    ]
    return {
        "captured_at": now.isoformat(), "mode": FLEET_MODES[mode], "dry_run": True,
        "grid": {"net_w": energy["grid_w"], "meter": meter, "total_entity_id": (meter or total).get("entity_id"),
                 "last_reported": (meter or total).get("last_reported"),
                 "phases": {phase: energy["phase_measurements"].get(phase, {}) for phase in PHASE_LABELS},
                 "diagnostics": energy.get("phase_diagnostics", {})},
        "ev": {"connected": energy["ev_connected"], "measured_w": energy["ev_w"],
               "schedule_status": energy["ev_schedule_status"],
               "planned_w": previews[mode].get("ev_w")},
        "batteries": batteries,
        "preview": previews[mode],
        "rehearsal": {"passed": bool(request), "reason": reviewed["reason"],
                      "payload": {key: value for key, value in request.items() if key != "request_id"}},
        "live_handoff": {"script": script, "reason": actual[mode]["reason"]},
    }


@websocket_api.websocket_command({
    vol.Required("type"): "lahems2/fleet_test",
    vol.Required("mode"): vol.In(tuple(FLEET_MODES)),
})
@websocket_api.require_admin
@websocket_api.async_response
async def websocket_fleet_test(hass, connection, msg):
    """Capture a fleet dispatch rehearsal without calling HA services."""
    entries = [entry for entry in hass.config_entries.async_entries(DOMAIN)
               if entry.state is ConfigEntryState.LOADED]
    if len(entries) != 1:
        connection.send_error(msg["id"], "unavailable", "LAHEMS2 is unavailable.")
        return
    connection.send_result(msg["id"], entries[0].runtime_data.fresh_fleet_test(msg["mode"]))
