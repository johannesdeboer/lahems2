"""Live control needs a recorded, matching readiness check per battery on both command paths."""

from copy import deepcopy
from datetime import timedelta
from unittest.mock import patch

import pytest
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import device_registry as dr, entity_registry as er
from homeassistant.util.dt import utcnow
from pytest_homeassistant.common import MockConfigEntry

from custom_components.lahems2.battery_control import (
    COMMISSIONING, CONTROL, NOT_COMMISSIONED, battery_controls, commissioned,
)
from custom_components.lahems2.commissioning import assess, record
from custom_components.lahems2.const import BATTERIES, BINDINGS, DOMAIN, LIVE, OPERATING_MODE, SETTINGS, SHADOW
from custom_components.lahems2.fleet_dispatch import FLEET, fleet_offers
from custom_components.lahems2.inputs import Inputs

POWER, SOC, SELECT = "sensor.battery_power", "sensor.battery_soc", "select.battery_mode"


@pytest.fixture
def battery(hass):
    """One battery whose power, SoC and mode select share a registered device."""
    vendor = MockConfigEntry(domain="battery_vendor")
    vendor.add_to_hass(hass)
    device = dr.async_get(hass).async_get_or_create(config_entry_id=vendor.entry_id, identifiers={("battery_vendor", "a")})
    registry = er.async_get(hass)
    for entity_id in (POWER, SOC, SELECT):
        domain, _, object_id = entity_id.partition(".")
        registry.async_get_or_create(domain, "battery_vendor", object_id, suggested_object_id=object_id,
                                     config_entry=vendor, device_id=device.id)
    hass.states.async_set(POWER, "-250")
    hass.states.async_set(SOC, "55")
    hass.states.async_set(SELECT, "idle", {"options": ["idle", "charge"]})
    inputs = Inputs(hass)
    return {
        BINDINGS: {"battery_power": inputs.bind(POWER), "battery_soc": inputs.bind(SOC)},
        "power_sign": "positive_charge", "charge_limit": 800, "discharge_limit": 800,
        CONTROL: {"enabled": True, "entity": inputs.bind(SELECT), "modes": {"pause": "idle", "max_buy": "charge"}},
    }


def reasons(hass, battery, profile=None, now=None):
    profile = profile or {BATTERIES: [battery]}
    return assess(hass, profile, battery, now or utcnow())["reasons"]


async def test_ready_battery_has_no_reasons_and_reports_readings(hass, battery):
    check = assess(hass, {BATTERIES: [battery]}, battery, utcnow())
    assert check == {"power_w": -250, "soc_percent": 55, "reasons": []}


@pytest.mark.parametrize(("entity_id", "value"), [
    (POWER, None), (POWER, "unavailable"), (SOC, None), (SOC, "unknown"), (SOC, "150"),
])
async def test_missing_or_invalid_power_and_soc_fail(hass, battery, entity_id, value):
    if value is None:
        hass.states.async_remove(entity_id)
    else:
        hass.states.async_set(entity_id, value)
    assert len(reasons(hass, battery)) == 1


async def test_stale_power_and_soc_fail(hass, battery):
    later = utcnow() + timedelta(minutes=3)
    assert reasons(hass, battery, now=later) == [
        "Measured power has not reported recently.", "State of charge has not reported recently.",
    ]


@pytest.mark.parametrize("change", [
    {"power_sign": None}, {"charge_limit": 0}, {"discharge_limit": None},
])
async def test_sign_and_limits_must_be_set(hass, battery, change):
    battery.update(change)
    assert len(reasons(hass, battery)) == 1


async def test_controller_ownership(hass, battery):
    # A select on another device needs the automation that owns it.
    hass.states.async_set("select.elsewhere", "idle", {"options": ["idle"]})
    battery[CONTROL]["entity"] = {"entity_id": "select.elsewhere"}
    assert reasons(hass, battery) == ["The mode entity is not on this battery's device. Add the automation that owns it."]
    hass.states.async_set("automation.battery_owner", "on")
    battery[CONTROL]["guard"] = {"entity_id": "automation.battery_owner"}
    assert reasons(hass, battery) == []

    other = deepcopy(battery)
    assert "This mode entity is mapped to more than one battery." in reasons(hass, battery, {BATTERIES: [battery, other]})

    battery[CONTROL] = {}
    assert reasons(hass, battery) == ["Assign a mode controller or Fleet dispatch to this battery."]
    assert reasons(hass, battery, {BATTERIES: [battery], SETTINGS: {FLEET: {"script": {}}}}) == []


async def test_ev_charger_is_never_commissioned(hass, battery):
    profile = {BATTERIES: [battery], BINDINGS: {"ev_power": battery[BINDINGS]["battery_power"]}}
    assert "This is the EV charger. V2G Liberty controls it, not LAHEMS2." in reasons(hass, battery, profile)


@pytest.mark.parametrize("remap", [
    lambda battery: battery[BINDINGS].update(battery_soc={"entity_id": "sensor.other_soc"}),
    lambda battery: battery[CONTROL]["modes"].update(pause="charge"),
    lambda battery: battery.update(power_sign="positive_discharge"),
    lambda battery: battery.update(charge_limit=5000),
])
async def test_any_remapping_voids_the_record(hass, battery, remap):
    saved = record(battery, assess(hass, {BATTERIES: [battery]}, battery, utcnow()), utcnow())
    assert commissioned(saved) and not commissioned(battery)
    remap(saved)
    assert not commissioned(saved)
    assert battery_controls(hass, [saved])[0]["reason"] == NOT_COMMISSIONED


async def _confirm_live(hass, entry):
    manager = hass.config_entries.options
    result = await manager.async_init(entry.entry_id)
    result = await manager.async_configure(result["flow_id"], {"next_step_id": "operating_mode"})
    result = await manager.async_configure(result["flow_id"], {OPERATING_MODE: LIVE})
    assert result["step_id"] == "live_mode_confirm"
    return await manager.async_configure(result["flow_id"], {"confirm": True})


async def test_commissioning_gates_manual_mode_and_survives_restart(hass, hass_ws_client, battery):
    calls = []

    async def select_option(call):
        calls.append(call.data["option"])
        hass.states.async_set(SELECT, call.data["option"], {"options": ["idle", "charge"]})

    hass.services.async_register("select", "select_option", select_option)
    entry = MockConfigEntry(domain=DOMAIN, version=2, data={
        BATTERIES: [battery], SETTINGS: {OPERATING_MODE: SHADOW},
        BINDINGS: {"grid_meter": {"entity_id": "sensor.grid_power"}},  # Live Mode needs a grid meter (T-038).
    })
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    # Stale telemetry: confirming keeps Shadow Mode and records nothing.
    with patch("custom_components.lahems2.config_flow.utcnow", return_value=utcnow() + timedelta(minutes=3)):
        result = await _confirm_live(hass, entry)
    assert result["type"] == FlowResultType.FORM and result["errors"] == {"base": "battery_not_ready"}
    assert "has not reported recently" in result["description_placeholders"]["readiness"]
    assert entry.data[SETTINGS][OPERATING_MODE] == SHADOW and COMMISSIONING not in entry.data[BATTERIES][0]

    result = await _confirm_live(hass, entry)
    assert result["type"] == FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    assert entry.data[SETTINGS][OPERATING_MODE] == LIVE
    assert entry.data[BATTERIES][0][COMMISSIONING]["power_w"] == -250
    assert calls == []

    await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert commissioned(entry.data[BATTERIES][0])
    client = await hass_ws_client(hass)
    command = {"type": "lahems2/battery_mode", "battery": battery_controls(hass, [battery])[0]["id"], "mode": "max_buy"}
    await client.send_json({**command, "id": 1})
    assert (await client.receive_json())["result"]["reported"] is True
    assert calls == ["charge"]

    # Remapping after commissioning blocks the command before the service call.
    remapped = deepcopy(dict(entry.data))
    remapped[BATTERIES][0]["discharge_limit"] = 2000
    hass.config_entries.async_update_entry(entry, data=remapped)
    await client.send_json({**command, "id": 2, "mode": "pause"})
    response = await client.receive_json()
    assert response["error"] == {"code": "mode_unavailable", "message": NOT_COMMISSIONED}
    assert calls == ["charge"]


async def test_fleet_offers_need_every_battery_commissioned(hass, battery):
    profile = {BATTERIES: [battery], SETTINGS: {OPERATING_MODE: LIVE, FLEET: {"script": {"entity_id": "script.fleet"}}}}
    snapshot = {"energy": {"batteries": [], "phase_measurements": {}}}
    previews = {"zero_grid": {"status": "Hold", "reason": "preview hold"}}
    with patch("custom_components.lahems2.fleet_dispatch._bound_entity", return_value=None):
        reason = fleet_offers(hass, profile, snapshot, previews, utcnow())[1]["zero_grid"]["reason"]
        assert reason == f"{NOT_COMMISSIONED}. Every battery needs one."
        profile[BATTERIES] = [record(battery, assess(hass, profile, battery, utcnow()), utcnow())]
        assert fleet_offers(hass, profile, snapshot, previews, utcnow())[1]["zero_grid"]["reason"] != reason
        # The read-only rehearsal still runs without a record.
        profile[BATTERIES] = [battery]
        assert fleet_offers(hass, profile, snapshot, previews, utcnow(), rehearsal=True)[1]["zero_grid"]["reason"] != reason
