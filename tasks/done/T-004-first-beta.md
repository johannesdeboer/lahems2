---
id: T-004
title: Publish v0.5.0-beta.1 and install it on the test HA
executor: johannes
size: S
phase: 0
status: done
shape: ship
depends_on: []
files: [custom_components/lahems2/manifest.json, CHANGELOG.md]
new_files: []
context: [CI and releases]
attempts: 0
---
## Goal

Prove the beta pipeline end to end: the Phase 0 PR (manifest already at `0.5.0-beta.1`) is merged into `next`, the release workflow publishes the pre-release, and the test Home Assistant installs it from Marketplace while the live HA stays on v0.4.0.

## Acceptance

- GitHub → Actions → Release LAHEMS2 → Run workflow on `next` succeeds and creates pre-release `v0.5.0-beta.1`.
- Test HA (pre-releases on): Marketplace offers 0.5.0-beta.1; after install and restart, Settings → Devices & services → LAHEMS2 shows version 0.5.0-beta.1.
- Live HA (pre-releases off): Marketplace still shows 0.4.0 with no update.

## Context

Steps are in `docs/RELEASING.md`. If the workflow refuses, its log says why (branch, tag or changelog).

## Log

- 2026-12-06: created from the v0.4.0 audit and roadmap (claude).
- 2026-12-06: johannes: published pre-release v0.5.0-beta.1 from next by hand (Run workflow button missing: release.yml is not on main yet), installed it on the test HA from Marketplace and restarted. Live HA stays on 0.4.0.
