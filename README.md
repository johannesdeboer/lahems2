# LAHEMS2

<img src="custom_components/lahems2/brand/icon.png" alt="LAHEMS2" width="96">

LAHEMS2 is a home energy management system (HEMS) for Home Assistant. It reads
the sensors you already have (grid meter, energy prices, solar, home batteries,
EV, heat pump and stove) and turns them into one picture of your home's energy:
what is happening now, what the next 24 hours could look like, and which
battery and heating schedule would cost least.

It runs as a Home Assistant custom integration, installed through
Marketplace (HACS). By default it only watches and plans (**Shadow Mode**).
Sending commands to batteries is a separate, opt-in **Live Mode**.

> **Project status: early and experimental.** LAHEMS2 is developed and tested
> in one home. It works there, but setup still assumes you know your own
> Home Assistant entities well, and some parts are tuned to the hardware
> used in that home. The goal for v1.0 is an integration anyone can install
> and set up in about five minutes. See [Roadmap](#roadmap).

| | |
| --- | --- |
| Stable release | [v0.5.0](https://github.com/johannesdeboer/lahems2/releases/tag/v0.5.0) from `main` |
| Pre-release | `X.Y.Z-beta.N` from `next` (where all new work goes) |
| Home Assistant | 2026.11.1 or newer |
| Tests | 159 tests pass, 95.52% integration line coverage; hassfest and HACS checks run in CI |
| License | [MIT](LICENSE) |

## Contents

- [What LAHEMS2 can do today](#what-lahems2-can-do-today)
- [What it does not do (yet)](#what-it-does-not-do-yet)
- [Roadmap](#roadmap)
- [Install and set up](#install-and-set-up)
- [Development setup](#development-setup)
- [How the project is organised](#how-the-project-is-organised)
- [Contributing](#contributing)

## What LAHEMS2 can do today

Detailed instructions for every feature are in the
[user guide](docs/USER-GUIDE.md).

### See and trust your inputs

- **Setup wizard** that suggests entities by area, device class and name, and
  can reuse the sources you already configured in the Home Assistant Energy
  dashboard. Each section (heating, grid and tariffs, solar, EV, batteries,
  stoves) can be edited later without touching the others.
- **Data status** sensor and sidebar page that explain why an input needs
  attention: missing, unavailable, stale, renamed, moved to another area.
  Freshness limits are configurable per input type.
- **P1 grid meter with per-phase readings** and an optional **backup meter**.
  LAHEMS2 fails over to the backup when the primary goes stale and returns
  after a recovery delay.
- **Energy balance** sensor: grid, solar, EV and battery power side by side,
  plus the unmetered remainder.
- **Diagnostics download** with names and secrets redacted.

### Dashboards

- Four sidebar panels: an **overview** (household power, heating proposal,
  EV status, inputs that need attention), **Home batteries**, a **P1 meter
  check** and a **fleet test** page for administrators.
- **Battery outlook**: recorded and projected state of charge for each battery
  over the last 5 and next 19 hours, signed power, the buy price, and the
  battery controller's own schedule where one is available (for example Sessy).
- An editable **four-tab Lovelace dashboard** and custom cards, importable from
  YAML, so you can rearrange or extend it in the normal Home Assistant editor.

### Plan in Shadow Mode (read-only)

- **Battery strategies** compared quarter by quarter for up to 24 hours:
  price trading, zero grid exchange (NoM) and an idle baseline. The plan
  respects each battery's capacity, reserve and power limits, and the total
  and per-phase limits of your grid connection.
- **Household demand forecast** learned from 7 days of Recorder history, or
  from a forecast sensor you supply. Solar forecasts and day-ahead prices
  (for example ENTSO-E) are read from existing Home Assistant entities.
- **Heating**: a single-room thermal model fitted from Recorder history
  predicts room temperature up to 6 hours ahead, and can shift heat-pump use
  up to 2 hours earlier to cheaper quarters while keeping comfort. Heat from
  the heat pump, a pellet stove and a manual wood stove is compared on cost.
- **EV**: reads the accepted charge and discharge schedule from an external
  controller (a [V2G Liberty fork](https://github.com/johannesdeboer/addon-v2g-liberty)
  publishes one) and plans the batteries around it. The EV controller stays
  in charge of the car.
- **Forecast accuracy**: freezes each quarter's battery forecast and compares
  it with what actually happened, per battery.

### Act, only if you choose Live Mode

- **Manual battery modes**: map a battery controller's own modes (Pause, NoM,
  Max charge, Max discharge, Maximise profit) and switch them from the battery
  card. Administrators only, one request at a time.
- **Supervised fleet dispatch**: hand one reviewed 15-minute plan for all
  batteries to a script you write, which owns the batteries, enforces expiry
  and returns them to a safe state on failure.
- Changing the operating mode never sends a command by itself, and returning
  to Shadow Mode blocks new commands.

## What it does not do (yet)

- **No automatic control loop.** LAHEMS2 does not run your batteries on its
  own. Live Mode sends one manual mode or one reviewed quarter at a time.
- **One heating zone** and one room model. Multi-zone heating is not modelled.
- **Setup is long.** The wizard has about 30 steps, and there are no brand
  profiles yet, so you confirm each entity yourself.
- **English only.** Config flow and sensor states are translatable; the panels
  are not yet.
- **Tested hardware is limited** to one home: EcoFlow and Sessy batteries, a
  P1 meter, a heat pump, a pellet stove, and a bidirectional EV with V2G
  Liberty. Other brands should work if Home Assistant exposes power, state of
  charge and a mode entity, but this is untested.
- Not listed in the HACS default store. Add it as a custom repository.

## Roadmap

Work towards v1.0 happens in five phases. Each phase ends with a gate the
maintainer checks and a review that updates the later phases, so the plan
below can change. Every piece of work is a task file in [tasks/](tasks/).

| Phase | Goal | Gate | Status |
| --- | --- | --- | --- |
| 0. Plumbing | Task files, agent rules, `next` branch, beta releases, CI | A task is picked up, a PR opens and CI runs | Done ([review](reports/T-005.md)). Pre-commit and pinned actions are present. Latest local beta tag is 0.5.0-beta.1. |
| 1. Works in any home | No personal entity IDs in the code; quality fixes from the v0.4.0 audit | No personal entity IDs; test coverage 95% or more | Gate passed ([review](reports/T-027.md)). Coverage remains above 95%. The role specification is missing. |
| 2. Five-minute setup | Brand profiles as YAML data files (EcoFlow, Victron, Huawei, SolarEdge, Zendure, HomeWizard...), auto-discovery of devices, a shorter config flow, a battery commissioning test before Live Mode | Fresh install with one battery and a price sensor set up in under 5 minutes and under 6 steps | **Gate unmet** ([check](reports/T-034.md)). Six screens with mandatory heating and grid inputs. Device suggestions and Live confirmation exist, brand profiles and commissioning are pending. |
| 3. A visual HEMS | Design tokens, an animated live power-flow overview, a redrawn 24-hour forecast chart, keyboard accessibility, screenshot tests | Screens approved on desktop and phone | In progress. Chart colours, focus styles and browser captures exist. Visual approval is pending. |
| 4. v1.0 | User docs and brand support table, Dutch translation, final security review, one week in Live Mode on real hardware, then submission to the HACS default store | A week of Live Mode without manual fixes | Partial user guide. Dutch translation, final review, hardware week and default-store submission pending. |

After v1.0: better price optimisation, more brand profiles contributed by
users, and an energy history view.

The energy-planning side (joint heating, battery and EV optimisation, and
when execution becomes automatic) is described in
[docs/energy-planning-roadmap.md](docs/energy-planning-roadmap.md). Changes
per release are in [CHANGELOG.md](CHANGELOG.md).

## Install and set up

### What you need

- Home Assistant **2026.11.1** or newer, with Marketplace (HACS).
- For heating advice: an indoor temperature sensor, a thermostat and a grid
  power or energy sensor. A home without heating inputs can set up with just
  one home battery (power, state of charge and capacity) and an import price
  sensor; it stays in Shadow Mode, because Live Mode needs a grid meter.
  Everything else is optional: export price, solar production and forecast,
  more batteries, EV power and schedule, a pellet stove switch.
- Recorder history for the sensors you want forecasts for. Demand forecasts
  need at least two comparable days from the past week.

### Install

1. In Home Assistant, open **Settings → Marketplace → Add from link** and enter
   `https://github.com/johannesdeboer/lahems2`. Install **LAHEMS2** and
   restart Home Assistant.
2. Open **Settings → Devices & services → Add integration** and choose
   **LAHEMS2**. The wizard walks you through temperature, heating, grid and
   tariffs, and optional solar, EV and batteries.
3. Open **LAHEMS2** in the sidebar, then check **Data status** until it says
   **Ready**.

To try a beta, switch on **Include pre-releases** for LAHEMS2 in Marketplace.
Only do that on a test Home Assistant. For a manual install, copy
`custom_components/lahems2` into your `config/custom_components` folder and
restart.

Everything after this point, including the Lovelace dashboard, battery
controls, fleet dispatch and the forecast formats, is in the
[user guide](docs/USER-GUIDE.md).

## Development setup

You need Python 3.14 and [uv](https://docs.astral.sh/uv/). There is no build
step for the frontend: the panels are plain JavaScript web components.

```bash
git clone https://github.com/johannesdeboer/lahems2.git
cd lahems2
git checkout next
uv venv -p 3.14 .venv && . .venv/bin/activate
uv pip install -r requirements-test.txt

# Run all tests. Plain `pytest` fails: Home Assistant must be imported first.
python -c "import homeassistant; import pytest; raise SystemExit(pytest.main())"

# One file
python -c "import homeassistant; import pytest; raise SystemExit(pytest.main(['tests/test_shadow_plan.py','-q']))"

# Check the task files
python scripts/tasks.py check
```

CI ([validate.yml](.github/workflows/validate.yml)) runs the tests, hassfest
and the HACS check on every push and pull request. hassfest and HACS run in
CI only. To try a change in a real Home Assistant, use a separate test
instance and copy `custom_components/lahems2` into it, or download the
`lahems2-test-install` artifact from a CI run.

### Code map

| Area | Files in `custom_components/lahems2/` |
| --- | --- |
| Setup, panels, websocket commands | `__init__.py`, `websocket.py` |
| Roles and settings | `const.py` |
| Setup and options wizard | `config_flow.py`, `translations/en.json` |
| Reading inputs and suggesting entities | `inputs.py`, `sources.py`, `model.py`, `energy.py`, `grid_meter.py` |
| Snapshot coordinator and sensors | `coordinator.py`, `sensor.py` |
| Planning (pure functions, tested without HA) | `planning.py`, `shadow_plan.py`, `thermal.py`, `pellet.py`, `battery_coordination.py`, `forecast_sources.py` |
| History and forecast review | `recorder_series.py`, `demand_history.py`, `thermal_history.py`, `battery_recorder.py`, `battery_review.py` |
| Commands, Live Mode only | `battery_control.py`, `fleet_dispatch.py` |
| Read-only commissioning and diagnostics | `fleet_test.py`, `meter_review.py`, `diagnostics.py` |
| Frontend | `dashboard.js`, `battery-panel.js`, `meter-panel.js`, `fleet-test-panel.js`, `lovelace.js`, `lahems2-dashboard.yaml` |

Start with [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) (data flow, operating
modes, known structural debt) and use [docs/CONTEXT.md](docs/CONTEXT.md) for
notes per module.

## How the project is organised

- **Branches.** All new work goes into `next` and ships as beta pre-releases.
  `next` merges into `main` with every beta, and a tested beta becomes a stable
  release from `main`. Release
  steps are in [docs/RELEASING.md](docs/RELEASING.md).
- **Tasks.** Every piece of work is a file `tasks/T-0xx-*.md` with a goal, the
  files it may touch, an acceptance command and a status (`backlog`, `ready`,
  `in-progress`, `review`, `escalate`, `done`). One task is one branch and one
  pull request into `next`. See [tasks/README.md](tasks/README.md).
- **AI-assisted development.** Most of the code is written by AI coding
  agents (Claude Code, Codex and local models through Aider) working from
  those task files. The maintainer reviews and merges every pull request and
  tests Live Mode changes on real hardware. Shared rules for people and agents
  are in [AGENTS.md](AGENTS.md).
- **Maintainer.** [@johannesdeboer](https://github.com/johannesdeboer) decides
  on scope, merges and publishes releases.

## Contributing

Contributions are welcome, from people and from people working with AI
agents. The project is small, so please open an
[issue](https://github.com/johannesdeboer/lahems2/issues) before larger
changes.

Good places to start:

- Pick a task in [tasks/](tasks/) with `status: ready`, or a `backlog` task
  in the current phase. Test coverage tasks (`T-015` to `T-020`) are small and
  self-contained.
- Try LAHEMS2 in Shadow Mode with batteries, meters or heat pumps from
  other brands and report what the wizard suggested and what was wrong. That
  input feeds the Phase 2 brand profiles.
- Phase 3 needs frontend and design work on the panels.

Before you open a pull request:

1. Branch from the latest `next` and target `next`.
2. Add or update tests for every behaviour change and run the full suite.
3. Add a line under `## [Unreleased]` in [CHANGELOG.md](CHANGELOG.md) for
   anything a user would notice.
4. Follow [AGENTS.md](AGENTS.md), in particular:
   - Shadow Mode stays read-only. Code that can command a device runs only in
     Live Mode, only for administrators, under the shared lock. Do not weaken
     these checks.
   - No real entity IDs, tokens, IP addresses or host names in code, tests or
     docs. Use made-up IDs such as `sensor.grid_power`.
   - User-visible text goes through `translations/en.json`. Panels build the
     DOM with `createElement` and `textContent`, never `innerHTML` with data.
5. Fill in the [pull request template](.github/pull_request_template.md).

## License

[MIT](LICENSE).
