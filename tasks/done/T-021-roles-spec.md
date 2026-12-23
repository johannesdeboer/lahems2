---
id: T-021
title: Write the entity-role spec
executor: chatgpt
size: M
phase: 1
status: ready
shape: scout
depends_on: []
files: [docs/ARCHITECTURE.md]
new_files: [docs/specs/roles.md]
context: [Profile and roles, Inputs and readings]
attempts: 0
---
## Goal

Phase 2 replaces manual entity picking with discovery and brand profiles. First define the roles a HEMS needs (grid, PV, battery power/SoC/limits, price import/export and forecasts, EV, heat pump), with unit, sign convention, device class, update rate, whether required, and how each is recognised from HA metadata.

## Acceptance

- `docs/specs/roles.md` exists, under 4 pages, with one table row per role and a section on sign conventions.
- Johannes and Claude review it in the PR.

## Context

Start from `const.py` role groups (pack this task: `python scripts/tasks.py pack T-021`) and the old LAHEMS ideas: classify by structure (read/write mirror pairs, writable numbers with min = -max) before names; capability tiers (signed setpoint, split charge/discharge, modes, via another controller, measure only); `owned_by` for devices another optimiser controls.

## Log

- 2026-12-06: created from the v0.4.0 audit and roadmap (claude).
