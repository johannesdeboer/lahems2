# LAHEMS2 context pack

Per-area notes for agents with small context windows. Each `## ` section is
self-contained; task files name the sections they need in `context: [...]`, and
`python scripts/tasks.py pack T-0xx` pastes exactly those sections. Keep each
section under about 25 lines, and update it in the same PR when the code changes.
Paths are relative to `custom_components/lahems2/` unless they start with a
top-level folder.

## Commands

- Install: `uv venv -p 3.14 .venv && . .venv/bin/activate && uv pip install -r requirements-test.txt`
- All tests: `python -c "import homeassistant; import pytest; raise SystemExit(pytest.main())"`
  (`import homeassistant` first is required; plain `pytest` fails on an httpx alias).
- One file or test: append args, e.g. `... pytest.main(['tests/test_model.py', '-q'])`.
- Coverage: `... pytest.main(['--cov=custom_components', '--cov-report=term-missing'])`
  (`pytest-cov` is in `requirements-test.txt`). Use the directory: a dotted module such
  as `--cov=custom_components.lahems2` imports the integration before the HA test
  plugin starts and crashes in `dbus_fast`.
- Browser run from a clean checkout (Python 3.14 and a C++ compiler for the Assist packages):

  ```bash
  uv venv -p 3.14 .venv
  . .venv/bin/activate
  uv pip install -r requirements-browser.txt
  python -m playwright install chromium
  python scripts/test_run.py
  ```

  The browser requirements include the test requirements and optional frontend dependencies
  because the throwaway Home Assistant starts with `--skip-pip`. Use `--with-deps chromium`
  for Playwright's install step on Linux hosts missing browser libraries, or set `CHROME` to an
  installed browser executable and skip the Chromium download. The run completes setup with
  made-up sensors, opens overview and batteries at desktop and phone sizes and checks that
  the overview updates from import to export. The printed folder (override with `--out FOLDER`)
  contains `report.md`, screenshots and `home-assistant.log`. Failed checks, including websocket
  errors, return exit code 1. Look for `*-failure.png` on a panel or grid refresh timeout.
  It then removes the entry, repeats setup on the short path (battery and price only) and
  opens the panels again; those checks and screenshots carry a `short` suffix.

- Task files: `python scripts/tasks.py check`, `list`, `next --executor local`, `pack T-0xx`.
- Lint and format checks: `pre-commit run --all-files` (`.pre-commit-config.yaml`: ruff
  lint, codespell, prettier check on `.github/` and `docs/`, YAML and whitespace hooks).
- hassfest and the HACS check run only in CI (`.github/workflows/validate.yml`).
- Pinned versions: Home Assistant 2026.11.1, Python 3.14 (`requirements-test.txt`, `hacs.json`).

## Integration setup

`__init__.py`. `async_setup` registers static paths for the panel JS files under
`/lahems2-assets/` and the websocket commands (`lahems2/meter_review`,
`lahems2/battery_mode`, `lahems2/fleet_dispatch`, `lahems2/fleet_test`,
`lahems2/subscribe_snapshot`).
`async_setup_entry` creates the `SnapshotCoordinator`, stores it as
`entry.runtime_data` (typed `Lahems2ConfigEntry`), loads the battery recorder,
starts the coordinator, forwards the sensor platform and registers four panels via
`panel_custom.async_register_panel` (`_PANELS` tuple: path, element name, title,
icon, file). Each `module_url` ends in `?v=<manifest version>` (read with
`async_get_integration`) so browsers fetch new panels after an update. There is no
`CONFIG_SCHEMA` (hassfest warns), no `async_remove_entry`, no diagnostics.
`manifest.json`: config_flow, single_config_entry, integration_type service,
iot_class local_push, dependencies frontend/http/panel_custom.

## Profile and roles

`const.py`. `Role` dataclass (label, domain, device_class, required,
report_missing, multiple, numeric, freshness_setting). Role groups: `ZONE_ROLES`,
`HEAT_ROLES`, `ENERGY_ROLES`, `PLAN_ROLES`, `PELLET_ROLES`, `PHASE_ROLES`,
`PHASE_METER_ROLES`, `BACKUP_METER_ROLES`, merged into `ROLES`; batteries use
`BATTERY_ROLES`. Profile keys: `AREA`, `BINDINGS`, `BATTERIES`, `SETTINGS`.
Mode helpers: `live_mode_enabled(profile)`, `operating_mode_label(profile)`.
The profile lives only in `entry.data` (entry version 2); `entry.options` stays empty.
`async_migrate_entry` moves a version 1 profile from `options` into `data`.
`inputs.input_bindings(profile)` yields every (key, label, role, binding, battery index).

For discovery, `await sources.async_load_battery_profiles()` reads bundled YAML
in the executor. Look up `(platform, manufacturer, model)` exactly. Each role
gives a unit and a literal unique ID suffix to check on sensors of one device.
Missing or empty matches leave manual setup available. Profiles provide no
control permissions and do not change the stored profile.

## Inputs and readings

`inputs.py` class `Inputs(hass)`: reads states, units, freshness and areas for
every binding; `snapshot(profile)` returns the dict the coordinator works on;
ranks candidate entities for the config flow (`Candidate`, `matches_role`).
`sources.py` class `Sources`: reads HA Energy preferences and suggests grid,
price and solar inputs. Battery discovery uses the bundled profiles
loaded by `Sources.load` and checks registry platform, manufacturer, model,
unique ID suffix and measurement unit. Only unique compatible sensors are proposed. Energy
measurements take precedence and missing profiles allow generic device selection.
`meter_channel()` parses phase/import/export names
(Dutch and English words). `model.py`: `numeric_value`, `active_temperature`.
`energy.py`: units to watts, quarter-hour helpers, `energy_snapshot`,
`battery_schedule`, phase diagnostics. `grid_meter.py`: `GridMeterFailover`
picks the primary or backup P1 meter with recovery delay.

## Snapshot coordinator and sensors

`coordinator.py`. `SnapshotCoordinator(DataUpdateCoordinator[dict])` and
`type Lahems2ConfigEntry = ConfigEntry[SnapshotCoordinator]`. The coordinator is
created in `__init__.py` `async_setup_entry`; `sensor.py` only reads
`entry.runtime_data` and uses public methods (`battery_names()`,
`snapshot_payload()`), never `_inputs`. `start()`
listens to registry events, a timer (60 s, faster with phase meters) and state
changes of all bound entities. A two-second debouncer rebuilds immediately on
the first event and coalesces events during the cooldown into one trailing
refresh. Background tasks fill caches for plan,
thermal fit, solar, weather, demand and battery review.
Each refresh updates entry-specific Repairs for missing Recorder, removed or
missing bound entities and (in Live Mode) stale required readings. Repairs clear
on recovery or unload and never change the operating mode.
Entities: `DataStatus`, `Actual`, `Proposed`, `EnergyBalance`, `PelletStove`,
`WoodStove`, `P1MeterStatus`, `ConfiguredInput` (mirror per input). They use
`has_entity_name`, `translation_key` (see `translations/en.json` → `entity.sensor`),
default icons in `icons.json` for translated sensors, and compact
`extra_state_attributes` with `_unrecorded_attributes`.
Mirrors use `input_<role>` keys and a `{number}` placeholder for repeated inputs.
Fixed device names use `device` translations. Battery names come from the coordinator.
Data status, Actual and P1 meter status use ENUM keys with translated states.
`sensor.py` sets `PARALLEL_UPDATES = 0`.
Panels find their sensor by the `lahems2_view` attribute. Energy Balance exposes
measured flows and `tariff_entity_ids` for import and export. Each tariff
ID comes from the forecast binding when configured, otherwise the price binding.

## Planning and forecasts

`planning.py` `propose(snapshot, settings, currency)`: current heating choice.
`shadow_plan.py` `compare(...)` / `compare_strategies(...)`: quarter-hour battery
and heating strategies against an idle-battery baseline, with grid and phase
limits. `thermal.py`: `ThermalModel`, `fit(observations)`, `ThermalScenario`.
`pellet.py`: pellet stock and stove limits. `battery_coordination.py`:
`preview_dispatch` shared setpoint previews per fleet mode. `forecast_sources.py`:
ENTSO-E price attributes, hourly solar and weather forecasts.
All of these are pure functions or small classes and are tested without HA.

## Battery commands and Live Mode

Safety-critical. Change only when the task's executor is `claude` and it says so.
`battery_control.py`: `battery_controls(hass, batteries)` finds each battery's
mode select; `websocket_battery_mode` (admin) sets a mode only in Live Mode, under
the shared command lock, refuses during a fleet lease, and refuses when the
battery's power or SoC reading is missing or older than `const.BATTERY_MAX_AGE`
(2 minutes, shared with `battery_coordination._live_block`).
`fleet_dispatch.py`: `fleet_offers(...)` and `websocket_fleet_dispatch` (admin)
hand one reviewed quarter, with an expiring lease and SHA-256 request id, to the
user's controller script. `fleet_test.py`: read-only `fleet_test_report` for the
commissioning panel, also used per mode by `diagnostics.py` (redacted
config entry diagnostics). `const.Lahems2State` holds the shared command lock, fleet lease, pending
NoM battery ID and weakly referenced meter review drafts under `const.DATA_STATE`
in `hass.data`. The lease is also saved in a
`Store` (`lahems2.<entry_id>.fleet_lease`) and restored by both commands, so it
survives a restart. The options step `operating_mode` goes through
`live_mode_confirm` before Live Mode is saved; unconfirmed, it aborts in Shadow Mode.
`commissioning.py`: read-only `assess(hass, profile, battery, now)` (fresh power and
SoC within `const.BATTERY_MAX_AGE`, sign, limits, controller ownership, not the EV)
and `record(...)`. `live_mode_confirm` saves a record per battery under
`battery["commissioning"]` only when every battery passes; `operating_mode` asks again
while any record is missing. `battery_control.commissioned(battery)` compares the
record's fingerprint (hash of all other battery settings), so any remap voids it;
`battery_controls` and `fleet_offers` (not the rehearsal) block uncommissioned batteries.

## Config flow

`config_flow.py` (about 1,100 lines). `_Wizard` mixin holds every step;
`Lahems2ConfigFlow` (initial setup) and `Lahems2OptionsFlow`
(`OptionsFlow`, a menu of sections: temperature, heating, pellet stove,
grid and tariffs, solar, EV, home batteries, operating mode, Energy sources).
The options flow's `_finish` writes the profile to `entry.data` and schedules a
reload. Step ids and field labels are in `translations/en.json` under `config` and
`options`. Fixed choices use `selector` translations with stable stored values.
Mixed choices and previews use `common.flow_*` strings and mirror names.
Setup: area → (area_temperatures) → temperatures → heat → energy →
(battery) → review. Turning off `heating` on the area step sets `_short`: it
jumps to energy, then battery, then review (four screens). `_roles()` makes
`SHORT_SETUP_OPTIONAL` (indoor temperature, thermostat, grid meter) optional on
that path and, in Configure, for entries saved without them; their `Role` stays
`required=True`, so Data Status reports them as Missing source. `operating_mode`
refuses Live Mode (`live_mode_needs_grid_meter`) without a grid meter. Selectors come from `_entity_picker(role)`, `_role_fields`, `_number`.
Initial battery setup previews a single recognised device. Configure lets users
choose a device or Energy source. Only submitted values become bindings.
Tests: `tests/test_milestone.py` drives the flows with a real HA test instance;
`tests/test_config_flow.py` covers the error branches (99%) and reuses its helpers.

## Recorder and history

`recorder_series.py` `RecordedSeries`: stepwise series with unavailable gaps.
`demand_history.py` `async_demand_profiles`: 7 days of history, needs 2 days.
`thermal_history.py` `async_fit_from_history`: 3 days for the thermal fit.
`battery_recorder.py` `BatteryRecorder`: `Store` file
`lahems2.<entry_id>.battery_predictions` plus Recorder reads.
`battery_review.py`: freezes quarter forecasts and compares them with actuals.
Recorder calls run in the recorder executor (`get_instance(hass).async_add_executor_job`).

## Frontend panels

Plain `HTMLElement` web components, no build step, DOM built with
`createElement`/`textContent` (keep it that way: no `innerHTML` with data).
`dashboard.js` overview (`lahems2-overview-panel`), `battery-panel.js`
(`lahems2-batteries-panel`), `meter-panel.js` (admin P1 check), `fleet-test-panel.js`
(admin), `lovelace.js` (cards that extend the panels). They read sensor attributes
from `hass.states` and call `this._hass.callWS({type: "lahems2/..."})`.
The Overview and Batteries panels subscribe to `lahems2/subscribe_snapshot` for
plan, battery, input and stove detail. The stream follows the corresponding
sensors’ read permissions and carries fleet offers computed when the coordinator
publishes a plan or refreshes the snapshot. The Batteries panel links to
Configure when there are no configured batteries. The legacy EcoFlow
card section opens the standard outlook.
Each `customElements.define` is guarded by `customElements.get`; `lovelace.js`
imports the panels with its own `?v=` query so a versioned resource URL reuses the
sidebar modules. Colours partly literal hex. Text is English. The overview
uses Home Assistant’s state formatter for Data status, with readable English
fallbacks when the sensor translation is missing.

## Tests

`tests/` uses `pytest-homeassistant` (fixtures `hass`, `MockConfigEntry`,
`asyncio_mode = auto`). `test_milestone.py` (large) covers setup, options flow,
sensors and panels end to end; `test_shadow_plan.py`, `test_battery_coordination.py`,
`test_grid_meter.py`, `test_forecast_defaults.py`, `test_model.py` test pure
modules; `test_task_tool.py` tests `scripts/`. Coverage is 86% (v0.4.0); weakest
are `meter_review`, `thermal_history`, `fleet_test`.
New tests: one file per module, `tests/test_<module>.py`, no network, no sleeps.

## CI and releases

`.github/workflows/validate.yml` (push, PR, manual, and called by release):
pytest, pre-commit, hassfest, HACS action. `.github/workflows/release.yml` (manual): runs
validate, then `scripts/release_notes.py` checks the manifest version, the
branch (`-beta.N` from `next`, plain from `main`), that the tag is new and that
`CHANGELOG.md` has a section, then creates the GitHub (pre-)release. HACS
installs the tagged source; there is no zip asset. See `docs/RELEASING.md`.
