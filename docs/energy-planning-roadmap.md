# Energy planning roadmap

LAHEMS2 compares heating, stationary battery and bidirectional EV flows
against the same household energy balance. The planning baseline is
[v0.3.7-beta.10](https://github.com/johannesdeboer/lahems2/releases/tag/v0.3.7-beta.10),
with joint battery coordination and forecast review in Shadow Mode.

## Current integration

| Asset | LAHEMS2 inputs today | Example controller |
| --- | --- | --- |
| Heat pump and pellet stove | Thermostat, measurements and optional pellet request switch | Existing thermostat and appliance controls |
| Stationary battery | Power, state of charge, configured capacity, reserve, charge and discharge limits, and power sign | Battery manufacturer's energy management integration |
| Bidirectional EV | Measured power and an optional generic schedule entity | V2G Liberty for a compatible bidirectional EV and charger |

Select V2G Liberty's measured charger power for **Measured EV power**.
Its current scheduled power sensor reports one setpoint. A full plan requires
a timestamped series via the [external schedule input](../README.md#read-energy-balance).
The [V2G Liberty schedule export](v2g-liberty-schedule.md) publishes that series
once V2G Liberty has accepted the plan.

The LAHEMS2 sidebar panel shows the accepted EV schedule, the planned charging
and discharging energy, and how much of the selected time range the plan covers.
This makes the plan available for inspection before it is used in optimisation.

## Milestones

1. **Current observations and heating proposals.** Show the measurements,
   comfort check and current tariff comparison on one Home Assistant card.
2. **External schedules and household balance.** Read EV and battery power
   separately from PV and net grid power. Normalize power signs and timestamped
   inputs into 15-minute intervals. Add EV connection state, state of charge,
   departure deadline and required charge, plus battery limits and applicable
   import/export constraints. LAHEMS2 exposes valid external EV quarters
   as fixed inputs for the joint optimiser in milestone 3.
3. **Joint optimisation in Shadow Mode.** Compare the baseline and proposed
   schedules for heating, stationary battery charge/discharge, and EV
   charge/discharge when the vehicle is connected and available. Use import and
   export tariffs, PV and demand forecasts, storage efficiency and reserve
   limits. Show planned power, projected state of charge, expected import/export
   costs and the constraints that drove the plan. Test that an expensive
   export interval does not trigger stationary battery charging from the EV. Allow
   intentional transfers only when explicitly modelled and enabled, and account
   for conversion losses.

   The [battery comparison](../README.md#compare-a-stationary-battery-plan-in-shadow-mode)
   implements the first part of this milestone. The [local heat comparison](../README.md#include-the-heat-pump-and-pellet-stove-in-shadow-mode)
   adds optional pellet substitution within its available fuel and useful heat
   limits. The [room forecast](../README.md#predict-room-temperature-and-compare-space-heating-costs)
   adds a comfort-constrained, earlier heat-pump alternative for Price trading.
   The strategy dashboard compares that objective with Zero grid exchange and
   No intervention on the same grid and EV forecasts. A manual wood stove is
   included in equivalent fuel costs. Multi-zone heating, wood-stove heat release,
   and explicitly modelled energy transfers are future work.
4. **Optional execution.** Assign a single writer for each asset. Keep V2G
   Liberty as the EV charger writer while it owns the EV schedule. Apply stationary
   battery setpoints only through a verified control interface, with an explicit
   opt-in and tests for stale inputs, controller conflicts and fallback. Verify
   stationary battery control on the target hardware before promising automatic enforcement.
   The Coordination tab now checks the joint next-quarter proposal against live
   power, charge and grid limits in Shadow Mode. Forecast review uses Recorder
   readings with frozen predictions. Enabling execution still requires verified
   EcoFlow and Sessy command paths, ownership transfer from existing
   automations, and a tested fallback on both devices.

## Next release milestones

The [v0.4.0 development plan](v0.4.0-development-plan.md) extends milestones 3
and 4. v0.4.0 is a proposed release series.

| Order | Work | Roadmap milestone |
| --- | --- | --- |
| 1 | Diagnose missing or stale P1 phase values with a valid grid total. Make partial display and the reason per phase clear. Ship independently on v0.3.7 if feasible. | 2 and 3 |
| 2 | Import one four-view dashboard from YAML into editable Lovelace storage. Migrate LAHEMS2, Home Batteries, Energy Shadow tool and EcoFlow Dashboard. | 3 |
| 3 | Extend Outlook with battery and fleet power, expected system mode, and per-device schedule provenance. Check and reuse native Sessy forecasts where available. | 3 |
| 4 | Add capability-based EcoFlow, Sessy and generic HA battery controls. Validate single-writer coordination and opt-in dispatch on hardware. | 4 |

Shadow Mode remains the installation default. Each prerelease handoff includes
the GitHub draft edit URL for the maintainer to publish.

## Reuse candidates

- [V2G Liberty](https://github.com/V2G-liberty/addon-v2g-liberty) already uses
  FlexMeasures for bidirectional EV scheduling. Reuse its measured power and
  schedule where they are exposed. Test full schedule availability separately
  from the current power setpoint.
- [Day Ahead Optimizer](https://github.com/corneel27/day-ahead) already
  optimises stationary batteries, EV charging and other loads. Its
  [configuration documentation](https://github.com/corneel27/day-ahead/blob/main/dao/DOCS.md)
  describes 15-minute prices. Evaluate its schedule export and battery control
  on supported hardware before choosing whether to delegate stationary battery
  scheduling to DAO. Keep the bidirectional charger under its existing controller when evaluating DAO.
