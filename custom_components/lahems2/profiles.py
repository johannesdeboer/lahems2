"""Read-only battery sensor hints for registered devices."""

import logging
from pathlib import Path

import voluptuous as vol
import yaml

from .const import BATTERY_ROLES

_LOGGER = logging.getLogger(__name__)
_DIRECTORY = Path(__file__).with_name("profiles")
_UNITS = {"battery_power": "W", "battery_soc": "%"}
_TEXT = vol.All(str, vol.Strip, vol.Length(min=1))
_SCHEMA = vol.Schema(
    {
        "manufacturer": _TEXT,
        "platform": _TEXT,
        "models": vol.All([_TEXT], vol.Length(min=1), vol.Unique()),
        "roles": [{
            "role": vol.In(_UNITS),
            "unit": _TEXT,
            "unique_id_suffix": _TEXT,
        }],
    },
    required=True,
)


def validate_profile(data):
    """Require one distinct sensor per required battery reading."""
    profile = _SCHEMA(data)
    roles = {}
    suffixes = set()
    for hint in profile["roles"]:
        key = hint["role"]
        if key in roles:
            raise vol.Invalid(f"Duplicate role {key}")
        if hint["unit"] != _UNITS[key]:
            raise vol.Invalid(f"Invalid unit for {key}")
        suffix = hint["unique_id_suffix"]
        if suffix in suffixes:
            raise vol.Invalid("Duplicate sensor suffix")
        suffixes.add(suffix)
        roles[key] = hint
    for key, role in BATTERY_ROLES.items():
        if role.required and key not in roles:
            raise vol.Invalid(f"Missing role {key}")
    profile["roles"] = roles
    return profile


def load_profiles(directory=_DIRECTORY):
    """Build an index in an executor. Leave ambiguous devices to manual setup."""
    profiles = {}
    for path in sorted(directory.glob("*.yaml")):
        try:
            profile = validate_profile(yaml.safe_load(path.read_text(encoding="utf-8")))
        except (OSError, UnicodeError, yaml.YAMLError, vol.Invalid) as err:
            _LOGGER.warning("Skipping battery profile %s: %s", path.name, err)
            continue
        for model in profile["models"]:
            key = (profile["platform"], profile["manufacturer"], model)
            if key in profiles:
                _LOGGER.warning("Ambiguous battery profile for %s", key)
                profiles[key] = {}
            else:
                profiles[key] = profile["roles"]
    return profiles
