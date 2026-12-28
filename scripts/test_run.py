"""Run LAHEMS2 in a real, throwaway Home Assistant with made-up sensors, and look at the result.

  .venv/bin/python scripts/test_run.py [--out FOLDER]

Starts Home Assistant from requirements-test.txt, completes the setup wizard, opens the panels
on a desktop and a phone size, changes a reading and checks that the screen follows. Then it removes
the entry, runs the short setup (one battery and a price, no heating or grid meter) and opens the
panels again. Writes report.md,
screenshots and the Home Assistant log to FOLDER (default: the coordinator's job folder, else a
temporary folder). Exits with 1 when a check fails. Nothing here can reach a real device.

Install with `uv pip install -r requirements-browser.txt`, then run
`python -m playwright install chromium` or set CHROME to an installed Chrome.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PANELS = {"lahems2-overview": "lahems2-overview-panel", "lahems2-batteries": "lahems2-batteries-panel"}
SIZES = {"desktop": (1280, 900), "phone": (390, 844)}
# What the wizard gets per step. A step that isn't here is submitted empty.
ANSWERS = {
    "temperatures": {
        "indoor_temperature": "sensor.living_room_temperature",
        "outdoor_temperature": "sensor.outdoor_temperature",
        "temperature_max_age_minutes": 15,
    },
    "heat": {"thermostat": "climate.heat_pump"},
    "energy": {
        "grid_meter": "sensor.grid_power",
        "import_price": "sensor.electricity_price",
        "tariff_max_age_minutes": 60,
        "add_battery": True,
    },
    "battery": {
        "battery_soc": "sensor.battery_charge",
        "battery_power": "sensor.battery_power",
        "capacity": 5,
        "charge_limit": 2000,
        "discharge_limit": 2000,
        "reserve": 10,
        "power_sign": "positive_charge",
    },
}
# The short path: heating off on the first screen, a price and one battery, no grid meter.
SHORT_ANSWERS = {
    "area": {"heating": False},
    "energy": {"import_price": "sensor.electricity_price", "tariff_max_age_minutes": 60},
    "battery": ANSWERS["battery"],
}
CONFIG = """
homeassistant: {time_zone: Europe/Amsterdam, latitude: 52.0, longitude: 5.0, country: NL, currency: EUR}
http: {server_host: 127.0.0.1, server_port: PORT}
frontend:
config:
recorder:
history:
energy:
logger: {default: warning}
input_number:
  grid_w: {name: Made-up grid power, min: -10000, max: 10000, initial: 850}
input_boolean:
  heater: {name: Made-up heat pump}
climate:
  - platform: generic_thermostat
    name: Heat pump
    heater: input_boolean.heater
    target_sensor: sensor.living_room_temperature
    target_temp: 21
    initial_hvac_mode: heat
template:
  - sensor:
"""
SENSORS = (
    ("Grid power", "W", "power", "{{ states('input_number.grid_w') }}"),
    ("Battery power", "W", "power", "-200"),
    ("Battery charge", "%", "battery", "55"),
    ("Living room temperature", "°C", "temperature", "20.4"),
    ("Outdoor temperature", "°C", "temperature", "4.2"),
    ("Electricity price", "EUR/kWh", None, "0.24"),
)

# Text a user can see, also inside the panel's web components (inner_text stops at those).
VISIBLE_TEXT = """panel => {
  const found = [];
  const walk = node => {
    for (const child of node.childNodes) {
      if (child.nodeType === Node.TEXT_NODE) {
        const host = child.parentElement ?? child.getRootNode().host;
        if (child.textContent.trim() && host.checkVisibility()) found.push(child.textContent.trim());
      } else {
        if (child.shadowRoot) walk(child.shadowRoot);
        walk(child);
      }
    }
  };
  if (panel.shadowRoot) walk(panel.shadowRoot);
  walk(panel);
  return found.join("\\n");
}"""


def raw_keys(text: str) -> list[str]:
    """Internal names such as check_inputs that a user should never see."""
    return sorted(set(re.findall(r"(?<![\w.])[a-z]+(?:_[a-z0-9]+)+\b", text)))


def write_config(folder: Path, port: int) -> None:
    lines = [CONFIG.replace("PORT", str(port)).strip()]
    for name, unit, device_class, state in SENSORS:
        sensor = {"name": name, "unit_of_measurement": unit, "state_class": "measurement", "state": state}
        if device_class:
            sensor["device_class"] = device_class
        lines.append(f"      - {json.dumps(sensor, ensure_ascii=False)}")
    (folder / "configuration.yaml").write_text("\n".join(lines) + "\n", encoding="utf-8")
    (folder / "custom_components").mkdir()
    (folder / "custom_components" / "lahems2").symlink_to(ROOT / "custom_components" / "lahems2")


class Api:
    def __init__(self, base: str) -> None:
        self.base, self.client, self.tokens = base, f"{base}/", {}

    def call(self, path: str, data: dict | None = None, form: bool = False, method: str | None = None):
        headers = {"Content-Type": "application/x-www-form-urlencoded" if form else "application/json"}
        if self.tokens:
            headers["Authorization"] = f"Bearer {self.tokens['access_token']}"
        body = None
        if data is not None:
            body = (urllib.parse.urlencode(data) if form else json.dumps(data)).encode()
        try:
            request = urllib.request.Request(self.base + path, body, headers, method=method)
            with urllib.request.urlopen(request, timeout=20) as reply:
                return json.loads(reply.read() or "null")
        except urllib.error.HTTPError as err:
            raise RuntimeError(f"{path}: {err.code} {err.read().decode()[:400]}") from err

    def wait(self, process: subprocess.Popen, seconds: int = 90) -> None:
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            if process.poll() is not None:
                raise RuntimeError(f"Home Assistant stopped with code {process.returncode}, see home-assistant.log")
            try:
                self.call("/api/onboarding")
                return
            except OSError, RuntimeError:
                time.sleep(1)
        raise RuntimeError(f"Home Assistant did not answer within {seconds} seconds, see home-assistant.log")

    def onboard(self) -> None:
        user = {"client_id": self.client, "name": "Test", "username": "test", "password": "test", "language": "en"}
        code = self.call("/api/onboarding/users", user)["auth_code"]
        grant = {"grant_type": "authorization_code", "code": code, "client_id": self.client}
        self.tokens = self.call("/auth/token", grant, form=True)
        self.call("/api/onboarding/core_config", {})
        self.call("/api/onboarding/analytics", {})
        self.call("/api/onboarding/integration", {"client_id": self.client, "redirect_uri": self.client})

    def set_up(self, answers: dict = ANSWERS) -> list[str]:
        """Walk the wizard; returns each step with the fields it requires."""
        path = "/api/config/config_entries/flow"
        step, seen = self.call(path, {"handler": "lahems2"}), []
        while step["type"] == "form":
            if step.get("errors") or len(seen) > 20:
                raise RuntimeError(f"setup stuck at step {step['step_id']}: {step.get('errors')}")
            required = [f["name"] for f in step["data_schema"] if f.get("required") and "default" not in f]
            seen.append(step["step_id"] + (f" (requires {', '.join(required)})" if required else ""))
            step = self.call(f"{path}/{step['flow_id']}", answers.get(step["step_id"], {}))
        if step["type"] != "create_entry":
            raise RuntimeError(f"setup ended with {step['type']}: {step.get('reason')}")
        return seen


def look(api: Api, out: Path, check, run: str = "") -> None:
    """Open the panels like a user would; `run` names the short setup's checks and screenshots."""
    from playwright.sync_api import sync_playwright

    tokens = api.tokens | {
        "hassUrl": api.base, "clientId": api.client, "expires": (time.time() + api.tokens["expires_in"]) * 1000,
    }
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=os.environ.get("CHROME"))
        for size, (width, height) in SIZES.items():
            context = browser.new_context(viewport={"width": width, "height": height}, device_scale_factor=2)
            context.add_init_script(f"localStorage.setItem('hassTokens', {json.dumps(json.dumps(tokens))})")
            page, errors = context.new_page(), []
            page.on("pageerror", lambda err, errors=errors: errors.append(str(err)))

            def failure(label: str, err: Exception) -> str:
                path = out / f"{label}-{size}{run and f'-{run}'}-failure.png"
                reason = "; ".join([str(err).splitlines()[0], *errors])
                try:
                    page.screenshot(path=path, timeout=5000)
                except Exception as capture:  # noqa: BLE001 - preserve the original error
                    return f"{reason} (screenshot failed: {capture})"
                return f"{reason} (see {path.name})"

            for url, tag in PANELS.items():
                name = f"{url} on {size}{run and f' ({run})'}"
                errors.clear()
                try:
                    page.goto(f"{api.base}/{url}")
                    panel = page.locator(tag)
                    panel.wait_for(timeout=20000)
                except Exception as err:  # noqa: BLE001 - reported as a failed check
                    check(f"{name} opens", False, failure(url, err))
                    continue
                # Home Assistant asks to confirm the port this script chose.
                confirm = page.get_by_role("button", name="Confirm", exact=True)
                try:
                    confirm.click(timeout=3000)
                except Exception:  # noqa: BLE001 - already confirmed
                    pass
                page.wait_for_timeout(1500)
                text = panel.evaluate(VISIBLE_TEXT)
                page.screenshot(path=out / f"{url}-{size}{run and f'-{run}'}.png")
                check(f"{name} opens", bool(text) and not errors, "; ".join(errors) or ("" if text else "empty page"))
                check(f"{name} shows no internal names", not raw_keys(text), ", ".join(raw_keys(text)))
                if url == "lahems2-overview":
                    labels = {"ready": "Ready", "check_inputs": "Check inputs",
                              "unavailable": "Unavailable", "unknown": "Unknown"}
                    # Exercise each state without changing the HA sensor or its attributes.
                    rendered = panel.evaluate("""(panel, states) => {
                      const original = panel.sources;
                      try {
                        return states.map(state => {
                          panel.sources = {...original, data_status: {...original.data_status, state}};
                          panel.renderOverview();
                          return panel.attention.querySelector("p").textContent;
                        });
                      } finally {
                        panel.sources = original;
                        panel.renderOverview();
                      }
                    }""", list(labels))
                    for state, label in zip(labels, rendered, strict=True):
                        check(f"{name} labels {state}", label == labels[state], label)
                    translated, fallback = panel.evaluate("""panel => {
                      const entity = {...panel.sources.data_status, state: "check_inputs"};
                      const label = formatEntityState => panel.dataStatusLabel.call(
                        {_hass: {formatEntityState}}, entity
                      );
                      return [label(() => "Controleer invoer"), label(sensor => sensor.state)];
                    }""")
                    check(f"{name} uses the translated state", translated == "Controleer invoer", translated)
                    check(f"{name} handles a raw state", fallback == "Check inputs", fallback)
            if size == "desktop" and not run:
                errors.clear()
                try:
                    page.goto(f"{api.base}/lahems2-overview")
                    panel = page.locator(PANELS["lahems2-overview"])
                    panel.get_by_text("Importing 0.85 kW").wait_for(timeout=20000)
                    service = {"entity_id": "input_number.grid_w", "value": -1500}
                    api.call("/api/services/input_number/set_value", service)
                    panel.get_by_text("Exporting 1.5 kW").wait_for(timeout=10000)
                    check("the overview follows a changed grid reading", True)
                except Exception as err:  # noqa: BLE001 - reported as a failed check
                    check("the overview follows a changed grid reading", False, failure("grid-refresh", err))
            context.close()
        browser.close()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    parser.add_argument("--out", type=Path)
    out = parser.parse_args().out
    if not out:
        job = os.environ.get("PCOORD_JOB_DIR")
        out = Path(job) / "files" if job else Path(tempfile.mkdtemp(prefix="lahems2-test-run-"))
    out = out.resolve()
    out.mkdir(parents=True, exist_ok=True)
    results: list[tuple[str, bool, str]] = []

    def check(name: str, passed: bool, detail: str = "") -> None:
        results.append((name, passed, detail))
        print(("ok    " if passed else "FAIL  ") + name + (f": {detail}" if detail else ""), flush=True)

    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    log = out / "home-assistant.log"
    with tempfile.TemporaryDirectory(prefix="lahems2-ha-") as folder, log.open("w", encoding="utf-8") as stream:
        write_config(Path(folder), port)
        command = [sys.executable, "-m", "homeassistant", "-c", folder, "--skip-pip"]
        process = subprocess.Popen(command, stdout=stream, stderr=subprocess.STDOUT)
        try:
            api = Api(f"http://127.0.0.1:{port}")
            api.wait(process)
            check("Home Assistant starts with LAHEMS2", True)
            api.onboard()
            steps = api.set_up()
            check("setup completes", True, f"{len(steps)} steps: " + " → ".join(steps))
            entries = api.call("/api/config/config_entries/entry?domain=lahems2")
            state = entries[0]["state"] if entries else "missing"
            check("LAHEMS2 is loaded", state == "loaded", state)
            look(api, out, check)

            api.call(f"/api/config/config_entries/entry/{entries[0]['entry_id']}", method="DELETE")
            steps = api.set_up(SHORT_ANSWERS)
            check("short setup completes in fewer than six steps", len(steps) < 6,
                  f"{len(steps)} steps: " + " → ".join(steps))
            entries = api.call("/api/config/config_entries/entry?domain=lahems2")
            state = entries[0]["state"] if entries else "missing"
            check("LAHEMS2 is loaded after the short setup", state == "loaded", state)
            look(api, out, check, "short")
        except Exception as err:  # noqa: BLE001 - every failure belongs in the report
            check("the run finishes", False, f"{type(err).__name__}: {err}")
        finally:
            process.terminate()
            try:
                process.wait(timeout=30)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()
    log_text = log.read_text(encoding="utf-8", errors="replace")
    lines = log_text.splitlines()
    problems = [line for line in lines if " ERROR " in line and "lahems2" in line]
    check("no LAHEMS2 errors in the Home Assistant log", not problems, " / ".join(problems[:3]))
    # HA often reports "Unknown error" with the missing import at the end of the traceback.
    websocket_errors = []
    for record in re.split(r"(?m)^(?=\d{4}-\d{2}-\d{2} )", log_text):
        header, _, trace = record.partition("\n")
        if " ERROR " in header and "[homeassistant.components.websocket_api" in header:
            cause = trace.strip().splitlines()[-1] if trace.strip() else header
            websocket_errors.append(cause)
    check("no Home Assistant websocket errors", not websocket_errors, " / ".join(websocket_errors[:3]))
    failed = [result for result in results if not result[1]]
    report = [f"# Test run: {len(results) - len(failed)} of {len(results)} checks passed", ""]
    report += [f"- {'ok' if ok else '**FAIL**'}: {name}" + (f" ({detail})" if detail else "")
               for name, ok, detail in results]
    (out / "report.md").write_text("\n".join(report) + "\n", encoding="utf-8")
    print(f"\n{report[0][2:]}. Report and screenshots: {out}")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
