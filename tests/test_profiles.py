"""Tests for battery profile loading."""

import pytest

from custom_components.lahems2.profiles import load_profiles, get_profile, get_battery_bindings


def test_load_profiles():
    """Test that profiles can be loaded."""
    profiles = load_profiles()
    assert isinstance(profiles, dict)


def test_get_profile():
    """Test getting a specific profile."""
    profile = get_profile("ecoflow")
    # Should return empty dict for non-existent profile
    assert isinstance(profile, dict)


def test_get_battery_bindings():
    """Test getting battery bindings."""
    bindings = get_battery_bindings("ecoflow", "Delta Pro")
    # Should return empty dict for non-existent profile
    assert isinstance(bindings, dict)


def test_profile_structure():
    """Test that profiles have the expected structure."""
    profiles = load_profiles()
    # Profiles should be a dictionary
    assert isinstance(profiles, dict)
    
    # Each profile should be a dictionary
    for profile_name, profile_data in profiles.items():
        assert isinstance(profile_data, dict)
