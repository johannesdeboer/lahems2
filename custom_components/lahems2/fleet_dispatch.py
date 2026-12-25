"""Hand an approved, expiring fleet plan to one Home Assistant controller."""

import asyncio
from hashlib import sha256
import json

import probatio as vol

from homeassistant.components import websocket_api
from homeassistant.config_entries import ConfigEntryState
from homeassistant.exceptions import HomeAssistantError
from homeassistant.util.dt import utcnow

from .battery_control import (
    NOT_COMMISSIONED, _bound_entity, async_clear_lease, async_restore_lease, async_save_lease, battery_controls,
    commissioned,
)
from .battery_coordination import FLEET_MODES, GRID_LIMITS, transition_exceeds_limits
from .const import BATTERIES, DOMAIN, PHASE_LABELS, SETTINGS, get_state, live_mode_enabled
from .energy import timestamp
from .model import numeric_value

FLEET = "fleet_dispatch"


def fleet_offers(hass, profile, snapshot, previews, now, *, rehearsal=False):
    """Review transfer readiness without issuing a command."""
    settings = profile.get(SETTINGS, {})
    config = settings.get(FLEET, {})
    if not rehearsal and not live_mode_enabled(profile):
        return None, {mode: {"reason": "Select Live Mode in Configure LAHEMS2 to submit a quarter.", "request_id": None}
                      for mode in previews}
    if not config and not rehearsal:
        return None, {mode: {"reason": "Configure Fleet dispatch to submit a quarter.", "request_id": None}
                      for mode in previews}
    script = None if rehearsal else _bound_entity(hass, config.get("script"), {"script"})
    ready = None if rehearsal else _bound_entity(hass, config.get("ready"), {"binary_sensor"})
    state = hass.states.get(ready) if ready else None
    script_state = hass.states.get(script) if script else None
    energy = snapshot["energy"]
    batteries = energy["batteries"]
    controls = battery_controls(hass, profile.get(BATTERIES, []))
    runtime = get_state(hass)
    if (runtime.fleet_lease or now) > now:
        reason = "A fleet request may still be active. Wait for its expiry."
    elif not rehearsal and not all(commissioned(battery) for battery in profile.get(BATTERIES, [])):
        reason = f"{NOT_COMMISSIONED}. Every battery needs one."
    elif not rehearsal and (not state or state.state != "on"):
        reason = "The fleet controller has not confirmed readiness."
    elif not rehearsal and (
        not script_state or script_state.state != "off" or not hass.services.has_service("script", script_state.object_id)
    ):
        reason = "The fleet dispatch script is unavailable or running."
    elif runtime.pending_nom or any(
        "nom" in control["modes"] and (control["current"] == "nom" or control["reported_option"] is None)
        for control in controls
    ):
        reason = "Resolve independent battery NoM control first."
    elif any(energy["phase_measurements"].get(phase, {}).get("current_a") is None for phase in PHASE_LABELS):
        reason = "Fresh current readings are required on all phases."
    else:
        reason = None

    offers = {}
    for mode, preview in previews.items():
        blocked = reason or (preview["reason"] if preview["status"] != "Preview ready" else None)
        request = None
        if not blocked:
            ids = [battery["power_entity_id"] for battery in batteries]
            targets = [row["target_w"] for row in preview["batteries"]]
            limits = tuple(numeric_value(settings.get(key)) for key in GRID_LIMITS)
            if timestamp(preview["start"]) <= now:
                blocked = "Waiting for a plan for the next full quarter."
            elif not all(ids) or len(set(ids)) != len(ids):
                blocked = "Every battery needs a distinct measured power entity."
            elif (energy["ev_w"] or 0) < 0 and any(target > 0 for target in targets):
                blocked = "The EV is exporting."
            elif any(not _within_rating(battery, target) for battery, target in zip(batteries, targets, strict=True)):
                blocked = "A target is outside its configured battery power limits."
            elif transition_exceeds_limits(energy, targets, preview["ev_w"], settings, limits):
                blocked = "A partial transition would exceed a grid limit."
            else:
                request = {
                    "mode": mode, "start": preview["start"], "expires_at": preview["end"],
                    "expected_ev_w": preview["ev_w"],
                    "limits_w": dict(zip(GRID_LIMITS, limits, strict=True)),
                    "targets": [
                        {"power_entity_id": entity_id, "target_w": target}
                        for entity_id, target in zip(ids, targets, strict=True)
                    ],
                }
                request["request_id"] = sha256(json.dumps([script, ready, request], sort_keys=True).encode()).hexdigest()
        offers[mode] = {"reason": blocked, "request_id": request["request_id"] if request else None}
        if request:
            offers[mode]["request"] = request
    return script, offers


def _within_rating(battery, target):
    charge = numeric_value(battery.get("charge_limit_w"))
    discharge = numeric_value(battery.get("discharge_limit_w"))
    return charge is not None and discharge is not None and -discharge <= target <= charge


def _reviewed_request(entry, msg):
    """Return the script and request the admin reviewed, or the reason it no longer applies."""
    if entry.state is not ConfigEntryState.LOADED or not live_mode_enabled(entry.data):
        return None, None, "LAHEMS2 settings changed. Review the updated quarter."
    script, offers = entry.runtime_data.fresh_fleet_offers()
    offer = offers[msg["mode"]]
    request = offer.get("request")
    if not request or offer["request_id"] != msg["request_id"] or timestamp(request["start"]) <= utcnow():
        return None, None, offer["reason"] or "Review the updated quarter."
    return script, request, None


@websocket_api.websocket_command({
    vol.Required("type"): "lahems2/fleet_dispatch",
    vol.Required("mode"): vol.In(tuple(FLEET_MODES)),
    vol.Required("request_id"): str,
})
@websocket_api.require_admin
@websocket_api.async_response
async def websocket_fleet_dispatch(hass, connection, msg):
    """Submit the reviewed plan after checking it against fresh inputs."""
    runtime = get_state(hass)
    lock = runtime.command_lock
    if lock.locked():
        connection.send_error(msg["id"], "busy", "Another battery request is in progress.")
        return
    async with lock:
        entries = [entry for entry in hass.config_entries.async_entries(DOMAIN)
                   if entry.state is ConfigEntryState.LOADED]
        if len(entries) != 1:
            connection.send_error(msg["id"], "unavailable", "LAHEMS2 is unavailable.")
            return
        entry = entries[0]
        if not live_mode_enabled(entry.data):
            connection.send_error(msg["id"], "shadow_mode", "Select Live Mode in Configure LAHEMS2 to submit a quarter.")
            return
        await async_restore_lease(hass, entry)
        script, request, reason = _reviewed_request(entry, msg)
        if not request:
            connection.send_error(msg["id"], "plan_changed", reason)
            return
        expires = timestamp(request["expires_at"])
        await async_save_lease(hass, entry, expires)
        # Settings, sensors or the clock can change during the write. No await between this check and the call.
        script, request, reason = _reviewed_request(entry, msg)
        if not request:
            await async_clear_lease(hass, entry)
            connection.send_error(msg["id"], "plan_changed", reason)
            return
        runtime.fleet_lease = expires
        try:
            async with asyncio.timeout(8):
                response = await hass.services.async_call(
                    "script", script.partition(".")[2], {"lahems2_request": request},
                    blocking=True, return_response=True, context=connection.context(msg),
                )
        except (HomeAssistantError, TimeoutError):
            connection.send_error(msg["id"], "unconfirmed", "The fleet controller response is unconfirmed. Check it before retrying.")
            return
        if isinstance(response, dict) and response.get("request_id") == request["request_id"]:
            if response.get("accepted") is True:
                connection.send_result(msg["id"], {"expires_at": request["expires_at"]})
                return
            if response.get("accepted") is False:
                await async_clear_lease(hass, entry)
                connection.send_error(msg["id"], "rejected", "The fleet controller rejected this quarter.")
                return
        connection.send_error(msg["id"], "unconfirmed", "The fleet controller did not acknowledge this request.")
