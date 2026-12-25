"""LAHEMS2 Shadow Mode integration."""

from pathlib import Path

import homeassistant.helpers.config_validation as cv
from homeassistant.components import frontend, panel_custom, websocket_api
from homeassistant.components.http import StaticPathConfig
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.helpers.typing import ConfigType
from homeassistant.loader import async_get_integration

from .battery_control import websocket_battery_mode
from .battery_recorder import battery_predictions_store_key
from .const import DOMAIN, HIDE_LEGACY_DASHBOARDS, LOVELACE_DASHBOARD_PATH, SETTINGS
from .coordinator import Lahems2ConfigEntry, SnapshotCoordinator
from .fleet_dispatch import websocket_fleet_dispatch
from .fleet_test import PANEL_PATH as FLEET_TEST_PATH, websocket_fleet_test
from .meter_review import PANEL_PATH, websocket_meter_review
from .websocket import SIGNAL_SNAPSHOT, websocket_subscribe_snapshot

_PLATFORMS = (Platform.SENSOR,)
_PANELS = (
    ("lahems2-overview", "lahems2-overview-panel", "LAHEMS2",
     "mdi:home-lightning-bolt-outline", "dashboard.js"),
    ("lahems2-batteries", "lahems2-batteries-panel", "Home batteries",
     "mdi:battery-high", "battery-panel.js"),
    (PANEL_PATH, "lahems2-meter-check-panel", None, None, "meter-panel.js"),
    (FLEET_TEST_PATH, "lahems2-fleet-test-panel", None, None, "fleet-test-panel.js"),
)
_ASSETS = "/lahems2-assets"
_DASHBOARD_ASSETS = ("lovelace.js", "lahems2-dashboard.yaml")

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)


async def async_setup(hass: HomeAssistant, _config: ConfigType) -> bool:
    """Serve the bundled frontend module once per Home Assistant process."""
    await hass.http.async_register_static_paths([
        StaticPathConfig(f"{_ASSETS}/{filename}", str(Path(__file__).parent / filename), False)
        for filename in (*_DASHBOARD_ASSETS, *(panel[-1] for panel in _PANELS))
    ])
    websocket_api.async_register_command(hass, websocket_meter_review)
    websocket_api.async_register_command(hass, websocket_battery_mode)
    websocket_api.async_register_command(hass, websocket_fleet_dispatch)
    websocket_api.async_register_command(hass, websocket_fleet_test)
    websocket_api.async_register_command(hass, websocket_subscribe_snapshot)
    
    # Load profiles early to make them available for setup
    from .profiles import load_profiles
    hass.data["lahems2_profiles"] = load_profiles()
    
    return True


async def async_migrate_entry(hass: HomeAssistant, entry: Lahems2ConfigEntry) -> bool:
    """Move the profile that version 1 options flows saved in options into data."""
    if entry.version > 2:
        return False
    if entry.version == 1:
        hass.config_entries.async_update_entry(
            entry, data=dict(entry.options or entry.data), options={}, version=2
        )
    return True


async def async_setup_entry(hass: HomeAssistant, entry: Lahems2ConfigEntry) -> bool:
    """Set up read-only entities and register the dashboard in the sidebar."""
    coordinator = SnapshotCoordinator(hass, entry)
    entry.runtime_data = coordinator
    await coordinator.battery_recorder.async_load()
    coordinator.start()
    await hass.config_entries.async_forward_entry_setups(entry, _PLATFORMS)
    profile = entry.data
    hide_legacy = (profile.get(SETTINGS, {}).get(HIDE_LEGACY_DASHBOARDS, False)
                   and frontend.async_panel_exists(hass, LOVELACE_DASHBOARD_PATH))
    version = (await async_get_integration(hass, DOMAIN)).version
    for path, component, title, icon, filename in _PANELS:
        await panel_custom.async_register_panel(
            hass,
            frontend_url_path=path,
            webcomponent_name=component,
            sidebar_title=None if hide_legacy else title,
            sidebar_icon=None if hide_legacy else icon,
            module_url=f"{_ASSETS}/{filename}?v={version}",
            require_admin=path in {PANEL_PATH, FLEET_TEST_PATH},
        )
    return True


async def async_unload_entry(hass: HomeAssistant, entry: Lahems2ConfigEntry) -> bool:
    """Unload the read-only sensors and remove the sidebar panel."""
    if not await hass.config_entries.async_unload_platforms(entry, _PLATFORMS):
        return False
    async_dispatcher_send(hass, SIGNAL_SNAPSHOT, entry.entry_id, None)
    for path, _, _, _, _ in _PANELS:
        frontend.async_remove_panel(hass, path)
    return True


async def async_remove_entry(hass: HomeAssistant, entry: Lahems2ConfigEntry) -> None:
    """Remove the battery predictions file when LAHEMS2 is removed."""
    from homeassistant.helpers.storage import Store
    
    store = Store(hass, 1, battery_predictions_store_key(entry.entry_id))
    await store.async_remove()
