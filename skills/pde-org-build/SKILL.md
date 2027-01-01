---
name: pde-org-build
description: >-
  Build a Partner Development Environment (PDE) org through the build harness, and resume
  an interrupted PDE build. Use for the build_pde_dev_r1.sh workflow, the pde profile and
  its build-only flags, scratch shape selection, and cleanup verification.
metadata:
  area: builds
  title: "PDE Org Build"
  router: "Build a PDE org through the build harness, or resume an interrupted one"
  writes_org: "true"
  min_door: "build"
  full_doors: "build"
  org_needs: "none"
---

# PDE Org Build — Harness Profile + Self-Reverting Script

<!-- BEGIN GENERATED: needs -->
**Needs:** To read, plan and run every step: a full clone with the build toolchain (the `toolchain` skill). Other paths: from the plugin's or clone's root, else <https://github.com/bgaldino/rlm-base-dev/tree/main/>.
<!-- END GENERATED: needs -->

Use this skill when building a **Partner Development Environment (PDE)** org for
Revenue Cloud Foundations, by hand or on a schedule, or when continuing a PDE build
that stopped. For another org type that needs build-only flags, use a profile or a
scenarios file with `build-harness` directly.

> **Read first: on 264 the default shape does not build to the end.** A build from the
> `tfid-pde` snapshot stopped at step 3 of `prepare_rlm_org` (`prepare_expression_sets`), and
> again on `resume`: the snapshot's pricing recipe has no usage subtype, while the pricing
> procedures the step deploys declare one
> [Measured: 2026-12-24, 264 (USA1016), one harness build from `tfid-pde`].
> The documented alternative is `SHAPE=dev-r1 scripts/build_pde_dev_r1.sh`, which was built end to
> end, stopped twice and resumed [Measured: 2026-12-24, 264 (USA1016), dev-r1 harness build].
> It has a different license baseline, a standard Developer Edition instead of a Partner Developer Edition
> (**Shape choice**), so decide whether that serves your purpose before you build.

**Source of truth (do not duplicate their logic here):**

- Script: `scripts/build_pde_dev_r1.sh`
- Shape, flags and lifetime: the `pde` and `pde-dev-r1` profiles in `scripts/build_harness/scenarios.json`

## Quick Rules

1. Build with `scripts/build_pde_dev_r1.sh`. It runs the `pde` profile through the
   build harness: a new 30-day scratch org from the `tfid-pde` shape, built with
   `pde=true` and `billing_ui=false`. `SHAPE=dev-r1` runs `pde-dev-r1` instead: the same
   build on the `dev-r1` shape (**Shape choice**). It keeps the org and reverts the files the
   build regenerates.
2. Continue a build that stopped with `scripts/build_pde_dev_r1.sh resume <run-id>`.
   The script prints the run id when it starts and the resume command when a build
   stops. `resume` needs at least one finished or failed step: a build interrupted inside
   step 1 (`prepare_core`) starts again as a new build, and may leave a 30-day scratch org
   behind. The script shows how to find and delete it. For scheduled stops,
   see [pause and resume](../../docs/guides/build-harness.md#pause-at-a-step).
3. The flags are **build only**. The harness writes them into the run's own copy of
   `cumulusci.yml`; the one in the checkout is never edited. Every other feature flag stays as the
   branch has it. With `billing` on and `billing_ui` off, the billing pages get the platform's own components.
4. Gate any follow-up on the script's **exit code** (the harness's: `0` success, `4`
   paused at a completed step, `10` build failure, `20` configuration error, `30` resume blocked, `2` unknown option, `130` stopped
   by Ctrl-C or `kill`, `1` built but the generated files could not be reverted), not on the
   visible log tail, which a terminal can cut off on a long build. The full log is
   `.harness/runs/<run-id>/scenarios/<profile>/scenario.log`.
5. The build regenerates files under `unpackaged/post_ux/` and puts SFDMU's output (ignored by
   git) under `datasets/sfdmu/` in the checkout. The script **requires those paths to be clean
   before it starts** and reverts all churn there on exit, except files git ignores.
   `CLEAN_BUILD_ARTIFACTS=false` skips both.
6. Your dev hub must be able to create orgs from the shape's template (see
   `orgs/tfid/README.md`). `SHAPE=dev-r1` needs no
   template, but the shape pins an instance your dev hub must be able to create orgs on.
7. Run one PDE build per checkout at a time. Each gets its own org, but they share
   the two paths above, and the first to finish reverts them under the other. Give each
   scheduled run its own checkout.

## DO NOT

- **DO NOT** run the profile with a bare `cci flow run prepare_rlm_org`: nothing then
  records where the build is, and it cannot be resumed.
- **DO NOT** run either profile with `harness.py run` without `--keep-orgs`: the harness
  deletes a successful org. The script passes it for you, on `resume` too.
- **DO NOT** treat the visible log tail as "done": use the exit code.
- **DO NOT** hand-edit `unpackaged/post_ux/` to "fix" build output: it is
  generated (see `repo-integration/references/ux-assembly-retrieve.md`).
- **DO NOT** change the `pde`/`billing_ui` defaults in the committed `cumulusci.yml`.
- **DO NOT** commit or stash churn that a killed build left behind: revert it. An `export.json`
  that an older version left there can hold an org's access token (`build-harness` → **Stopping a run**).

## Entry Conditions

| Task | Use this skill? | Notes |
|------|-----------------|-------|
| Build a PDE org (manual or scheduled) | Yes | Default path. |
| Resume an interrupted PDE build | Yes | `resume <run-id>`. |
| Build another org type with build-only flags | No | Use `build-harness/SKILL.md` (profiles, `--scenarios-file`). |
| General CCI tasks / flows / flag semantics | No | Use `cci-orchestration/SKILL.md`. |
| Debug a failed build step | Pair | Use with `troubleshooting/SKILL.md`. |

## What an Agent Does During a Run

1. On 264, before a build, tell the person who asked for it that the default shape stops at step 3 and what
   `SHAPE=dev-r1` changes (the note at the top), and let them choose the shape.
2. Run `scripts/build_pde_dev_r1.sh` from the root of a clone or a registered linked worktree (a linked worktree is
   not yet verified live), and note the run id it prints.
3. Follow `.harness/runs/<run-id>/scenarios/<profile>/scenario.log` until the script exits; do not assume success.
   If the build fails, report the failing step and read `troubleshooting`. Then use `resume <run-id>`, not a new
   build, unless the script says there is nothing to resume.
4. When it has ended, check that `git status` shows no change you did not make. If the script was killed before it
   could revert, follow `build-harness` → **Stopping a run**.
5. Read the org back ([Org read-back](#org-read-back)).
6. Report the run id, the org alias from the run's report, the result, and the sf alias (`rlm-base__<alias>`) that
   opens the org.

### Scheduled runs

Give the scheduled agent this prompt: "Build a PDE org as `skills/pde-org-build/SKILL.md` says, and report the
result", with the shape you chose. Each run makes a new org and needs its own checkout (Quick Rule 7). Let a later
step, such as a pull request or a notification, depend on the exit code (Quick Rule 4). The orgs expire on their own
after 30 days, but their local aliases stay: clear those as `cci-orchestration` → `org-cleanup.md` says, which removes
only what a Dev Hub shows is gone.

## How It Works

The harness does most of it (see `build-harness`): it checks the flags and the setup,
creates a fresh org, runs the steps of `prepare_rlm_org` one by one and records each in
`checkpoint.json`. The org's CCI alias is `pde-` (`pde-dev-` for `dev-r1`) plus the last 12 characters of the run id;
CumulusCI refuses an alias that already names a created org, so an org is never reused.

The script adds what the harness does not do (see its source for the exact logic):

1. Stops if `unpackaged/post_ux/` or `datasets/sfdmu/` has uncommitted changes,
   untracked files included.
2. Picks the profile from `SHAPE`, and on `resume` from the run itself. Stops if `SHAPE` has no
   profile, or if `ORG` or `FLOW` is set: earlier versions read those two, and ignoring one would
   build a different org from the one asked for.
3. Picks a run id that differs between two builds started in the same second.
4. Always passes `--keep-orgs`.
5. On exit, reverts all churn under those two paths, except files git ignores: on success, on failure, and on Ctrl-C,
   Ctrl-\, `kill` or a closed terminal. For those it passes a Ctrl-C to the harness, which
   waits for the running step to clean up, and reverts only once the harness has ended.

A script that is killed outright (`kill -9`, a power cut) reverts nothing. The next run or
`resume` then stops at check 1 and lists the files: look at them, revert them, and run it again.

### Shape choice: `tfid-pde` vs `dev-r1`

PDE has two baseline paths (see `orgs/tfid/README.md`):

- `tfid-pde` (default, profile `pde`): a **Trialforce-snapshot** shape
  (`orgs/tfid/tfid-pde.json`).
- `dev-r1` (`SHAPE=dev-r1`, profile `pde-dev-r1`): a **standard Developer-Edition scratch** config
  (`orgs/internal/dev-r1.json`), for a vanilla DE scratch org instead of a snapshot.

## Examples

```bash
# Default PDE build
scripts/build_pde_dev_r1.sh

# Continue it after an interruption or a fixed failure
scripts/build_pde_dev_r1.sh resume pde-20260101120000-4321

# The same build on a standard Developer Edition scratch org
SHAPE=dev-r1 scripts/build_pde_dev_r1.sh

# Choose the run id, one not used before; the org alias becomes pde-<its last 12 characters>
RUN_ID=pde-partnerdemo1 scripts/build_pde_dev_r1.sh

# Options after the command go to the harness. Another lifetime or alias prefix: edit a copy of the scenarios file
# (days, org_alias_prefix; keep the scenario ids) and pass it to both commands
cp scripts/build_harness/scenarios.json /tmp/pde-scenarios.json
scripts/build_pde_dev_r1.sh --scenarios-file /tmp/pde-scenarios.json
scripts/build_pde_dev_r1.sh resume <run-id> --scenarios-file /tmp/pde-scenarios.json

# Another interpreter for the harness; it needs PyYAML (default: .venv/bin/python, else python3)
PYTHON=<path> scripts/build_pde_dev_r1.sh

# Keep the regenerated post_ux files for inspection
CLEAN_BUILD_ARTIFACTS=false scripts/build_pde_dev_r1.sh
```

To schedule it, see [Scheduled runs](#scheduled-runs).

## Validation Checks

```bash
# Script is syntactically valid
bash -n scripts/build_pde_dev_r1.sh

# The profiles' shape, flags and last tested build
python scripts/build_harness/harness.py profiles

# The script's own tests
.harness/tui-venv/bin/python -m pytest tests/build_harness/test_pde_build_script.py

# After a build, the working tree must be clean of build churn
git status --porcelain
```

### Org read-back

The script's exit 0 means every step of `prepare_rlm_org` finished; it is not a read of what the build stored.
The flow's data and metadata writes each have a read-back in the skill that owns them, which
this skill does not repeat. What belongs to this build:

- **The org is the one you meant.** The sf alias of the build is `rlm-base__<cci_alias>`
  (the `org_alias` in the run's report). Wait for: none. Run
  `sf data query -q "SELECT Name, OrganizationType, IsSandbox, InstanceName FROM Organization" --target-org <sf_alias_or_username>`
  and compare `OrganizationType` with the shape's edition: `edition: developer` in
  `orgs/internal/dev-r1.json` (`dev-r1`), a Partner Developer Edition for `tfid-pde`
  (`orgs/tfid/README.md`). Both return "Developer Edition" with `IsSandbox` false
  [Measured: 2026-12-24, 264 (USA1016), one org from each shape], so the string does not tell the
  two apart: the build stamp's org shape does (next item). `InstanceName` is the pod
  the shape lives on (README table). If you cannot map the value, label it "unverified: human must read back".
- **The flags and shape are the profile's.** Wait for: none. Read the build stamp (`RLM_Build_Info__mdt`) with
  `python -m scripts.build_stamp read --target-org <sf_alias_or_username> --json`, from the repository root,
  and assert with `jq -e`: `.org.shape == "<the shape you chose>"`, `.flags.pde == true` and
  `.flags.billing_ui == false` (each exits 1 when false). The stamp's `.git.dirty` and `.git.commit`
  say which checkout built it. Then
  `sf data query -q "SELECT Name FROM PermissionSet WHERE Name = 'RLM_BillingUI'" --target-org <sf_alias_or_username>`
  returns no rows: the custom billing components were not deployed.
- **Decision tables have drained.** The flow queues refreshes that finish after it exits. Wait
  until `cci task run wait_for_org_readiness --org <cci_alias>` exits 0, then run
  `cci task run check_decision_table_freshness --org <cci_alias>`: no table Stale. Not
  comparable is a terminal state with no verdict (see `decision-tables` -> **Org read-back**).
- **Loaded data and settings.** Read back the data plans, deploys and settings the flow wrote as
  `sfdmu-data-plans`, `decision-tables` and `pricing-setup` prescribe for the objects you rely
  on. The `pde` flag gates no step, so it changes no PSL or permission set assignment; the
  profile differs through `billing_ui: false`.
