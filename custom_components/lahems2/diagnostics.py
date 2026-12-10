"""Diagnostics download: a redacted dump of the setup for bug reports and test fixtures."""

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant

from .battery_coordination import FLEET_MODES


class _RedactKeys(frozenset):
    """Exact keys, plus any key containing a secret word."""

    def __contains__(self, key):
        return super().__contains__(key) or (
            isinstance(key, str) and any(word in key.lower() for word in ("token", "password"))
        )


# Role status rows carry area names under previous_area/current_area.
TO_REDACT = _RedactKeys({
    "area", "previous_area", "current_area", "preferred_area", "name", "latitude", "longitude",
})


async def async_get_config_entry_diagnostics(hass: HomeAssistant, entry: ConfigEntry) -> dict:
    """Return the profile, the latest snapshot summary and a dry-run fleet test per mode."""
    coordinator = getattr(entry, "runtime_data", None)
    snapshot = fleet_test = None
    if coordinator is not None:
        snapshot = coordinator.snapshot_payload() if coordinator.data else None
        fleet_test = {mode: coordinator.fresh_fleet_test(mode) for mode in FLEET_MODES}
    return async_redact_data({
        "profile": dict(entry.options or entry.data),
        "snapshot": snapshot,
        "fleet_test": fleet_test,
    }, TO_REDACT)
