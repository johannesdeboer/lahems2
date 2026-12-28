"""Tests for battery profile loading."""

from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
import voluptuous as vol
import yaml

from custom_components.lahems2.profiles import _DIRECTORY, load_profiles, validate_profile
from custom_components.lahems2.sources import Sources


def test_catalogue():
    """Only documented combinations return measurement hints."""
    profiles = load_profiles()
    eco = profiles["ecoflow_cloud", "EcoFlow", "Stream PRO"]
    sessy = profiles["sessy", "Sessy", "Sessy Battery"]
    for hints in (eco, sessy):
        assert set(hints) == {"battery_power", "battery_soc"}
        assert hints["battery_power"]["unit"] == "W"
        assert hints["battery_soc"]["unit"] == "%"
    assert eco["battery_power"]["unique_id_suffix"] == "-powGetBpCms"
    assert eco["battery_soc"]["unique_id_suffix"] == "-soc"
    assert sessy["battery_power"]["unique_id_suffix"] == "-sensor-power"
    assert sessy["battery_soc"]["unique_id_suffix"] == "-sensor-stateofcharge"
    assert not profiles.get(("sessy", "Sessy", "Unknown"))
    assert not profiles.get(("other", "Sessy", "Sessy Battery"))


@pytest.mark.parametrize("index,unit", [(0, "Wh"), (1, "W")])
def test_bad_unit(index, unit):
    data = yaml.safe_load((_DIRECTORY / "sessy.yaml").read_text())
    data["roles"][index]["unit"] = unit
    with pytest.raises(vol.Invalid, match="Invalid unit"):
        validate_profile(data)


def test_invalid_roles():
    data = yaml.safe_load((_DIRECTORY / "sessy.yaml").read_text())
    data["roles"].append(data["roles"][0])
    with pytest.raises(vol.Invalid, match="Duplicate role"):
        validate_profile(data)
    data["roles"] = data["roles"][:1]
    with pytest.raises(vol.Invalid, match="Missing role"):
        validate_profile(data)


def test_invalid_and_ambiguous_files(tmp_path, caplog):
    content = (_DIRECTORY / "sessy.yaml").read_text()
    (tmp_path / "unsafe.yaml").write_text(content + "control: true\n")
    (tmp_path / "broken.yaml").write_text("[")
    assert load_profiles(tmp_path) == {}
    assert "unsafe.yaml" in caplog.text
    assert "broken.yaml" in caplog.text
    for name in ("first.yaml", "second.yaml"):
        (tmp_path / name).write_text(content)
    assert not load_profiles(tmp_path)["sessy", "Sessy", "Sessy Battery"]


async def test_executor():
    executor = AsyncMock(return_value={})
    sources = Sources(SimpleNamespace(hass=SimpleNamespace(async_add_executor_job=executor)), {})
    assert await sources.async_load_battery_profiles() == {}
    executor.assert_awaited_once_with(load_profiles)
