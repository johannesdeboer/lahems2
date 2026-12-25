"""Read-only per-battery readiness check and the record that gates Live control."""

from datetime import timedelta

from homeassistant.helpers import entity_registry as er

from .battery_control import COMMISSIONING, CONTROL, SELECT_DOMAINS, _bound_entity, fingerprint
from .const import BATTERIES, BATTERY_MAX_AGE, BINDINGS, SETTINGS
from .model import numeric_value

SIGNS = {"positive_charge", "positive_discharge"}


def _reading(hass, binding, now, name, maximum=None):
    entity_id = _bound_entity(hass, binding, {"sensor"})
    state = hass.states.get(entity_id) if entity_id else None
    value = numeric_value(state.state) if state else None
    if value is None or (maximum is not None and not 0 <= value <= maximum):
        return entity_id, None, f"{name} is missing or not a number."
    if not timedelta(0) <= now - state.last_reported < BATTERY_MAX_AGE:
        return entity_id, None, f"{name} has not reported recently."
    return entity_id, value, None


def assess(hass, profile, battery, now):
    """Return the readings seen and every reason this battery is not ready. Sends nothing."""
    bindings = battery.get(BINDINGS, {})
    power_id, power, power_reason = _reading(hass, bindings.get("battery_power"), now, "Measured power")
    _, soc, soc_reason = _reading(hass, bindings.get("battery_soc"), now, "State of charge", 100)
    reasons = [reason for reason in (power_reason, soc_reason) if reason]
    if battery.get("power_sign") not in SIGNS:
        reasons.append("Confirm the power sign in the battery settings.")
    if any((numeric_value(battery.get(key)) or 0) <= 0 for key in ("charge_limit", "discharge_limit")):
        reasons.append("Set charge and discharge limits above 0 W.")
    ev = _bound_entity(hass, profile.get(BINDINGS, {}).get("ev_power"), {"sensor"})
    if power_id and power_id == ev:
        reasons.append("This is the EV charger. V2G Liberty controls it, not LAHEMS2.")
    reasons.extend(_ownership(hass, profile, battery, power_id))
    return {"power_w": power, "soc_percent": soc, "reasons": reasons}


def _ownership(hass, profile, battery, power_id):
    config = battery.get(CONTROL, {})
    fleet = profile.get(SETTINGS, {}).get("fleet_dispatch")
    if not config.get("enabled"):
        return [] if fleet else ["Assign a mode controller or Fleet dispatch to this battery."]
    entity_id = _bound_entity(hass, config.get("entity"), SELECT_DOMAINS)
    if not entity_id:
        return ["The mode entity is missing or disabled."]
    others = [_bound_entity(hass, other.get(CONTROL, {}).get("entity"), SELECT_DOMAINS)
              for other in profile.get(BATTERIES, []) if other is not battery]
    if entity_id in others:
        return ["This mode entity is mapped to more than one battery."]
    if _bound_entity(hass, config.get("guard"), {"automation"}):
        return []
    registry = er.async_get(hass)
    control, power = registry.async_get(entity_id), registry.async_get(power_id) if power_id else None
    if entity_id.startswith("select.") and control and power and control.device_id and control.device_id == power.device_id:
        return []
    return ["The mode entity is not on this battery's device. Add the automation that owns it."]


def record(battery, assessment, now):
    """Return the battery with a fresh record of a passed check."""
    return {**battery, COMMISSIONING: {
        "fingerprint": fingerprint(battery), "checked_at": now.isoformat(),
        "power_w": assessment["power_w"], "soc_percent": assessment["soc_percent"],
    }}
