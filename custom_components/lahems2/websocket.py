"""Stream the read-only snapshot details used by LAHEMS2 panels."""

import probatio as vol

from homeassistant.auth.permissions.const import POLICY_READ
from homeassistant.components import websocket_api
from homeassistant.core import callback
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.dispatcher import async_dispatcher_connect

from .const import DOMAIN

SIGNAL_SNAPSHOT = "lahems2_snapshot"


@websocket_api.websocket_command({vol.Required("type"): "lahems2/subscribe_snapshot"})
@websocket_api.async_response
async def websocket_subscribe_snapshot(hass, connection, msg):
    """Send current details and subsequent snapshots until unsubscribed."""
    msg_id = msg["id"]
    registry = er.async_get(hass)

    @callback
    def send_snapshot(entry_id, payload):
        readable = {}
        for view, details in (payload or {}).items():
            entity_id = registry.async_get_entity_id("sensor", DOMAIN, f"{entry_id}_{view}")
            if entity_id and connection.user.permissions.check_entity(entity_id, POLICY_READ):
                readable[view] = details
        connection.send_event(msg_id, readable)

    connection.subscriptions[msg_id] = async_dispatcher_connect(hass, SIGNAL_SNAPSHOT, send_snapshot)
    connection.send_result(msg_id)
    for entry in hass.config_entries.async_loaded_entries(DOMAIN):
        send_snapshot(entry.entry_id, entry.runtime_data.snapshot_payload())
