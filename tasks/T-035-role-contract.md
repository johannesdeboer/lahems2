---
id: T-035
title: "Recover the missing role specification"
executor: codex
size: M
phase: 2
status: ready
shape: scout
depends_on: []
files: []
new_files: [docs/specs/roles.md]
context: [Profile and roles, Inputs and readings]
attempts: 0
---
## Goal

Reconcile T-021 with const.py and sources.py before defining brand mappings.

T-021 was closed without its deliverable: `docs/specs/roles.md` was never committed. A full draft
exists as section 2 of `reports/T-021.md`. Land that draft as `docs/specs/roles.md`, corrected to
match the code as it is now. T-036 (brand profiles), T-037 (discovery) and T-039 (commissioning)
build on this file, so it must say exactly what a valid binding is for each role.

## Acceptance

```bash
test -s docs/specs/roles.md
```

Use one row per role covering units, sign, device class, freshness, required conditions and metadata matching. Include ownership, capability tiers, ambiguous matches and a battery-only example. Keep under four pages and request owner review.

## Context

See finding 4 in reports/T-034.md and the Profile and roles, Inputs and readings sections of docs/CONTEXT.md.

- Start from `reports/T-021.md` (section 2 is the draft, section 3 the gaps it found in the code).
  Check every row against the role tables in `custom_components/lahems2/const.py`
  (`ZONE_ROLES`, `HEAT_ROLES`, `ENERGY_ROLES`, `BATTERY_ROLES`, meter and plan roles) and against
  `Sources.device_defaults`, `Sources.battery_defaults` and `Sources._compatible` in `sources.py`.
  Mark roles or fields that do not exist in code yet as *new*.
- Required conditions: say which roles the short Shadow setup of T-038 needs (battery power, SoC,
  import price) and which only Live Mode needs (for example a fresh grid meter).
- Ownership: the EV charger and its schedule are owned by V2G Liberty (`owned_by`); LAHEMS2 only
  reads EV power and the accepted schedule. See docs/energy-planning-roadmap.md.
- Freshness: name the limit per role, using `FRESHNESS_DEFAULTS` in const.py and the 2-minute
  battery limit in `battery_coordination._live_block`.
- Don't change code or other docs; list the code gaps at the end of the spec for later tasks.

## Log

- 2026-12-24: Drafted in T-034.
