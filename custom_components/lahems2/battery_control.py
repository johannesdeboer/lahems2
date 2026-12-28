"""Delegate explicitly selected battery modes to their existing HA controllers."""

import asyncio
from collections import Counter
from datetime import timedelta
from hashlib import sha256
import json

import probatio as vol

from homeassistant.components import websocket_api
from homeassistant.config_entries import ConfigEntryState
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.storage import Store
from homeassistant.util.dt import utcnow

from .const import BATTERIES, BATTERY_MAX_AGE, BINDINGS, DOMAIN, get_state, live_mode_enabled
from .energy import timestamp
from .model import numeric_value

CONTROL = "control"
COMMISSIONING = "commissioning"
NOT_COMMISSIONED = "Run the Live Mode readiness check for this battery"
MODES = {
    "pause": "Pause", "nom": "NoM", "max_buy": "Max charge",
    "max_sell": "Max discharge", "trading": "Maximise profit",
}
SELECT_DOMAINS = {"select", "input_select"}


def _bound_entity(hass, binding, domains):
    """Resolve an enabled binding without reusing a removed registry identity."""
    if not binding:
        return None
    registry = er.async_get(hass)
    identity = binding.get("registry_id")
    entry = registry.entities.get_entry(identity) if identity else registry.async_get(binding["entity_id"])
    if (identity and entry is None) or (entry and entry.disabled_by):
        return None
    entity_id = entry.entity_id if entry else binding["entity_id"]
    return entity_id if entity_id.partition(".")[0] in domains else None


def fingerprint(battery):
    """Hash every saved battery setting, so any remapping or limit change voids the record."""
    saved = {key: value for key, value in battery.items() if key != COMMISSIONING}
    return sha256(json.dumps(saved, sort_keys=True, default=str).encode()).hexdigest()


def commissioned(battery):
    """True only while the recorded readiness check matches the battery's current settings."""
    record = battery.get(COMMISSIONING)
    return isinstance(record, dict) and record.get("fingerprint") == fingerprint(battery)


def _lease_store(hass, entry):
    return Store(hass, 1, f"{DOMAIN}.{entry.entry_id}.fleet_lease")


async def async_restore_lease(hass, entry):
    """Reload a fleet lease saved before a restart so it keeps blocking commands."""
    state = get_state(hass)
    if state.fleet_lease is None and (data := await _lease_store(hass, entry).async_load()):
        if lease := timestamp(data.get("expires_at")):
            state.fleet_lease = lease


async def async_save_lease(hass, entry, expires):
    """Write the lease to disk; the caller holds it in memory once its checks still pass."""
    await _lease_store(hass, entry).async_save({"expires_at": expires.isoformat()})


async def async_clear_lease(hass, entry):
    get_state(hass).fleet_lease = None
    await _lease_store(hass, entry).async_remove()


def mode_options(state):
    """Return exact options advertised by a live controller."""
    if state is None or state.state in {"unavailable", "unknown"}:
        return []
    options = state.attributes.get("options")
    if not isinstance(options, (list, tuple)):
        return []
    return [option for option in options if isinstance(option, str) and option]


def _stale_reading(hass, bindings, now):
    """Explain why a battery's measured power or SoC cannot back a mode change."""
    for key, label in (("battery_power", "measured power"), ("battery_soc", "state of charge")):
        entity_id = _bound_entity(hass, bindings.get(key), {"sensor"})
        state = hass.states.get(entity_id) if entity_id else None
        if (state is None or numeric_value(state.state) is None
                or not timedelta(0) <= now - state.last_reported < BATTERY_MAX_AGE):
            return f"No fresh {label} reading"
    return None


def battery_controls(hass, batteries):
    """Report each configured controller and the modes it can currently accept."""
    controls = []
    now = utcnow()
    for battery in batteries:
        config = battery.get(CONTROL, {})
        power = battery.get(BINDINGS, {}).get("battery_power", {})
        entity_id = _bound_entity(hass, config.get("entity"), SELECT_DOMAINS)
        guard_id = _bound_entity(hass, config.get("guard"), {"automation"})
        state = hass.states.get(entity_id) if entity_id else None
        guard = hass.states.get(guard_id) if guard_id else None
        options = mode_options(state)
        modes = {key: config["modes"][key] for key in MODES if key in config.get("modes", {})}
        domain = entity_id.partition(".")[0] if entity_id else None
        if not config.get("enabled"):
            reason = "Manual control disabled" if config else "No manual controller configured"
        elif not commissioned(battery):
            reason = NOT_COMMISSIONED
        elif not options:
            reason = "Mode entity unavailable"
        elif (domain == "input_select" or config.get("guard")) and (guard is None or guard.state != "on"):
            reason = "Mode automation must be on"
        elif not hass.services.has_service(domain, "select_option"):
            reason = "Mode action unavailable"
        else:
            reason = _stale_reading(hass, battery.get(BINDINGS, {}), now)
        current = next((mode for mode, option in modes.items() if options and state.state == option), None)
        controls.append({
            "id": power.get("registry_id") or power.get("entity_id"),
            "entity_id": entity_id, "guard_id": guard_id, "configured": bool(config),
            "enabled": bool(config.get("enabled")), "current": current,
            "reported_option": state.state if options else None,
            "reason": reason, "modes": {
                mode: {"label": MODES[mode], "option": option,
                       "reason": reason or (None if option in options else "Controller no longer offers this option")}
                for mode, option in modes.items()
            },
        })

    runtime = get_state(hass)
    pending = runtime.pending_nom
    if pending and any(control["id"] == pending and control["current"] == "nom" for control in controls):
        runtime.pending_nom = None
        pending = None
    entities = Counter(control["entity_id"] for control in controls if control["entity_id"])
    for control in controls:
        if control["entity_id"] and entities[control["entity_id"]] > 1:
            control["reason"] = "This mode entity is mapped to more than one battery"
            for mode in control["modes"].values():
                mode["reason"] = control["reason"]
        unresolved = pending not in (None, control["id"])
        other_nom = any(other is not control and "nom" in other["modes"]
                        and (other["current"] == "nom" or other["reported_option"] is None)
                        for other in controls)
        if "nom" in control["modes"] and (unresolved or other_nom):
            request = control["modes"]["nom"]
            request["reason"] = request["reason"] or "Another controller is in NoM or its mode is unknown"
    return controls


@websocket_api.websocket_command({
    vol.Required("type"): "lahems2/battery_mode",
    vol.Required("battery"): str,
    vol.Required("mode"): vol.In(tuple(MODES)),
})
@websocket_api.require_admin
@websocket_api.async_response
async def websocket_battery_mode(hass, connection, msg):
    """Send one manual mode request to the mapped controller."""
    runtime = get_state(hass)
    lock = runtime.command_lock
    if lock.locked():
        connection.send_error(msg["id"], "busy", "Another battery mode request is in progress.")
        return
    async with lock:
        entries = [entry for entry in hass.config_entries.async_entries(DOMAIN)
                   if entry.state is ConfigEntryState.LOADED]
        if len(entries) == 1:
            await async_restore_lease(hass, entries[0])
        now = utcnow()
        if (runtime.fleet_lease or now) > now:
            connection.send_error(msg["id"], "busy", "A fleet request may still be active.")
            return
        profile = entries[0].data if len(entries) == 1 else {}
        if not live_mode_enabled(profile):
            connection.send_error(msg["id"], "shadow_mode", "Select Live Mode in Configure LAHEMS2 to send commands.")
            return
        controls = [control for control in battery_controls(hass, profile.get(BATTERIES, []))
                    if control["id"] == msg["battery"]]
        control = controls[0] if len(controls) == 1 else {}
        mode = control.get("modes", {}).get(msg["mode"])
        if not mode or mode["reason"]:
            connection.send_error(msg["id"], "mode_unavailable",
                                  mode["reason"] if mode else "This battery mode has no controller mapping.")
            return
        entity_id = control["entity_id"]
        option = mode["option"]
        if control["reported_option"] != option:
            if msg["mode"] == "nom":
                runtime.pending_nom = control["id"]
            try:
                async with asyncio.timeout(8):
                    await hass.services.async_call(
                        entity_id.partition(".")[0], "select_option",
                        {"entity_id": entity_id, "option": option}, blocking=True, context=connection.context(msg),
                    )
            except TimeoutError:
                connection.send_error(msg["id"], "mode_timeout", "Request timed out. Check the controller before retrying.")
                return
            except HomeAssistantError as err:
                connection.send_error(msg["id"], "mode_failed", str(err))
                return
        state = hass.states.get(entity_id)
        reported = bool(state and state.state == option)
        if reported and runtime.pending_nom == control["id"]:
            runtime.pending_nom = None
        connection.send_result(msg["id"], {
            "reported": reported,
            "option": option, "helper": entity_id.startswith("input_select."),
        })
