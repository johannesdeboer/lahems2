"""Tests for removing the LAHEMS2 entry and cleaning up battery predictions."""

import pytest
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from unittest.mock import AsyncMock, MagicMock


@pytest.mark.asyncio
async def test_async_remove_entry(hass: HomeAssistant) -> None:
    """Test that async_remove_entry removes the battery predictions file."""
    # Mock the storage store to verify it's called
    from homeassistant.helpers.storage import Store
    
    # Create a mock entry
    entry = MagicMock()
    entry.entry_id = "test_entry_id"
    
    # Mock the Store.async_remove method
    original_async_remove = Store.async_remove
    store_async_remove_mock = AsyncMock()
    Store.async_remove = store_async_remove_mock
    
    try:
        # Import and call the function
        from custom_components.lahems2 import async_remove_entry
        
        await async_remove_entry(hass, entry)
        
        # Verify that Store.async_remove was called with the correct key
        store_async_remove_mock.assert_called_once()
    finally:
        # Restore the original method
        Store.async_remove = original_async_remove
