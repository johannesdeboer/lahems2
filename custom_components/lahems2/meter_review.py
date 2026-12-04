"""Serve live P1 readings to the Home Assistant options flow panel."""

from weakref import WeakValueDictionary

import probatio as vol

from homeassistant.components import websocket_api
from homeassistant.data_entry_flow import FlowResultType, UnknownFlow

PANEL_PATH = "lahems2-meter-check"


def reviews(hass):
    """Keep drafts scoped to the lifetime of their options flows."""
    return hass.data.setdefault("lahems2_meter_reviews", WeakValueDictionary())


@websocket_api.websocket_command({
    vol.Required("type"): "lahems2/meter_review",
    vol.Required("flow_id"): str,
    vol.Optional("action"): vol.In(("save", "edit", "modes")),
    vol.Optional("override", default=False): bool,
})
@websocket_api.require_admin
@websocket_api.async_response
async def websocket_meter_review(hass, connection, msg):
    """Read or advance an in-progress meter check."""
    flow_id = msg["flow_id"]
    options = hass.config_entries.options
    flow = reviews(hass).get(flow_id)
    try:
        current = options.async_get(flow_id) if flow else {}
        if current.get("step_id") != "meter_review":
            raise UnknownFlow
        if "action" not in msg:
            connection.send_result(msg["id"], flow.meter_review_snapshot())
            return
        result = await options.async_configure(flow_id, {
            "action": msg["action"], "override": msg["override"],
        })
    except UnknownFlow:
        connection.send_error(msg["id"], "review_closed", "Open Check readings from LAHEMS2 Configure.")
        return
    if result["type"] != FlowResultType.EXTERNAL_STEP_DONE:
        connection.send_error(msg["id"], "readings_required", "Some sensors have yet to report a fresh reading.")
        return
    connection.send_result(msg["id"])
