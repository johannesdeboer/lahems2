"""Tests for the meter review websocket command."""

from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock
from weakref import WeakValueDictionary

import pytest

from homeassistant.data_entry_flow import FlowResultType, UnknownFlow
from homeassistant.exceptions import Unauthorized

from custom_components.lahems2.meter_review import reviews, websocket_meter_review

# Undecorated coroutine: require_admin wraps async_response, which wraps the handler.
handler = websocket_meter_review.__wrapped__.__wrapped__


class Flow:
    """Weak-referenceable stand-in for an options flow."""

    def meter_review_snapshot(self):
        return {"ready": True}


def make_hass(step="meter_review", configured=None):
    options = Mock()
    options.async_get.return_value = {"step_id": step}
    options.async_configure = AsyncMock(return_value=configured)
    return SimpleNamespace(data={}, config_entries=SimpleNamespace(options=options))


def msg(**extra):
    return {"id": 7, "type": "lahems2/meter_review", "flow_id": "abc", **extra}


def test_reviews_is_one_weak_dict_per_hass():
    hass = SimpleNamespace(data={})
    store = reviews(hass)
    assert isinstance(store, WeakValueDictionary)
    assert reviews(hass) is store


def test_non_admin_is_rejected():
    connection = Mock()
    connection.user.is_admin = False
    with pytest.raises(Unauthorized):
        websocket_meter_review(make_hass(), connection, msg())


async def test_unknown_flow_is_closed():
    hass, connection = make_hass(), Mock()
    await handler(hass, connection, msg())
    hass.config_entries.options.async_get.assert_not_called()
    connection.send_error.assert_called_once_with(
        7, "review_closed", "Open Check readings from LAHEMS2 Configure."
    )


@pytest.mark.parametrize("step", ["other_step", None])
async def test_flow_past_review_step_is_closed(step):
    hass, connection, flow = make_hass(step), Mock(), Flow()
    reviews(hass)["abc"] = flow
    await handler(hass, connection, msg(action="save"))
    hass.config_entries.options.async_configure.assert_not_called()
    connection.send_error.assert_called_once_with(7, "review_closed", "Open Check readings from LAHEMS2 Configure.")


async def test_flow_gone_from_manager_is_closed():
    hass, connection, flow = make_hass(), Mock(), Flow()
    reviews(hass)["abc"] = flow
    hass.config_entries.options.async_get.side_effect = UnknownFlow
    await handler(hass, connection, msg())
    connection.send_error.assert_called_once_with(7, "review_closed", "Open Check readings from LAHEMS2 Configure.")


async def test_without_action_sends_snapshot():
    hass, connection, flow = make_hass(), Mock(), Flow()
    reviews(hass)["abc"] = flow
    await handler(hass, connection, msg())
    connection.send_result.assert_called_once_with(7, {"ready": True})
    hass.config_entries.options.async_configure.assert_not_called()


async def test_action_done_sends_empty_result():
    hass = make_hass(configured={"type": FlowResultType.EXTERNAL_STEP_DONE})
    connection, flow = Mock(), Flow()
    reviews(hass)["abc"] = flow
    await handler(hass, connection, msg(action="edit", override=True))
    hass.config_entries.options.async_configure.assert_awaited_once_with(
        "abc", {"action": "edit", "override": True}
    )
    connection.send_result.assert_called_once_with(7)
    connection.send_error.assert_not_called()


async def test_action_not_ready_asks_for_readings():
    hass = make_hass(configured={"type": FlowResultType.EXTERNAL_STEP})
    connection, flow = Mock(), Flow()
    reviews(hass)["abc"] = flow
    await handler(hass, connection, msg(action="save", override=False))
    connection.send_error.assert_called_once_with(
        7, "readings_required", "Some sensors have yet to report a fresh reading."
    )
    connection.send_result.assert_not_called()


async def test_flow_closed_during_configure():
    hass, connection, flow = make_hass(), Mock(), Flow()
    reviews(hass)["abc"] = flow
    hass.config_entries.options.async_configure.side_effect = UnknownFlow
    await handler(hass, connection, msg(action="modes", override=False))
    connection.send_error.assert_called_once_with(7, "review_closed", "Open Check readings from LAHEMS2 Configure.")
