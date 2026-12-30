---
description: Build a Partner Development Environment (PDE) org through the build harness (the pde profile, tfid-pde shape, pde=true, billing_ui=false; on 264 it stops at step 3, SHAPE=dev-r1 does not), or resume an interrupted build
---

# Build PDE org (`pde` profile, through the build harness)

> **Read first: on 264 the default shape stops at step 3** (`prepare_expression_sets`), and
> again on `resume` [Measured: 2026-12-24, 264 (USA1016), one harness build from `tfid-pde`].
> `SHAPE=dev-r1` is the documented alternative, with a different license baseline (a standard
> Developer Edition, not a Partner Developer Edition). Tell the person who asked for the build
> and let them choose the shape. The cause is in `skills/pde-org-build/SKILL.md`.

Build a **Partner Development Environment** in a **fresh** scratch org from the
`tfid-pde` shape, with two **build-only** feature-flag overrides:

| Flag         | On `main` | This build | Effect |
|--------------|-----------|------------|--------|
| `pde`        | `false`   | **`true`** | Marks the org type as PDE (declared flag; no `when:` gate today) |
| `billing_ui` | `true`    | **`false`**| Skips the custom billing components (`deploy_post_billing_ui` and 3 related `when:` steps); the billing pages get the platform's own components |

**Every other feature flag stays exactly as committed on the current branch.**
The shape, flags and 30-day lifetime are the `pde` profile in
`scripts/build_harness/scenarios.json` (`pde-dev-r1` with `SHAPE=dev-r1`, a standard
Developer Edition scratch org instead of the snapshot). The harness writes the flags into the run's own
copy of `cumulusci.yml`, so the file in the checkout is never edited and **nothing is
ever staged or committed** as a result of this build.

## How to run it

Run the wrapper from the root of a clone or registered linked worktree (a linked worktree is not yet verified live).

```bash
scripts/build_pde_dev_r1.sh
```

If the build stops (a failed step, a dropped network, Ctrl-C), continue it from the step
it stopped at with the run id the script printed:

```bash
scripts/build_pde_dev_r1.sh resume <run-id>
```

A build that stopped before its first step ended can't be resumed. The script then says so, and
how to delete the scratch org it may have left: start a new build.

The script:

1. Requires `unpackaged/post_ux/` and `datasets/sfdmu/` to be **clean** before
   starting, because the script reverts both when the build ends. Aborts with
   guidance if they are not. Skip this with `CLEAN_BUILD_ARTIFACTS=false`.
2. Picks a run id, `pde-<datetime>-<pid>`, so that two builds started in the same second
   still differ. The org's CCI alias is `pde-` (`pde-dev-` for `dev-r1`)
   plus the run id's last 12 characters.
3. Runs the profile through `scripts/build_harness/harness.py`, which creates the org, runs
   `prepare_rlm_org` step by step and records each step under `.harness/runs/<run-id>/`. It
   always passes `--keep-orgs`, so the finished org is not deleted.
4. On exit (success, failure, Ctrl-C, or a `kill` other than `-9`) reverts all churn under
   those two paths, tracked edits and build-created files except those git ignores, once the harness has ended.

Options after the command go to the harness. For another lifetime or alias prefix, edit a
copy of `scripts/build_harness/scenarios.json` (keep the scenario ids) and pass
`--scenarios-file <copy>` to the build and to `resume`.

| Environment variable | Default | Purpose |
|----------------------|---------|---------|
| `SHAPE` | `tfid-pde` | Shape of a new build: `tfid-pde` or `dev-r1`. `resume` uses the run's own |
| `RUN_ID` | `pde-<datetime>-<pid>` | Run id of a new build; must be unused |
| `PYTHON` | `.venv/bin/python`, else `python3` | Interpreter for the harness; needs PyYAML |
| `CLEAN_BUILD_ARTIFACTS` | `true` | Set `false` to skip the clean check and the revert, and manage those two paths yourself |

`ORG` and `FLOW`, which earlier versions read, now stop the script with a message naming
the replacement.

## Agent responsibilities

When you (the agent) run this command:

1. From the repo root, execute `scripts/build_pde_dev_r1.sh` and note the run id.
2. Follow `.harness/runs/<run-id>/scenarios/<profile>/scenario.log`. If the build fails, surface
   the failing step and consult `skills/troubleshooting/SKILL.md`; then use
   `resume <run-id>`, not a new build, unless the script says there is nothing to resume.
3. After the run, confirm `git status` shows no change you did not make. If the script was
   killed before it could revert, follow `skills/build-harness/SKILL.md` → **Stopping a run**.
4. Read the org back as `skills/pde-org-build/SKILL.md` → **Org read-back** says.
5. Report the run id, the org alias from the run's report, the result, and the SF CLI
   alias (`rlm-base__<alias>`) for opening the org.

## Converting to a Cloud Agent (scheduled runs)

This file is self-contained on purpose. To run on a schedule, create a Cursor
Cloud Agent whose prompt is: *"Run the `build-pde-dev-r1` command in this repo"*
(or paste this file's body). Each run provisions a fresh org. Give each run its own
checkout: two builds in one checkout share the paths the script reverts.

When automating, **poll for completion** rather than assuming success, and gate any
follow-up action (opening a PR, notifying) on the exit status: `0` success, `10` build
failure, `20` configuration error, `30` resume blocked, `2` unknown option, `130` stopped by
Ctrl-C or `kill`, `1` built but the generated files could not be reverted.

## Notes / guardrails

- Do not change the `pde`/`billing_ui` defaults in `cumulusci.yml` on `main`.
- `pde` is currently a declared flag with no `when:` gate in `cumulusci.yml`;
  setting it is correct for org-type intent but has no build-time effect on its
  own today. `billing_ui: false` is what materially changes this build.
- Scheduled runs accumulate scratch-org config entries. The orgs expire on their own (30
  days); prune stale aliases with `cci org scratch_delete <alias>` if needed.
- Per `AGENTS.md` rule 8, never push directly to `main`, `preview/*` or
  `release/*`; this command does not commit anything.
