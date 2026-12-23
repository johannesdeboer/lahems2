---
id: T-024
title: Add cache busting to panel URLs and guard element definitions
executor: local
size: S
phase: 1
status: review
shape: ship
depends_on: []
files: [custom_components/lahems2/__init__.py, custom_components/lahems2/lovelace.js, custom_components/lahems2/dashboard.js, custom_components/lahems2/battery-panel.js, custom_components/lahems2/meter-panel.js, custom_components/lahems2/fleet-test-panel.js]
new_files: [tests/test_panels.py]
context: [Integration setup, Frontend panels]
attempts: 0
---
## Goal

Browsers keep an old panel after an update because `module_url` has no version query; with frequent betas this shows stale panels. Append `?v=<manifest version>` to every panel and asset URL. Guard each `customElements.define` so a second load does not throw.

## Acceptance

```bash
python -c "import homeassistant; import pytest; raise SystemExit(pytest.main())"
grep -c 'customElements.get(' custom_components/lahems2/*.js shows a guard before each define.
```

- A test asserts every registered panel's module_url ends with `?v=` plus the manifest version.

## Context

Read the version once with `homeassistant.loader.async_get_integration(hass, DOMAIN)` → `.version`. Guard pattern: `if (!customElements.get("name")) customElements.define("name", Class);`. `lovelace.js` imports the panels: keep its import paths consistent with the versioned URLs.

## Log

- 2026-12-06: created from the v0.4.0 audit and roadmap (claude).
- 2026-12-23: added `?v=<version>` to panel module_urls, guarded every define, lovelace.js reuses its own query for panel imports; tests/test_panels.py added, full suite passes (claude).
