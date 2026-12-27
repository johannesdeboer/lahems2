---
id: T-056
title: "Delete the 84 old branches on GitHub"
executor: claude
size: S
phase: 2
status: review
shape: scout
depends_on: []
files: []
new_files: [reports/T-056.md]
context: []
only: claude
attempts: 0
---
## Goal

GitHub shows 84 branches besides `main` and `next`, all of them finished or abandoned. Delete
exactly the branches listed under Context, and have GitHub delete branches after future merges.

**The owner (Johannes) explicitly approved deleting these 84 remote branches on 2026-12-27.** That
covers this list only. Never delete `main`, `next` or a branch that is not listed.

1. Skip a branch that has an open PR (`gh pr list --state open`).
2. Delete each one only if it still points to the listed commit:
   `git push --force-with-lease=<branch>:<commit> origin :refs/heads/<branch>`.
   If a branch moved, keep it and report it. If it is already gone, that is fine.
3. First protect `main` and `next` against deletion. Otherwise automatic deletion can remove
   `next` when its PR into `main` is merged. Add an active branch ruleset with only the `deletion`
   rule, for `refs/heads/main` and `refs/heads/next` (`gh api -X POST
   repos/johannesdeboer/lahems2/rulesets`), and read it back. Then turn on automatic deletion:
   `gh api -X PATCH repos/johannesdeboer/lahems2 -F delete_branch_on_merge=true`.
   If the ruleset fails, leave automatic deletion off and say so in the report.
4. Write `reports/T-056.md`: how many were deleted, which were kept and why, and the seven
   never-merged branches with their commit ids. A branch can be restored with
   `git push origin <commit>:refs/heads/<branch>` while GitHub still has the commit.

If you have no permission to delete branches or change the setting, or your job forbids pushing,
don't work around it: set `status: escalate` and log what is left for the owner.

## Acceptance

```bash
test -s reports/T-056.md
git ls-remote --heads origin
gh api repos/johannesdeboer/lahems2/rules/branches/next --jq '.[].type'   # deletion
gh api repos/johannesdeboer/lahems2 --jq .delete_branch_on_merge   # true
```

- `main` and `next` still exist, at commits that this task did not change.
- No listed branch is left, except those the report explains.

## Context

Checked on 2026-12-27: 66 branches are fully in `next` and 11 came in through merged PRs. Seven
were never merged: `clarify-battery-controller`, `docs/v0.4.0-dashboard-battery-roadmap`,
`setup-in-parts`, `release/0.3.7-beta.6`, `release/v0.4.0-beta.1`,
`revert-10-feature/p1-meter-failover` and `revert-54-task/T-002-local-llearner`. The owner agreed
to delete those too.

Branch and commit:

```text
clarify-battery-controller 994d418b87cf76af108124e7d77d394e9a136ed5
claude/project-thread-06zix0 f88bc7893cd465e0ea9a30b9e87d8cc2e137fa38
claude/project-thread-kicxi2 eeb05f9ff0134f098165104dae315ef6ded8342a
claude/project-thread-l5ybis a7114c75df22c8d814a36e147885136cbad1ba87
claude/project-thread-spmucw 3861df6ea83f1bad11508780df5c4b06a9ef8377
claude/project-thread-tw57b5 534e3dc1b044df6861f637d969de875b5203e737
claude/project-thread-u9xvov 633b22d5d96ac328729c3de90c7c0d9b1a6a3111
claude/release-button-1796770646 ca9e2ca45017b74c808bc20a088abf0c69c85965
device-overview-data-status e3107a8461fac410a123b0c7c296076de6b03732
docs/v0.4.0-dashboard-battery-roadmap a9f49c474241edd3fb507a170eadf022c15a062e
energy-source-configuration 4a495bfaf832f96b70d88cf906cae6e4313b694b
ev-schedule-power-chart 0f41fff2fd7bedf7c0ac391e5a08b6b25950b62d
feature/battery-coordination-review f91e9f0b2c3966bccfa448ee4d2c13cdc934824e
feature/battery-outlook-power-and-schedules d4a358ab0cb5027eb611803039c1e0dc2127d643
feature/combined-batteries 81f92d1e5e04176480e4441ded6251225c1c6784
feature/editable-lovelace-dashboard 13edb2782d0d60e71863c4012251af8e3c555461
feature/fleet-commissioning-panel 71152188235c1f63e94aeb069834d5d1cbb275f5
feature/forecast-defaults-and-wood-stove cce101ef98644ae9730ec7bc52e60e505fd91af4
feature/home-batteries-outlook 3e662a6fe99e17028d31df1406b7075604633185
feature/lahems2-operating-mode 4e0d8290879e73b35a37cbf7f01b39d38cc95c0e
feature/manual-battery-modes 6f273d5a8dd9e8604ff0d84770049b37f29fb2cf
feature/p1-live-review 70be66afe55ef2f4896a4cf2eaf936bda54203f3
feature/p1-meter-failover 744576cc084e4339fd2057fee95e91f8d1c66783
feature/p1-meter-wizard 51149dc8f550997de474d0fd5a5467781b1a5af0
feature/p1-phase-power-choice f2d3d141fbe3bab906ba847e3758a9f27c3ceaed
feature/phase-aware-batteries 3affa89aa5579ab27ae7401b718d70562d4f7101
feature/supervised-fleet-dispatch 3ad2c459bc2d583edfaa2a71c61e92231d1c8579
fix/p1-partial-phase-readings 22fe1b95533938c4d28ac46c74cc1cf8e0c80327
lahems2-dashboard d64b90af61a18a755ddf46375c6c87596c251c74
pellet-stove-shadow-heat c457749f8bdad3e217656e32b40421765aae763c
release/0.3.7-beta.6 8a78e0a1c66c7d4495496e7fcccaa721e0f60c63
release/v0.4.0 fb31338912129315862592d54461f8fb5d1f9dd8
release/v0.4.0-beta.1 a980b8fd47036254ec1835ae08b388159b154660
revert-10-feature/p1-meter-failover 6c1eab08dc7e9ea2120a09a33e735f62bb561342
revert-54-task/T-002-local-llearner 70870f1ab72af60bfd75cb8b8f930bdb48ce34a3
setup-in-parts 2b2185d904b08b5301868f9030aa704f83b4254b
shadow-heating-forecast 6d5079869239f2b52617414752db70d08a72414f
task/T-001-local-llearner 2adf9a5f69d752f1cd53275fa72f6e57d01e02a1
task/T-002-local-llearner 3d69049f2cc2110607c03d1848112618e5d88b52
task/T-003-local-llearner 94dcc813ab66497e80473503767d013e94b72904
task/T-005-claude 9a1f923462c7e10001a9fabe913b60af057a40af
task/T-010-codex d2c9da2593d31b204ef35216013b6ab1fdf1b0dd
task/T-011-codex e9d22fabda9d02e46e339ccf50df5fcb125f5791
task/T-012-local-llearner 34667e6529c3524fe06f1878d1195d37a94f53ca
task/T-013-local-gamepc 95e21df770bed627788e59bb106c30fdea022d97
task/T-014-local-gamepc 254175e8fdca44b7d511672e824498d6fb7a1bd9
task/T-015-local-llearner edec46f259204b82a0a358d2ed6eebb95d9fa777
task/T-016-claude 6db57e88ea1d12baf74c93f7ba32c61e975b2937
task/T-017-local 6ebf199069b8061b2463a7a3ac2458f1d8ded9ef
task/T-018-local bde97177b43e610e97d8414d7631b054d96d63b3
task/T-019-local 6788ab359e0fd5e7302e3bc7b54a97f6cde0fd53
task/T-020-local a6950d874086a6a0a6de694f7d2e9ac50d03dd48
task/T-021-claude c7c3257083f3b57dd5727bb5e27c169e80d3153d
task/T-022-claude 2e3825b9b93dca2475ceef346361e46dd302b4a4
task/T-023-claude d696ad40e523da51abbd572c8c89b91d1e47b655
task/T-024-local-llearner 930fbdd5d391e2a53e69e953bcd8a85e409547ea
task/T-025-local-llearner d58ca547034f2507deff5ae137d3f8d187c88e35
task/T-026-local-llearner c31094f5ebee31dd9e0494a7e264aa3ef9f25aa5
task/T-027-local-gamepc 00812d768a3d5a1ac47eb9cc6d394d8b9f49452f
task/T-030-codex b349c90a8febb8c0c8194f55d696db07dc0cca03
task/T-031-claude 31a97b48c9f7137765c3c8de679474d80cdca635
task/T-032-local-llearner 585138886a8a93121c8b5f003cab521a93a7ac89
task/T-033-codex a36c2d44ff9a8a2b7813fe330eaab75596bdab84
task/T-034-local-llearner 7c29ba79724ff8d3eeb59cb0348ce46ab2fc2600
task/T-035-codex e0ac884a16f76760d1130251b3354b2083b2980c
task/T-036-local-llearner 21833816a01e010a60ed37de171669b919578324
task/T-037-local-llearner 41854316b0ba5f721fc43e471bff79fc3256fa54
task/T-038-claude 580254a26dcacaa979ca08ba4071fe4fa6fb00cc
task/T-039-local-llearner e61d841739fa09edd1487dc66c8a249cf09aabb4
task/T-040-local-gamepc 2016afc890edaaf0215557d3fedd2ff0c1e6eb10
task/T-041-local-llearner cca12886566ae32a8b60a7006128291f260af3f8
task/T-042-local-llearner 1851c14aabdfec62c90da5deed8f6ff96dfdfcc6
task/T-043-codex c6680bd49e2525000629cfad09eee71bfcd8239a
task/T-045-local 0885dc2549b5c9e0a8569b955b985be8a88f0f3b
task/T-046-local-llearner b119c757bb12ed01c957eba5ed53e29d9b8f930d
task/T-047-claude 4cf423c9d015fa2c189989342812e4e8f2f1eb58
task/T-048-local-llearner 600b3419f215a9c750f0bb5e99bf425741334439
task/T-049-local-llearner 26ed1b71e5e6831d84f8eb4761e56118b5dd7446
task/T-050-local-llearner 50db90c3d2870c1fe7b74b2166ceba49c302e80d
task/T-051-local-llearner 264535a8a752910eab09f0d200c6bdc0f834167f
task/T-052-local-llearner 33ce270829eac4d371eaad7b1213799b3e95e0db
task/T-053-codex fb654c6e14f0a19c6daab3936021ae21b59ce4bf
test/battery-sidebar-dashboard 499efc309348172cdf3ce4f32b6e298f92168d95
v2g-liberty-schedule-export 0a4192c57d4fef697cf739a8e42e40241b4608ba
```

## Log

- 2026-12-27: Drafted on the owner's request (claude).
- 2026-12-27: Escalated: the job forbade pushing, so no branch was deleted and no GitHub setting was changed. Left for the owner: run the script in reports/T-056.md (protects main and next, turns on automatic deletion, deletes the 84 branches), then run the acceptance checks.
- 2026-12-27: The owner asked to run the script: all 84 branches deleted, main and next protected by a ruleset, automatic deletion on. Acceptance checks pass.
- 2026-12-27: Checked again after PR #87 was merged: only main, next and this branch are left, both settings are still on. Report updated; nothing left to run.
