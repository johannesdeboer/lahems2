"""Run the battery panel regression tests with Node.js when available."""

from pathlib import Path
from shutil import which
from subprocess import run

import pytest


def test_battery_panel():
    node = which("node")
    if node is None:
        pytest.skip("Node.js is required for battery panel tests")
    run([node, "--test", str(Path(__file__).with_suffix(".js"))], check=True)
