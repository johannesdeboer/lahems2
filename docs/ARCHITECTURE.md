# LAHEMS2 architecture

A two-page map for agents and humans. Read this first; read code only for the
files your task lists. Module-level detail is in [CONTEXT.md](CONTEXT.md).

## What it is

A Home Assistant **custom integration** (not an add-on), domain `lahems2`,
installed through Marketplace (HACS). One config entry per Home Assistant. It
reads existing HA entities (temperatures, grid meter, prices, solar, batteries,
EV), builds one snapshot of the home's energy state, compares heating and battery
strategies at quarter-hour resolution, and shows the result as sensors, four
sidebar panels and two Lovelace cards. It has no Python requirements of its own.

## Operating modes and safety

- **Shadow Mode** (default): read-only. LAHEMS2 measures, plans and shows; it
  never calls a device service.
- **Live Mode**: chosen explicitly in the options flow. Only then may an
  administrator send a manual battery mode, or submit one reviewed quarter to a
  configured fleet controller (a user script). Commands are admin-only websocket
  commands with schemas, share one lock, respect a fleet lease, re-read fresh
  inputs, and match a SHA-256 request id before anything is called.
- Rule for all changes: Shadow Mode stays the default, nothing writes to a device
  outside Live Mode, and one writer per device.

## Data flow

```
HA entities ──state changes / 60 s timer──▶ Inputs.snapshot(profile)        inputs.py
                                              │ readings, freshness, areas
                                              ▼
                                   SnapshotCoordinator (sensor.py)
            ┌──────────────┬──────────────┼───────────────┬──────────────────┐
     energy_snapshot   GridMeterFailover  planning.propose  shadow_plan.compare  battery_controls
       (energy.py)     (grid_meter.py)    (planning.py)     (shadow_plan.py)     (battery_control.py)
            └──────────────┴──────────────┼───────────────┴──────────────────┘
                                              ▼
                     sensors: Data status, Actual, Proposed, Energy balance,
                     pellet / wood stove, P1 meter status, one mirror per input
                                              ▼
              panels (dashboard.js, battery-panel.js, ...) read the sensors'
              attributes from hass.states and call lahems2/* websocket commands
```

Slow inputs run as background tasks and are cached on the coordinator: Recorder
history for demand and thermal fits (`demand_history.py`, `thermal_history.py`),
forecast services for solar and weather (`forecast_sources.py`), and battery
forecast-versus-actual reviews (`battery_review.py`, `battery_recorder.py`, which
keeps predictions in an HA `Store`).

## The profile

The config entry holds one **profile** dict (read as `entry.options or entry.data`):

| Key | Contents |
| --- | --- |
| `area` | Preferred HA area for suggestions |
| `bindings` | role key → entity id (or list for `multiple` roles); roles are defined in `const.py` (`ZONE_ROLES`, `HEAT_ROLES`, `ENERGY_ROLES`, `PLAN_ROLES`, `PELLET_ROLES`, phase-meter roles) |
| `batteries` | list of batteries, each with its own `bindings` (`BATTERY_ROLES`) and limits, capacity and sign convention |
| `settings` | numbers and flags: freshness limits, grid limits, operating mode (`shadow`/`live`), pellet and wood stove fuel data, EV settings |

A **role** (`const.Role`) says which domain and device class an input needs,
whether it is required, and which freshness limit applies.

## Components

| Area | Files |
| --- | --- |
| Setup, static assets, panels, websocket registration | `__init__.py` |
| Roles, keys, mode helpers | `const.py` |
| Setup and options wizard (about 30 steps, English) | `config_flow.py`, `translations/en.json` |
| Reading inputs, suggestions, areas | `inputs.py`, `sources.py`, `model.py` |
| Snapshot, coordinator, entities | `sensor.py` (coordinator lives here today) |
| Energy normalisation, schedules, P1 failover | `energy.py`, `grid_meter.py` |
| Planning and strategy comparison | `planning.py`, `shadow_plan.py`, `thermal.py`, `pellet.py`, `battery_coordination.py` |
| Commands (Live Mode only) | `battery_control.py`, `fleet_dispatch.py` |
| Read-only commissioning diagnostics | `fleet_test.py`, `meter_review.py` |
| Frontend | `dashboard.js` (overview), `battery-panel.js`, `meter-panel.js`, `fleet-test-panel.js`, `lovelace.js`, `lahems2-dashboard.yaml` |

Panels are plain web components (no build step, no Lit yet) served from
`/lahems2-assets/<file>`. The meter check and fleet test panels are admin-only.

## Known structural debt (see tasks/)

- Hard-coded EcoFlow and price entity ids in `battery-panel.js`.
- Large sensor attributes are rebuilt and broadcast on every input change.
- The coordinator lives in `sensor.py`; `config_flow.py` and `battery-panel.js`
  are about 1,000 lines each.
- Fleet lease and pending flags live only in `hass.data` (lost on restart).
- Profile stored in `entry.options` with `entry.data` left stale.

## Where v1.0 is going

Brand profiles as YAML data files, auto discovery of devices and roles, a
commissioning test before Live Mode, and visual panels (live power flow, one
forecast chart). See the roadmap in the project and `docs/energy-planning-roadmap.md`.
