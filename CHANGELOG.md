# Changelog

All notable changes to LAHEMS2. Versions with a `-beta.N` suffix are pre-releases
from the `next` branch; Marketplace (HACS) offers them only when
**Include pre-releases** is switched on for LAHEMS2. See
[docs/RELEASING.md](docs/RELEASING.md).

## [Unreleased]

## [0.5.0] - 2026-12-29

- Setup choices, input sensor names and fixed device names now use Home Assistant translations.
- Manual battery mode changes are refused, with the reason on the battery card, when the battery's measured power or state of charge is missing or more than two minutes old.
- Setup has a short path for a home with only a battery and a price sensor: turn off
  **Set up heating** on the first screen and finish in four screens. Such a home stays
  in Shadow Mode; Live Mode needs a grid meter.
- Live Mode now needs a passed readiness check for every home battery: fresh
  power and state of charge, a set power sign and limits, and an owned controller.
  Changing a battery's mapping voids its check and blocks its commands until you
  confirm Live Mode again. Existing Live profiles must confirm once after the update.

- Document read-only battery profiles for EcoFlow Stream and Sessy devices.
- The overview and batteries panels show combined facts on separate labelled lines instead of joining them with " · ".
- The overview shows translated Data status labels such as "Check inputs" instead of internal names.

- Battery setup suggests measurements from matching device profiles for review and correction.

- Configure saves the household profile in one place. On the first start after the
  update, LAHEMS2 moves your saved settings there; Live Mode stays as it was.
- Home Assistant Repairs reports stale required Live Mode inputs, missing Recorder and removed input entities.

- Panels load with the integration version in their URL, so the browser shows
  the new panels after an update instead of a cached old copy.
- Switching to Live Mode now asks you to confirm what Live Mode may do; without
  confirmation LAHEMS2 stays in Shadow Mode. An active fleet lease is saved and
  keeps blocking manual battery commands after a Home Assistant restart until it expires.
- Mirror sensors of configured sources become unavailable while their source is
  unavailable, missing, removed or disabled, instead of showing unknown.
- The README now gives an overview, the roadmap, the development setup and how to
  contribute. Step-by-step instructions moved to `docs/USER-GUIDE.md`.
- Data status, Actual and P1 meter status show translated labels. Update any
  automations that match their old English state values to use the new keys
  (for example, `check_inputs`, `monitoring`, and `standby`).
- Download diagnostics: the profile (names, areas and secrets redacted), the latest
  snapshot summary and a dry-run fleet test for each mode.
- Overview and Batteries now stream plan and battery details on demand. Sensor
  attributes stay compact and rapid input changes share a snapshot refresh.

- The Batteries panel shows batteries and tariff prices from your LAHEMS2
  configuration and links to Configure if no batteries are set up. The former
  EcoFlow-specific card now opens the standard battery outlook.

## [0.5.0-beta.2] - 2026-12-27

- Setup choices, input sensor names and fixed device names now use Home Assistant translations.
- Manual battery mode changes are refused, with the reason on the battery card, when the battery's measured power or state of charge is missing or more than two minutes old.
- Setup has a short path for a home with only a battery and a price sensor: turn off
  **Set up heating** on the first screen and finish in four screens. Such a home stays
  in Shadow Mode; Live Mode needs a grid meter.
- Live Mode now needs a passed readiness check for every home battery: fresh
  power and state of charge, a set power sign and limits, and an owned controller.
  Changing a battery's mapping voids its check and blocks its commands until you
  confirm Live Mode again. Existing Live profiles must confirm once after the update.

- Document read-only battery profiles for EcoFlow Stream and Sessy devices.
- The overview and batteries panels show combined facts on separate labelled lines instead of joining them with " · ".
- The overview shows translated Data status labels such as "Check inputs" instead of internal names.

- Battery setup suggests measurements from matching device profiles for review and correction.

- Configure saves the household profile in one place. On the first start after the
  update, LAHEMS2 moves your saved settings there; Live Mode stays as it was.
- Home Assistant Repairs reports stale required Live Mode inputs, missing Recorder and removed input entities.

- Panels load with the integration version in their URL, so the browser shows
  the new panels after an update instead of a cached old copy.
- Switching to Live Mode now asks you to confirm what Live Mode may do; without
  confirmation LAHEMS2 stays in Shadow Mode. An active fleet lease is saved and
  keeps blocking manual battery commands after a Home Assistant restart until it expires.
- Mirror sensors of configured sources become unavailable while their source is
  unavailable, missing, removed or disabled, instead of showing unknown.
- The README now gives an overview, the roadmap, the development setup and how to
  contribute. Step-by-step instructions moved to `docs/USER-GUIDE.md`.
- Data status, Actual and P1 meter status show translated labels. Update any
  automations that match their old English state values to use the new keys
  (for example, `check_inputs`, `monitoring`, and `standby`).
- Download diagnostics: the profile (names, areas and secrets redacted), the latest
  snapshot summary and a dry-run fleet test for each mode.
- Overview and Batteries now stream plan and battery details on demand. Sensor
  attributes stay compact and rapid input changes share a snapshot refresh.

- The Batteries panel shows batteries and tariff prices from your LAHEMS2
  configuration and links to Configure if no batteries are set up. The former
  EcoFlow-specific card now opens the standard battery outlook.

## [0.5.0-beta.1] - 2026-12

First pre-release from the `next` branch. The integration code is unchanged from
0.4.0: this build checks that beta releases reach a test Home Assistant.

- Beta release workflow: **Actions → Release LAHEMS2** publishes the manifest
  version as a pre-release from `next`, after the full validation.
- Shared rules for AI agents (`AGENTS.md`), task files (`tasks/`) and context
  packs (`docs/ARCHITECTURE.md`, `docs/CONTEXT.md`).

## [0.4.0]

Stable release. See the
[GitHub release](https://github.com/johannesdeboer/lahems2/releases/tag/v0.4.0).
