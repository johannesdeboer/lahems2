---
id: T-054
title: "Time the five-minute setup on a fresh Home Assistant"
executor: johannes
size: S
phase: 2
status: backlog
shape: scout
depends_on: [T-038]
files: []
new_files: [reports/T-054.md]
context: [Integration setup, Config flow]
attempts: 0
---
## Goal

Check the Phase 2 gate in README.md by hand: a fresh install with one battery and a price sensor
is set up in under 5 minutes and under 6 steps. T-038 makes that short path possible and counts its
screens; only a person can time a real run. The result feeds the Phase 2 review.

## Acceptance

```bash
test -s reports/T-054.md
```

- Fresh test Home Assistant with no LAHEMS2 entry, and made-up or test entities only: one battery
  (power and state of charge) and an import price sensor.
- Start the clock at "Add integration", stop it when the entry has loaded in Shadow Mode.
- `reports/T-054.md` records the build or commit tested, the number of screens, the time, every
  point where you hesitated or had to look something up, and whether the overview shows missing
  heating and grid data as unavailable rather than as zero.
- The gate passes only when both numbers are under the limit. If it fails, list what to change; a
  Claude session turns that into tasks.

## Context

Install from the next beta (T-050) if it includes T-038, or copy `custom_components/lahems2` from
`next` onto the test machine. Don't put host names, IP addresses or real entity ids in the report.

## Insights

- 2026-12-25, from T-038: setting up with a battery and a price only takes 4 screens: turn off **Set up heating** on the first screen, then energy (import price), battery, review.
- 2026-12-25, from T-038: battery and price only takes 4 screens: turn off **Set up heating** on the first screen.

## Log

- 2026-12-24: Drafted on the owner's request after T-034 (claude).
