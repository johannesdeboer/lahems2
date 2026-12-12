"""Tests for meter review functionality."""

from unittest.mock import AsyncMock, Mock, patch

import pytest

from custom_components.lahems2.meter_review import websocket_meter_review


@pytest.mark.asyncio
async def test_websocket_meter_review_no_action(hass):
    """Test websocket meter review with no action."""
    # Setup
    mock_connection = Mock()
    mock_msg = {
        "id": 1,
        "type": "lahems2/meter_review",
        "flow_id": "test_flow_id"
    }
    
    # Mock the flow and options
    mock_flow = Mock()
    mock_flow.meter_review_snapshot.return_value = {"snapshot": "data"}
    
    with patch("custom_components.lahems2.meter_review.reviews") as mock_reviews:
        mock_reviews.return_value.get.return_value = mock_flow
        mock_options = hass.config_entries.options
        mock_options.async_get.return_value = {"step_id": "meter_review"}
        
        # Call the function
        await websocket_meter_review(hass, mock_connection, mock_msg)
        
        # Verify results
        mock_connection.send_result.assert_called_once_with(1, {"snapshot": "data"})


@pytest.mark.asyncio
async def test_websocket_meter_review_unknown_flow(hass):
    """Test websocket meter review with unknown flow."""
    # Setup
    mock_connection = Mock()
    mock_msg = {
        "id": 1,
        "type": "lahems2/meter_review",
        "flow_id": "test_flow_id"
    }
    
    # Mock the options to return a non-meter_review step
    mock_options = hass.config_entries.options
    mock_options.async_get.return_value = {"step_id": "other_step"}
    
    # Call the function
    await websocket_meter_review(hass, mock_connection, mock_msg)
    
    # Verify error was sent
    mock_connection.send_error.assert_called_once_with(
        1, 
        "review_closed", 
        "Open Check readings from LAHEMS2 Configure."
    )


@pytest.mark.asyncio
async def test_websocket_meter_review_invalid_step(hass):
    """Test websocket meter review with invalid step."""
    # Setup
    mock_connection = Mock()
    mock_msg = {
        "id": 1,
        "type": "lahems2/meter_review",
        "flow_id": "test_flow_id",
        "action": "save"
    }
    
    # Mock the flow and options
    mock_flow = Mock()
    
    with patch("custom_components.lahems2.meter_review.reviews") as mock_reviews:
        mock_reviews.return_value.get.return_value = mock_flow
        mock_options = hass.config_entries.options
        mock_options.async_get.return_value = {"step_id": "meter_review"}
        mock_options.async_configure = AsyncMock(return_value={"type": "form"})
        
        # Call the function
        await websocket_meter_review(hass, mock_connection, mock_msg)
        
        # Verify error was sent for invalid step
        mock_connection.send_error.assert_called_once_with(
            1,
            "readings_required",
            "Some sensors have yet to report a fresh reading."
        )


@pytest.mark.asyncio
async def test_websocket_meter_review_success(hass):
    """Test websocket meter review with successful action."""
    # Setup
    mock_connection = Mock()
    mock_msg = {
        "id": 1,
        "type": "lahems2/meter_review",
        "flow_id": "test_flow_id",
        "action": "save"
    }
    
    # Mock the flow and options
    mock_flow = Mock()
    
    with patch("custom_components.lahems2.meter_review.reviews") as mock_reviews:
        mock_reviews.return_value.get.return_value = mock_flow
        mock_options = hass.config_entries.options
        mock_options.async_get.return_value = {"step_id": "meter_review"}
        mock_options.async_configure = AsyncMock(return_value={"type": "external_step_done"})
        
        # Call the function
        await websocket_meter_review(hass, mock_connection, mock_msg)
        
        # Verify success result was sent
        mock_connection.send_result.assert_called_once_with(1)
