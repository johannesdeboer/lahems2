"""Tests for LAHEMS2 config flow."""

from unittest.mock import AsyncMock, patch

import pytest
from homeassistant import config_entries
from homeassistant.const import (
    CONF_API_KEY,
    CONF_HOST,
    CONF_NAME,
    CONF_PORT,
    CONF_SSL,
)
from homeassistant.data_entry_flow import FlowResultType

from custom_components.lahems2.config_flow import Lahems2ConfigFlow
from custom_components.lahems2.const import DOMAIN


@pytest.fixture(autouse=True)
def mock_api_client():
    """Mock the API client."""
    with patch("custom_components.lahems2.api.Lahems2ApiClient") as mock_client:
        yield mock_client


@pytest.fixture(autouse=True)
def mock_device_info():
    """Mock device info response."""
    with patch(
        "custom_components.lahems2.api.Lahems2ApiClient.async_get_device_info"
    ) as mock_info:
        mock_info.return_value = {"device_id": "test-device"}
        yield mock_info


async def test_config_flow_user_step_initial():
    """Test the initial user step."""
    flow = Lahems2ConfigFlow()
    result = await flow.async_step_user()
    
    assert result["type"] == FlowResultType.FORM
    assert result["step_id"] == "user"
    assert "data_schema" in result


async def test_config_flow_user_step_valid_data():
    """Test user step with valid data."""
    flow = Lahems2ConfigFlow()
    
    # Mock the API client and device info
    with patch("custom_components.lahems2.api.Lahems2ApiClient") as mock_client, \
         patch(
            "custom_components.lahems2.api.Lahems2ApiClient.async_get_device_info"
        ) as mock_info:
        
        mock_client_instance = AsyncMock()
        mock_client.return_value = mock_client_instance
        mock_info.return_value = {"device_id": "test-device"}
        
        user_input = {
            CONF_NAME: "Test Device",
            CONF_HOST: "192.168.1.100",
            CONF_PORT: 80,
            CONF_SSL: False,
            CONF_API_KEY: "test-api-key",
        }
        
        result = await flow.async_step_user(user_input)
        
        assert result["type"] == FlowResultType.CREATE_ENTRY
        assert result["title"] == "Test Device"
        assert result["data"][CONF_NAME] == "Test Device"
        assert result["data"][CONF_HOST] == "192.168.1.100"
        assert result["data"][CONF_PORT] == 80
        assert result["data"][CONF_SSL] is False
        assert result["data"][CONF_API_KEY] == "test-api-key"


async def test_config_flow_user_step_missing_name():
    """Test user step with missing name."""
    flow = Lahems2ConfigFlow()
    
    user_input = {
        CONF_NAME: "",
        CONF_HOST: "192.168.1.100",
        CONF_PORT: 80,
        CONF_SSL: False,
        CONF_API_KEY: "test-api-key",
    }
    
    result = await flow.async_step_user(user_input)
    
    assert result["type"] == FlowResultType.FORM
    assert result["step_id"] == "user"
    assert result["errors"]["base"] == "name_required"


async def test_config_flow_user_step_missing_host():
    """Test user step with missing host."""
    flow = Lahems2ConfigFlow()
    
    user_input = {
        CONF_NAME: "Test Device",
        CONF_HOST: "",
        CONF_PORT: 80,
        CONF_SSL: False,
        CONF_API_KEY: "test-api-key",
    }
    
    result = await flow.async_step_user(user_input)
    
    assert result["type"] == FlowResultType.FORM
    assert result["step_id"] == "user"
    assert result["errors"]["base"] == "host_required"


async def test_config_flow_user_step_missing_api_key():
    """Test user step with missing API key."""
    flow = Lahems2ConfigFlow()
    
    user_input = {
        CONF_NAME: "Test Device",
        CONF_HOST: "192.168.1.100",
        CONF_PORT: 80,
        CONF_SSL: False,
        CONF_API_KEY: "",
    }
    
    result = await flow.async_step_user(user_input)
    
    assert result["type"] == FlowResultType.FORM
    assert result["step_id"] == "user"
    assert result["errors"]["base"] == "api_key_required"


async def test_config_flow_user_step_connection_failed():
    """Test user step when connection fails."""
    flow = Lahems2ConfigFlow()
    
    with patch("custom_components.lahems2.api.Lahems2ApiClient") as mock_client, \
         patch(
            "custom_components.lahems2.api.Lahems2ApiClient.async_get_device_info"
        ) as mock_info:
        
        mock_client_instance = AsyncMock()
        mock_client.return_value = mock_client_instance
        mock_info.side_effect = Exception("Connection failed")
        
        user_input = {
            CONF_NAME: "Test Device",
            CONF_HOST: "192.168.1.100",
            CONF_PORT: 80,
            CONF_SSL: False,
            CONF_API_KEY: "test-api-key",
        }
        
        result = await flow.async_step_user(user_input)
        
        assert result["type"] == FlowResultType.FORM
        assert result["step_id"] == "user"
        assert result["errors"]["base"] == "connection_failed"


async def test_config_flow_import():
    """Test import step."""
    flow = Lahems2ConfigFlow()
    
    # Mock the API client and device info
    with patch("custom_components.lahems2.api.Lahems2ApiClient") as mock_client, \
         patch(
            "custom_components.lahems2.api.Lahems2ApiClient.async_get_device_info"
        ) as mock_info:
        
        mock_client_instance = AsyncMock()
        mock_client.return_value = mock_client_instance
        mock_info.return_value = {"device_id": "test-device"}
        
        import_config = {
            CONF_NAME: "Test Device",
            CONF_HOST: "192.168.1.100",
            CONF_PORT: 80,
            CONF_SSL: False,
            CONF_API_KEY: "test-api-key",
        }
        
        result = await flow.async_step_import(import_config)
        
        assert result["type"] == FlowResultType.CREATE_ENTRY
        assert result["title"] == "Test Device"


async def test_config_flow_unique_id_already_exists():
    """Test config flow when unique ID already exists."""
    flow = Lahems2ConfigFlow()
    
    with patch.object(flow, "async_set_unique_id") as mock_set_unique_id, \
         patch.object(flow, "_abort_if_unique_id_configured") as mock_abort:
        
        mock_abort.return_value = True
        
        user_input = {
            CONF_NAME: "Test Device",
            CONF_HOST: "192.168.1.100",
            CONF_PORT: 80,
            CONF_SSL: False,
            CONF_API_KEY: "test-api-key",
        }
        
        result = await flow.async_step_user(user_input)
        
        assert result["type"] == FlowResultType.ABORT
        assert result["reason"] == "already_configured"
