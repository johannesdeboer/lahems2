---
id: T-058
title: "Prepare the stable 0.5.0 release"
executor: local-llearner
size: S
phase: 2
status: review
shape: ship
depends_on: [T-057]
files: [custom_components/lahems2/manifest.json, CHANGELOG.md, README.md]
new_files: []
context: [CI and releases]
attempts: 0
---
## Goal

The beta passed its test (T-057). Set the version for the stable release; change no other code.

1. Run `git diff --stat v0.5.0-beta.2 origin/next -- custom_components`. If it prints anything,
   `next` holds untested code: set `status: escalate` and stop.
2. Set `version` in the manifest to `0.5.0`.
3. In `CHANGELOG.md`, add `## [0.5.0] - <today>` between `## [Unreleased]` and
   `## [0.5.0-beta.2]`. Copy the items of the beta.2 section into it. Leave the beta sections as
   they are.
4. In `README.md`, change the "Stable release" row from v0.4.0 to v0.5.0, in the text and the link.

## Acceptance

```bash
python scripts/release_notes.py --branch main
python -c "import homeassistant; import pytest; raise SystemExit(pytest.main())"
```

- Under `custom_components/`, only the manifest version changed.

## Context

If a later beta was tested instead, T-057 says so: use that tag in step 1 and copy the items of
every beta since beta.2. Don't tag or release; T-059 does that.

## Log

- 2026-12-27: Drafted on the owner's request (claude).
- 2026-12-29: Verified beta.2 matched origin/next under custom_components, prepared the 0.5.0 manifest, changelog and README, and passed release validation and all 204 tests.
