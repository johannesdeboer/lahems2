"""Panel URLs carry the manifest version so browsers drop stale panels."""

import json
from pathlib import Path

from homeassistant.components import frontend
from pytest_homeassistant.common import MockConfigEntry

from custom_components.lahems2 import _PANELS
from custom_components.lahems2.const import DOMAIN

MANIFEST = Path(__file__).parents[1] / "custom_components" / DOMAIN / "manifest.json"


async def test_panel_module_urls_carry_manifest_version(hass):
    """Every registered panel loads its module with ?v=<manifest version>."""
    version = json.loads(MANIFEST.read_text())["version"]
    entry = MockConfigEntry(domain=DOMAIN, data={})
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    panels = hass.data[frontend.DATA_PANELS]
    for path, *_ in _PANELS:
        assert panels[path].config["_panel_custom"]["module_url"].endswith(f"?v={version}")
