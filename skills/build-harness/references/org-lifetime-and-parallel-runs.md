# Org lifetime and parallel runs

Part of the `build-harness` skill ([`SKILL.md`](../SKILL.md)). Read this before running several builds at once, when an org must
outlive a day, or when `resume` is blocked because the org is missing or could not be probed.

## Keep an org for a multi-day build

An org's lifetime is the `--days` passed to `cci org scratch <shape> <alias> --days <n>` when the harness or TUI registers it (both then run `cci org info <alias>` to materialize it). No other harness or TUI code passes `--days` or changes an existing org's lifetime. The two entrypoints take `<n>` from different places:

| Entrypoint | Source of `days` | Current value |
|------------|------------------|---------------|
| Harness CLI `run` | the scenario's `days` in the scenarios file (`harness/scenario_runner.py`; `1` when absent) | `1` in every scenario in `scripts/build_harness/scenarios.json` except `pde` and `pde-dev-r1` (`30`) |
| TUI | `orgs.scratch.<shape>.days` in `cumulusci.yml` (`tui/runner.py::load_tui_config`), prefilled when a shape is picked and editable in wizard step 2 | `30` on every shape |

- `run` and `resume` have no `--days` option. For a longer-lived harness org, give the scenario a larger `days` in a copy of the manifest and pass `--scenarios-file <copy>`; pass the same file to `resume`, which reloads the scenario from it. Editing `scripts/build_harness/scenarios.json` changes the shared matrix.
- `--keep-orgs` only skips the `cci org scratch_delete` that follows a successful `run` or `resume`; it does not lengthen the org's life. Pass it on `resume` too, or a successful resume deletes the org.
- A failed run keeps its org for `resume`. Before resuming, `execution.py::probe_org` runs `sf org display --target-org <project>__<alias> --json` (45-second timeout; measured 1-3 seconds on a present org, against 9-27 seconds for `cci org info` on the same org on 2026-11-23/24). When display finds a usable org it also runs one query as the org (`SELECT Id FROM Organization`, same timeout), because display reads the local authorization: after the CLI's OAuth grant on a scratch org was revoked, display still exited 0 and the query failed with "expired access/refresh token" [Measured: 2026-11-30, 264, Developer scratch org]. The query took about 4 seconds on a healthy org. A failed query gives `org_probe_failed` with a hint to log in to the org again; a timed-out one gives `org_probe_timeout`. The probe at the end of a failed run skips the query (`authenticate=False`), because there only `missing` matters and the query never gives it. It makes no CumulusCI call, so it cannot start CumulusCI's expired-org recreation. It reports one of four states, and resume blocks (`resume_blocked`, exit 30) on any but the first: `present`; `missing` (no authorization, or `sf` reports status Expired or Deleted or `isExpired`; `expirationDate` is never compared with the date, because it has no time zone and a live org must not be declared gone on its last day) gives target `org_missing`; a timeout gives `org_probe_timeout` and any other failure (no `sf`, unreadable output, a non-not-found error) gives `org_probe_failed`. The last two do not mean the org is gone: `can_resume` stays true and the policy recommends `resume`; re-run it, and if it repeats check `sf org list --all`. After a failed run, `can_resume` is false only when the probe says `missing`. Do not check an expired org by hand with `cci org info`: CumulusCI's `check_org_expired` (`cumulusci/cli/runtime.py`) recreates an expired scratch org under the same alias, with the same `days`, so you get a new, unbuilt org instead of an error. Use `sf org display --target-org rlm-base__<alias> --json` instead. When `sf org display` fails for another reason, the probe reads `sf org list --all --skip-connection-status --json`, matching the alias, any `aliases` entry or the username. That list is **not** network-free: `--skip-connection-status` skips only the per-org connection check of non-scratch orgs, while plugin-org's `processScratchOrgs` still queries `ScratchOrgInfo` on the dev hub for every scratch org (read from plugin-org 7.0.13, `lib/shared/orgListUtil.js`), which is where `status`, `isExpired` and `expirationDate` come from. If the hub cannot be queried, scratch orgs are dropped from the list. So only a record whose status is Expired or Deleted, or whose `isExpired` is true, gives `missing`; an alias absent from the list, or an unreadable list, stays `org_probe_failed`. Worst case is two 45-second waits per probe, at resume and again at the end of a failed run (**inferred** from the two timeouts; not measured). Measured 2026-11-24: `sf org display` on a deleted scratch org exits 2 with `DomainNotFoundError` (not `NamedOrgNotFoundError`), and the list marks it `status: Deleted`, `isExpired: true`.
- The TUI rejects days outside 1–30 (`tui/app.py::_validate_alias_and_days`); the harness CLI applies no range check to a scenario's `days`.

## Run several builds at once

For optional setup, see [Isolated Docker builds](../../../docs/guides/isolated-docker-builds.md).
The [live Docker coordinator](../../../docs/guides/isolated-docker-builds.md)
isolates the shared files listed below. Prepare a trusted snapshot per job.
Use `watch` or `logs` for progress, `recover` to reattach, and `resume` for a
failed checkpoint. Keep the VM running until host access is verified.

Concurrent harness runs are supported for Robot output and data loads. Give each `run` its own `--run-id` (`run` refuses an existing run directory). The org alias is the scenario's `org_alias_prefix` (default `harness-<scenario_id>`) plus the **last 12 characters** of the run id after every `run-` is removed and the rest lowercased (`config.py::alias_for_scenario`). Two runs of the same scenario therefore need ids whose tails differ ignoring case, or both build the same scratch org. Starting two runs without `--run-id` in the same second can pick the same generated id.

Each workspace copies `robot/` and links `robot/rlm-base/results` to that run's own `robot_results/` folder, and each suite run writes its own `<suite>_<timestamp>/` folder there, so Robot-backed steps no longer share `output.xml`. Before this, overlapping runs corrupted it and passing steps failed with exit 252 (`ParseError: not well-formed`), seen on `enable_document_builder_toggle` and `reorder_app_launcher`. Measured 2026-11-11 from a regular clone: two concurrent `ent-sb0` builds both completed all `prepare_rlm_org` steps while their Robot steps overlapped. The same failure now means a writer on code from before this isolation, or two overlapping runs that write straight into one folder (direct `robot` runs with the same `--outputdir`, or the generic `robot` CCI task).

To build several orgs at once, put every scenario in one copy of the scenarios file, each with its own `org_alias_prefix` (or none, so the default `harness-<scenario_id>` applies), and start one `run` per scenario with a run id derived from its scenario id:

```bash
python scripts/build_harness/harness.py run --scenarios-file <copy> --scenario <scenario_a> --run-id <scenario_a>-r1 --keep-orgs
python scripts/build_harness/harness.py run --scenarios-file <copy> --scenario <scenario_b> --run-id <scenario_b>-r1 --keep-orgs
```

Distinct prefixes keep the aliases apart even when two run ids share their last 12 characters. Each run gets a predictable alias and run folder, and `resume` takes the same `--scenarios-file`, `--scenario` and `--run-id`, plus `--keep-orgs`. A rebuild after a failed run needs a new id, such as `<scenario_id>-r2`.

Other build steps still write into folders the workspace links to the shared repo, so overlapping runs can still collide there. SFDMU loads run in temp copies of their plans, so they do not collide; only the output kept beside the plan (`source/`, `target/`, `reports/`) is shared: it is the last run's, or a mix when two loads of one plan end together. Not isolated yet: the settings files `tasks/rlm_cleanup_settings.py` trims under `unpackaged/pre/2_settings/`, and UX assembly output in `unpackaged/post_ux/` (`tasks/rlm_ux_assembly.py`).
