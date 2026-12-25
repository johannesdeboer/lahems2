"""Battery brand profiles for LAHEMS2."""

import os
from pathlib import Path
from typing import Dict, Any

from .const import BATTERY_ROLES

def load_profiles() -> Dict[str, Any]:
    """Load battery brand profiles from YAML files."""
    profiles = {}
    
    # Get the directory where this file is located
    profile_dir = Path(__file__).parent / "profiles"
    
    # Check if the profiles directory exists
    if not profile_dir.exists():
        return profiles
    
    # Load each YAML file in the profiles directory
    for yaml_file in profile_dir.glob("*.yaml"):
        try:
            import yaml
            with open(yaml_file, 'r') as f:
                profile_data = yaml.safe_load(f)
                if profile_data:
                    # Use the filename (without .yaml) as the key
                    profile_key = yaml_file.stem
                    profiles[profile_key] = profile_data
        except Exception:
            # If there's an error loading a profile, skip it
            continue
    
    return profiles

def get_profile(profile_name: str) -> Dict[str, Any]:
    """Get a specific battery profile by name."""
    profiles = load_profiles()
    return profiles.get(profile_name, {})

def get_battery_bindings(profile_name: str, battery_type: str) -> Dict[str, Any]:
    """Get bindings for a specific battery type from a profile."""
    profile = get_profile(profile_name)
    if not profile:
        return {}
    
    # Look for battery-specific bindings
    batteries = profile.get("batteries", {})
    battery_info = batteries.get(battery_type, {})
    
    # Return the bindings for this battery type
    return battery_info.get("bindings", {})

def get_default_bindings(battery_type: str) -> Dict[str, Any]:
    """Get default bindings for a battery type."""
    # This would be implemented based on the battery type
    # For now, return empty dict as we're focusing on the structure
    return {}
