# Releasing LAHEMS2

Two lines of releases come from one repo:

| Branch | Versions | Who gets it |
| --- | --- | --- |
| `main` | `0.4.0`, later `1.0.0` | Everyone; the owner's live Home Assistant |
| `next` | `0.5.0-beta.1`, `0.5.0-beta.2`, ... | Only installs with **Include pre-releases** on for LAHEMS2 in Marketplace (HACS): the test Home Assistant |

The live Home Assistant keeps pre-releases off and stays on v0.4.0 until v1.0.

## Publish a beta (from `next`)

1. Merge the task PRs you want into `next`.
2. In one small PR into `next` (a release task, or by hand):
   - set `"version"` in `custom_components/lahems2/manifest.json` to the next
     beta, e.g. `0.5.0-beta.2`;
   - in `CHANGELOG.md`, rename `## [Unreleased]` items into a new
     `## [0.5.0-beta.2] - <date>` section and leave an empty `## [Unreleased]`.
3. GitHub → **Actions → Release LAHEMS2 → Run workflow**, branch `next`.
   It runs the full validation, then refuses to publish if the tag exists, the
   changelog section is missing, or a beta is run from `main`. On success it
   creates tag `v0.5.0-beta.2` as a **pre-release** with the changelog section as notes.
4. On the test Home Assistant: **Settings → Marketplace → LAHEMS2 → Update** (or
   Redownload), pick the beta, restart Home Assistant.

Check locally first: `python scripts/release_notes.py --branch next`.

## Reset the test Home Assistant

Proxmox snapshots aren't available, so restore the full backup named `clean`
(**Settings → System → Backups**), then install the beta again.

## Stable v1.0 (later)

When the Phase 4 gate passes: merge `next` into `main`, set the version to
`1.0.0`, add the changelog section, and run the workflow on `main`. It then
creates a normal (latest) release that every HACS install sees.
