# Build Harness Guide

This guide describes the local build harness for profiling `prepare_rlm_org` against the primary scratch org shapes:

- `orgs/dev.json`
- `orgs/ent.json`

The harness is designed for both human operators and AI agents.

## Prepare isolated jobs and test Docker workers

Docker isolation is optional. For setup and a first run, follow the
[isolated build walkthrough](isolated-docker-builds.md). For a local build,
skip to [Before the first build](#before-the-first-build).

The commands `prepare`, `smoke` and `auth-smoke` work offline. For real orgs use
[the live coordinator](#run-isolated-builds-with-worker-native-scratch-creation).
Existing harness and TUI commands keep their current behavior. Run from the trusted main
checkout with Python 3.13 and PyYAML. A linked worktree can supply source files.

### Capture the inputs

```bash
python -m scripts.build_harness.isolated prepare --source . --ref main \
  --scenario ent-default --dev-hub hub-a
python -m scripts.build_harness.isolated prepare --source ../pricing-worktree \
  --include-local --scenario ent-lightweight --dev-hub hub-b \
  --flag analytics=true --days 5
```

Use a local branch, tag or commit as `--ref`. The default is the source's current
commit. No remotes are updated. Use `--include-local` without `--ref` for edits. This
captures the final working files, including eligible new files and deletions.
Both capture modes use the [configurable directory exclusions](isolated-docker-builds.md#control-snapshot-size).
Use `--exclude-file PATH` to replace the list or `--full-source` to omit no optional directories.
Review local changes first. Ignore rules and path exclusions cannot detect every
secret in an otherwise ordinary source file. Only test trusted source revisions.

Use the scenario ID from the selected revision's `scripts/build_harness/scenarios.json`.
Flags start with its `cumulusci.yml` defaults, followed by scenario overrides and
then repeated `--flag NAME=VALUE` options. Values accept JSON or plain text. Use
lowercase `true` and `false` for booleans. Invalid types, unknown names and broken
error rules block preparation. Review warnings in `flag_report`.

Each command prints JSON with a new `job_dir` under `~/.rlm-builds/runs` by
default. Choose another Docker-shared location outside Git checkouts with
`--jobs-dir`. Each private job contains an independent `source/` clone, a
`job.json` manifest with the revision, digest and change list, a single-scenario
`scenario.json` and the merged `effective-flags.yml`. The intended hub, proposed
alias and lifetime (default seven days) are recorded locally. They have not been
checked against Salesforce. Treat the directory as read-only input. Prepare a new
job to change the inputs.

### Run isolated builds with worker-native scratch creation

Use the trusted main checkout to run the coordinator. A job may capture a
branch or another worktree. Review that source, including local changes, and
use a trusted RLM image. Each worker receives its selected Dev Hub login
through standard input. **Code in the worker has that Hub's authority for
the life of the worker.** Use a dedicated, least-privilege hub login where
possible. The workers share a hub's limits even when its aliases differ.

Start the [Docker VM](#size-a-local-docker-vm-for-two-builds) and authorize
the hub with the host Salesforce CLI first. Use a local Unix-socket context
and an installed image pinned to its full image ID or repository digest.
Remote daemons and mutable image tags are refused. The host needs Python
3.13, PyYAML, Git, Docker and a Salesforce CLI that supports
`org login sfdx-url --sfdx-url-stdin -`. The commands below use Bash.
Set `HUB` to your existing alias and `IMAGE` to the trusted image ID.

```bash
CTX=colima-rlm-builds
isolated_build() { python -m scripts.build_harness.isolated "$@"; }
job_path() { python -c 'import json,sys; print(json.load(sys.stdin)["job_dir"])'; }
DEV=$(isolated_build prepare --scenario dev-default --shape dev-r1 --dev-hub "$HUB" | job_path)
ENT=$(isolated_build prepare --scenario ent-default --shape ent-r1 --dev-hub "$HUB" | job_path)
isolated_build run --context "$CTX" --image "$IMAGE" --workers 2 --allow-create "$DEV" "$ENT"
```

`--shape` changes just the scratch definition. Each job retains its profile
flags and any explicit overrides, independently of other jobs. The example
uses seven days and unchanged project defaults. Check each job's
`job.json` and `effective-flags.yml` before the live command. You can pass
a different `--dev-hub`, `--ref`, `--source`, `--include-local`, `--days`
or repeated `--flag` options to each preparation.

**Only `run --allow-create` launches fresh orgs.** The coordinator checks
all job inputs, local resources, alias collisions and remaining active and
daily scratch limits before starting any build. Run `check` with the same
job paths, image, context and worker count to test admission without creating
orgs. A pinned shape requires a writable Instance field and evidence of a
successful signup on the requested instance. See [Hub compatibility](isolated-docker-builds.md#choose-a-hub-and-shape).

Separate commands can run concurrently. Each holds its job and alias locks
until that job finishes. The host serializes admission, container allocation and
login handoff. Pending signups count against their Hub across invocations.
After the harness writes `signup-complete.json` for the matching run, scenario
and alias, the coordinator can release a reservation once both Hub limits
reflect usage. Older revisions without this signal keep the reservation
until verified login transfer or confirmed non-creation.
To replace a rejected signup, prepare a new job and run it while the other
jobs continue. Resume a retained failed job from another terminal as soon
as its monitor releases it. Neither action requires detaching its siblings.
Choose one to four workers with `--workers` (default two). Jobs beyond
that limit wait for a slot. If a worker needs to stay alive, unstarted jobs
are reported as `not_started` and remain eligible for a new invocation.

Add `--verify-features` to `run` for the optional
[RLM feature read-backs](isolated-docker-builds.md#find-the-evidence).
The choice persists across `recover` and `resume`.

Each worker gets a writable regular clone, a read-only scenario file and a
private in-memory CLI home. The harness runs `prepare_rlm_org` with
`--keep-orgs` and its existing bounded retry policy. When a build ends,
the coordinator checks the worker's org against the selected hub's
`ScratchOrgInfo`. It transfers the scratch login to the host's CLI under
the prepared `sf_alias` without setting a default. It checks the actual
Organization ID, username and expiry before and after disposal. To open a
retained org use `sf org open --target-org <host_alias>`.

#### Monitor a live job

Progress goes to stderr. The final JSON array on stdout reports one
result per job. In a second terminal use the same job paths:

```bash
python -m scripts.build_harness.isolated watch --follow "$DEV" "$ENT"
python -m scripts.build_harness.isolated logs --follow "$DEV" "$ENT"
python -m scripts.build_harness.isolated watch --steps "$DEV" "$ENT"
```

`logs` replays timestamped task, step, warning and state events and can
follow new events. It omits arbitrary console content. `watch` reads
host files only. It shows progress, retries, duration, latest activity,
RAM, peak RAM, CPU time, out-of-memory kills and log age. The coordinator
checks for new output about every two seconds and samples Linux cgroup v2
resources about every 30 seconds. Log silence above three minutes and
samples older than 90 seconds are warnings. A long Salesforce operation
can produce no output for several minutes.

Each private job keeps `live.json` (lifecycle and verification),
`events.jsonl`, `metrics.jsonl`, its original inputs and
`work/.harness/runs/<run_id>/` (harness report, checkpoint, step data,
scenario log and Robot results). The worker writes to that host folder
as it builds. Raw logs and screenshots can contain sensitive material.
Keep them private. The coordinator never prints an authentication URL.

#### Recover, resume or release a worker

Ctrl-C or the monitoring timeout (`--timeout`, default 10,800 seconds per
attempt) detaches from a running build. The container continues its
current command. The host-mounted harness logs continue to grow, while
the coordinator's samples, event stream, login transfer and cleanup pause.
Leave the VM running. Reattach to the same job as soon as possible:

```bash
python -m scripts.build_harness.isolated recover --context "$CTX" "$DEV"
```

| State | Action |
|---|---|
| `running`, `verifying` or `recoverable` after the coordinator exits | Use `recover` to follow the same attempt or retry verification and handoff. It cannot create a replacement org. |
| `failed` with retained worker and checkpoint | Inspect the failure. Use `resume --context "$CTX" "$DEV"` to resume on the original worker after the identity check. The harness rejects changed flags. |
| `cleanup_failed` | Restore access to the original Docker context and use `recover` to retry cleanup. Ownership mismatches must be investigated. |
| `failed` with a disposal timestamp and no creation | A preflight check failed or the signup was definitively rejected. Prepare a corrected job. |
| `passed` | Host access, readiness and applicable feature checks verified. The worker has been removed. |

If you decide to abandon a failed build after a verified host handoff,
use `cleanup --context "$CTX" "$DEV"` instead of `resume`. This discards
the worker's CCI session and ends its ability to resume. Cleanup never
deletes Salesforce orgs, removes host logins or stops a shared VM. A
successful build automatically removes only its owned container and
disposable checkout, preserving the recorded artifacts. If identity
or login transfer is uncertain, keep the worker and investigate. Loss
of the VM or container destroys its in-memory login and can require
manual recovery through the Dev Hub.

### Exercise one or two workers

Use a local [RLM image](../../docker/README.md). Supply a pinned image ID or
an installed tag. Each worker resolves the tag to a local content ID before
launch. Pass one or two paths from the preceding commands.

```bash
python -m scripts.build_harness.isolated smoke --image ghcr.io/bgaldino/rlm-base:latest \
  "$JOB_A" "$JOB_B"
```

Each worker uses a temporary writable copy of the captured clone, private Docker
state and no external network. It checks CCI flags, nested conditions, tool
versions, output paths and local browser storage through Selenium and Playwright.
The UX assembler generates application metadata in the disposable copy.
Inspect `report.json` in each job after the command. A retry replaces that report.
The run removes the probe resources. The original
prepared folders remain until you remove them. These checks cannot verify
Salesforce UI behavior, host authentication handoff or live build capacity.

For a repeatable test that prepares its own inputs, verifies overlap and checks
cleanup, use [the Docker isolation test](../../docker/README.md#offline-isolated-worker-test).

### Rehearse scratch authentication offline

Use a prepared job to compare host creation with worker creation. These tests
use the captured flags and flow definitions, synthetic identities and a Python
stand-in for the Salesforce CLI. No real credentials, Dev Hubs or orgs are used.
There is no live mode.

```bash
python -m scripts.build_harness.isolated auth-smoke "$JOB_A"
python -m scripts.build_harness.isolated auth-smoke "$JOB_A" --fault interrupted
python -m scripts.build_harness.isolated auth-smoke "$JOB_A" --path worker --fault missing-export
```

| Path | Where the mock hub is used | Which login moves | Check before step one |
|---|---|---|---|
| `host` | Host only | Scratch login to the worker | Match the assigned org and check scratch guards |
| `worker` | Worker has the selected hub only | Scratch login back to a separate host alias | Check the worker's original org and scratch guards |

The default `--path both` uses two different synthetic scratch identities and
one simulated host registry. Each invocation writes a new private
`auth-simulation-*/report.json` under the job. Status, events, counts and
the simulated identity are safe to inspect. Each run starts fresh. These
fixtures never update the real host alias registry or defaults.

The interruption case loses the acknowledgement after login. It must reconcile
the existing identity with one creation and one import. The missing-export
example deliberately exits with status 1 and retains the simulated worker
registry. Use `auth-smoke --help` for other faults. A failed transfer must never
trigger a second creation, a copy of CLI directories or a harness resume.

The fixture exercises the [CLI auth URL export](https://developer.salesforce.com/docs/platform/salesforce-cli-reference/guide/cli_reference_org_auth_show-sfdx-auth-url.html)
and [login through standard input](https://developer.salesforce.com/docs/platform/salesforce-cli-reference/guide/cli_reference_org_login_sfdx-url.html)
command formats. The auth URL stays out of arguments, files and reports.
The [Docker handoff test](../../docker/README.md#offline-authentication-handoff-test)
also exercises the pipe across a container boundary.

A passing rehearsal establishes the control flow with synthetic data.
It cannot establish that a real scratch login supports export or refresh.
The worker's CCI scratch classification is simulated. The test walks the
configured nested guards for identity repair and password setup without
executing those steps. A live comparison needs explicit approval before
creation, a verified hub record, real CCI classification and host access
after worker disposal. Neither path is enabled for live builds.

### Live scratch login comparison

The following manual experiment used the real Salesforce CLI and CumulusCI.
The `auth-smoke` command above stays offline. The experiment stopped before
metadata deployment, data loading, password setup or a full build.

#### Prepare two matched trials

1. Confirm the Dev Hub, both aliases, shape and lifetime with the operator.
   Check `sf config get target-dev-hub target-org` and `sf alias list` privately.
   Reserve distinct aliases without changing existing defaults. Serialize host
   imports and recheck availability immediately before login.
2. Query `SELECT Id FROM Organization` against the explicit hub. Check
   `sf org list limits --target-org "$HUB"` for both `ActiveScratchOrgs` and
   `DailyScratchOrgs`. Check again before the second request. Do not retry an
   uncertain creation. Reconcile the original request with the hub first.
3. Use two clean, independent snapshots of one trusted commit with the same
   `ent-default` flags, `orgs/ent.json`, seven-day lifetime and pinned image.
   Each non-root container gets a private writable clone and state volume.
   Live workers need outbound Salesforce connectivity. Keep host credential
   folders, the Docker socket and published ports out of the containers.

#### Compare where creation happens

**Host creation.** From the private regular clone, create the approved org once.
Keep the host's login. Only the scratch login goes to the worker.

```bash
sf org create scratch --definition-file orgs/ent.json --no-namespace \
  --target-dev-hub "$HUB" --duration-days 7 --alias "$HOST_ALIAS" --wait 15
```

**Worker creation.** Use a dedicated, limited Dev Hub principal for routine
automation. This trial isolated one existing hub authorization in a private
memory-backed CLI home inside a trusted worker. That limits persistence, but
the worker still has the permissions of that principal. Keep it away from
untrusted source code. Confirm the hub ID inside the worker and verify that
there are no other hub logins. Use the same private home throughout.

The trial followed the harness's registration and one-time materialization
sequence, adding explicit hub selection and suppressing password generation.
These are manual experiment commands. Running a new harness build against the
same alias would attempt another registration.

```bash
cci org scratch ent "$CCI_ALIAS" --days 7 --devhub "$WORKER_HUB" --no-password
cci org info "$CCI_ALIAS"
```

The second command **creates the org** for a newly registered configuration.
Run it once for that purpose only. Use `sf org display --target-org <alias>`
for status. The worker's CLI alias is the project name, two underscores and
the CCI alias. Transfer only that scratch login back to a separate host alias.

#### Verify identity and transfer access

Before either handoff, compare the creator's live `SELECT Id FROM Organization`
with the selected hub's active `ScratchOrgInfo` record. Check the first 15
case-sensitive characters when the hub returns a 15-character scratch ID.
Also compare the signup username, edition, duration and expiration.

Use separate CLI processes on the two sides. On the source, capture
`sf org auth show-sfdx-auth-url --target-org <source> --json` privately.
Validate the exit code, JSON status and `result.sfdxAuthUrl`. Send just that
value plus a newline to the destination process's standard input. For Docker
use `docker exec -i` without a pseudo-terminal. The destination command is
`sf org login sfdx-url --sfdx-url-stdin - --alias <destination> --json`.
The explicit dash worked with CLI 2.162.7. Omitting it directly before
`--alias` failed during argument parsing. Disable tracing, protect both output
streams and keep credentials and authenticated browser URLs out of logs.
Stop on missing export and preserve the source login for recovery.

Query the destination again and compare IDs. Inspect the worker CCI keychain
in a fresh process. Verify the CCI client's own Organization query, the
scratch classification and the nested identity and password guards. From the
host run `sf org open --target-org <host-alias>` and confirm the Lightning
home page loads. Only after host access is established, remove the owned
worker and volume. Repeat the host query in a fresh process and confirm
the original defaults.

#### What the trials established

| Check | Host creation | Worker creation |
|---|---|---|
| Host CLI query and browser launch | Passed | Passed after scratch-only import |
| Initial worker CCI classification | Plain import produced `SfdxOrgConfig` with scratch false | Native `ScratchOrgConfig` with scratch true |
| Worker CCI query and scratch guards | Passed after explicit adoption | Passed with native registration |
| Hub login in worker | None | Required during provisioning |

Both host aliases opened their respective Lightning home pages. After
teardown both host queries still returned the original IDs. Both logins
also completed an explicit session refresh through the installed Salesforce
CLI library. The host CLI displayed creation and expiration dates and
`devHubId` for both. With CLI 2.162.7 that field can hold a hub username.
Verify the actual hub identity with a separate Organization query.

The host-created login reached the worker without creation or expiration
dates in CLI display. The trial used a worker-local CCI
`ScratchOrgConfig` with the verified username, org ID, CLI alias, hub creation
date and lifetime. It set `created` and `scratch` true and omitted the creation
definition. It reloaded the saved config in a fresh process and queried the
org through CCI. This avoided a second creation. It did not change host CCI
or edit encrypted CLI files.

This makes host creation a candidate for keeping hub credentials out of
workers. The worker's Salesforce CLI can still lack the hub metadata required
by scratch-only commands. The repository's identity repair task skips a
login without a Dev Hub username. Confirm those commands and both full
harness builds before selecting a production path. Evaluating a guard does
not establish that its task ran successfully.

### Size a local Docker VM for two builds

On a Mac using Colima, a separate profile keeps build resource limits and
images independent of the default VM. Start with four CPUs, 10 GiB of RAM
and a 50 GiB disk for two workers. Keep the job directory outside the
checkout and restrict it to your user. For a new profile:

```bash
mkdir -p "$HOME/.rlm-builds"
chmod 700 "$HOME/.rlm-builds"
previous_context=$(docker context show)
colima start rlm-builds --activate=false --cpu 4 --memory 10 --disk 50 \
  --vm-type vz --mount-type virtiofs --mount "$HOME/.rlm-builds:w"
docker --context colima-rlm-builds info
```

The new VM has its own image store. To copy a trusted local image, set
`IMAGE` to its tag or ID. Check the destination image ID before launching.

```bash
docker image save "$IMAGE" | docker --context colima-rlm-builds image load
docker --context colima-rlm-builds image ls --no-trunc
docker --context colima-rlm-builds stats --no-stream
```

Use `--cpus 2 --memory 4g --shm-size 1g` per worker. Chromium's shared
memory counts toward the worker limit. During a full run, check cgroup v2
`memory.peak` and `memory.events` in each container before removal. A single
Docker stats sample can miss a browser peak. Check host memory pressure
and disk space for snapshots and logs before increasing concurrency.

Keep the context explicit for each command. When a worker stores CLI
state in memory, stopping the VM or container loses that state. First
verify host access and collect the evidence for each org. Remove only
the workers you own. Stopping the named profile can reset the active
Docker context to `default` even with `--activate=false`. Check the
original context before stopping and restore it if needed:

```bash
colima stop rlm-builds
if [ "$(docker context show)" = default ] && [ -n "$previous_context" ]; then
  docker context use "$previous_context"
fi
docker info
```

Use `colima start rlm-builds --activate=false` to reuse the VM later.

### Verify a pair of full builds

In the two-worker trial, each container ran the regular build harness in a
private writable clone, with a read-only single-scenario file, a unique run
ID, `--keep-orgs` and native scratch creation. The two workers used separate
CLI homes but shared one Dev Hub authorization and its quotas. Run only
trusted code with that authorization. The live coordinator automates this procedure.

1. Before creation, check hub identity and capacity for both requests. Save
   expected sample data and persona checks outside the workers. Compare
   each scenario manifest to the captured flags and revision.
2. Follow each host-mounted `scenario.log` for current activity and
   `step_results.jsonl` for step durations, failures and retries. Avoid
   publishing raw logs or Robot artifacts. Check the individual test
   results in Robot's `output.xml`. A quiet log can mean Salesforce is
   still processing a deployment.
3. Compare each new org ID, edition and expiry with the Dev Hub. Check
   the scratch identity and password steps. With personas enabled, match
   the worker's `sales-rep-user` alias to the active Salesforce user and
   verify its profile and permission assignment. The sample load is
   controlled by `sample_data`, independently of scratch identity.
4. After the final readiness step, follow the
   [harness read-back](../../skills/build-harness/SKILL.md#org-read-back).
   Inspect the scratch Recycle Bin step for nonfatal warnings. Its
   [optional verification](../../skills/cci-orchestration/references/recycle-bin.md#read-back)
   is another permanent purge and requires explicit permission.
5. Transfer only each scratch login. Verify its ID through the host CLI
   before teardown, then repeat after removal and session renewal. Check
   the original host defaults.

With unchanged project settings, both `dev-r1` and `ent-r1` completed all
37 steps in parallel in about 40 minutes. Enterprise needed local scratch
identity repair. Both passed scratch-only user creation and 12 live browser
checks each. Peak memory was 944 and 999 MiB respectively. This is one
measurement on Apple silicon. Recheck under different flags, images and
concurrency before reducing the limits.

## Goals

- Profile build duration and failure hotspots by scenario
- Compare `dev` vs `ent` behavior under the same flag bundles
- Persist checkpoint data for step-level resume
- Emit machine-readable run artifacts for automated analysis

## Files

- Runner: `scripts/build_harness/harness.py`
- Harness modules: `scripts/build_harness/harness/`
- Scenario matrix: `scripts/build_harness/scenarios.json`
- TUI package: `scripts/build_harness/tui/`
- TUI launcher: `./tui-cci`
- Artifacts root: `.harness/runs/<run_id>/`

`harness.py` is the CLI entrypoint (`run`, `resume`, `report`, `prune`, `profiles`).
Execution, config loading, reporting, and provenance logic live under
`scripts/build_harness/harness/` for easier maintenance.
Notable shared modules:

- `harness/io.py` — JSON/JSONL/UTC/directory helpers and run pruning helpers
- `harness/failure.py` — shared transient/deterministic signature classification for CLI + TUI

## Scenario Model

Each scenario includes:

- `scenario_id`
- `org_shape` (a key of `orgs.scratch` in `cumulusci.yml`, such as `dev` or `ent`)
- `org_alias_prefix`
- `days`
- `flag_overrides`
- `notes`
- `in_matrix` (optional, `true` when absent): `false` makes the scenario a [profile](#profiles), built only when named
- `tested` (profiles): the last build that passed and was read back, or `null`: its release, date and `commit` on `main`, or, for a build of a branch, its `branch_commit` and `pull_request`. Filled in by hand

`flag_overrides` are merged with `project.custom` defaults in `cumulusci.yml`.
The harness materializes each scenario into a scenario-scoped CCI project root with
an overridden `cumulusci.yml`, so CCI `when:` evaluation (including nested
sub-flows/tasks) uses the scenario's effective flags at execution time. Before creating or
resuming an org, the harness (and the TUI) makes two checks in the workspace and stops with
target `project_root_flags` if either fails:

- The workspace's `.git` must be a directory. It is the checkout's `.git` entry, so it is a
  file (and the check fails) when the build started from a git worktree. CumulusCI then
  takes the enclosing checkout as its project root, with that checkout's `tasks/` and
  robot results, even when the flag values happen to match.
- `cci project info` must print the scenario's boolean flags exactly. This catches a
  project root that resolves to another checkout with different flag defaults.

On `resume` the failure is `resume_blocked` (exit 30); only a `cci` timeout keeps
resume recommended, and only for two retries (the consecutive transient preflight rows at the end of the step log count; any later row resets them, including the success row written when a later attempt passes). After that the result is a deterministic `manual_fix_required` saying `cci` timed out repeatedly. The budget is per run directory (its `step_results.jsonl`): `resume` sees it, while every `run` gets a new run directory and starts over, where a single timeout stays `rerun_full`. A `cci`
that cannot run, any non-zero exit (its text is not pattern-matched), and a wrong setup do not, so a policy-following agent does not loop
on exit 30. On `run` it is a failed
scenario. For the TUI, `run_build` returns 20 and emits `run_failed`; the TUI app does not
use that return value.

### Contradicting flags

After those two checks, and before an org is created or resumed, the harness and the TUI check the
scenario's flags against the rules in `config/flag_rules.yml`. `check_flag_rules`, step 0 of
`prepare_core`, makes the same check in a bare `cci flow run prepare_rlm_org`.

- An **error** stops the build with target `flag_rules`: a step would fail, or the combination was
  ruled out. `run` reports a failed scenario, `resume` exits 30, and `run_build` in the TUI returns 20.
- A **warning** is printed and the build goes on: a flag is on, but all or part of what it does will
  be missing. Not every such combination has a warning.

Check the flags in `cumulusci.yml` without an org:

```bash
cci task run check_flag_rules
```

A bare `cci flow run` connects to its org before the first step, so run the task on its own first.
The check does not cover a sub-flow run alone, such as `cci flow run prepare_billing`.

To build past an error, name the rule in `flag_rules_allow`: in the scenario's `flag_overrides`, or
under `project.custom` for a bare CCI run (one run only:
`-o check_flag_rules__allow <rule-id>`, or `-o allow <rule-id>` on the task). Separate several ids
with commas. There is no way to allow every rule at once, and an id that is not an error rule is
itself an error. An allowed rule is still printed. The TUI only switches true/false flags, so there
the key has to be set in `cumulusci.yml`.

### Workspace

The workspace (`scenarios/<scenario_id>/cci_project/`) links most repo entries
to the repo and copies `scripts/` and `robot/`. Robot output
(`robot/rlm-base/results`) is linked to `scenarios/<scenario_id>/robot_results/`,
so each run (with its own `--run-id`) keeps its own Robot output, one
`<suite>_<timestamp>/` folder per suite run. That timestamp is the machine's local time; the
harness's own run and workspace stamps are UTC. Data loads run in a temp copy
of their plan and share only the output they keep beside it. Other steps that write into linked repo folders (the settings
files under `unpackaged/pre/2_settings/`, site XML patches, `unpackaged/post_ux/`) are not isolated yet.

## Before the first build

- **Start from the root of a regular `git clone`**, not a git worktree or a zip download.
- **Use a Python that has PyYAML.** `harness.py` stops with `No module named 'yaml'` without it. The
  `.venv` from [local installation, Step 6](local-installation.md#step-6--create-and-activate-a-virtual-environment-venv)
  has it: write `.venv/bin/python` where the commands say `python`. That changes only the Python that
  runs the harness. Activating the venv also puts its own `cci` first on `PATH`, and the build then
  uses that copy instead of the pipx one. If you installed CumulusCI in the venv and not with pipx,
  do activate it: the harness runs the `cci` it finds on `PATH`. The [Docker image](../../docker/README.md)'s `python` has PyYAML.
- **Log in to a Dev Hub and make it the default** ([local installation, Step 10](local-installation.md#step-10--authenticate-with-salesforce)).
- **Don't create the org first.** `run` creates its own scratch org with a generated alias, and does not
  take an org you already have. The report printed at the end shows the CCI alias
  under **Scenarios**, as ``(org `<alias>`)``. The Salesforce CLI alias is `rlm-base__<alias>`.
- **The org lasts one day.** Every shipped scenario except the two PDE profiles (`30`) sets `days` to `1`,
  and `--keep-orgs` only stops the harness deleting the org after a successful build. For longer, copy `scripts/build_harness/scenarios.json`,
  raise `days` on the scenario, and pass `--scenarios-file <copy>` to `run` and to `resume`.
- **Pass `--keep-orgs` to `resume` as well.** `resume` does not remember it from `run`, and without it a
  successful resume deletes the org.
- **It asks nothing.** `run` checks the feature flags and the setup (`validate_setup`), then creates the org
  and builds it, with no confirmation.
- **An interrupted build prints no report.** The run id that `resume` needs is then the newest folder name
  under `.harness/runs/`, and the alias is in its `scenarios/<scenario_id>/scenario_manifest.json`. With no
  `checkpoint.json` in that scenario folder, the build stopped before its first step ended: it can't
  resume, so start a new `run`. Before you commit anything, look at `git status`: a stopped step can
  leave changed files in the checkout.
  [Stopping a run](../../skills/build-harness/SKILL.md#stopping-a-run) has the details.

## Commands

### Run every scenario in the matrix

```bash
python scripts/build_harness/harness.py run
```

This creates one scratch org per scenario, leaving out the [profiles](#profiles), and, after each successful build, deletes it
with `cci org scratch_delete`. Pass `--keep-orgs` (to `resume` as well) to keep the orgs of
successful builds. Each shipped scenario creates a 1-day org, except the `pde` and `pde-dev-r1` profiles (30 days), and `--keep-orgs` does not
lengthen it.

`run --skip-validate` skips the `validate_setup` preflight that otherwise runs first for each scenario (a `resume` never repeats it).

### Run a subset

```bash
python scripts/build_harness/harness.py run --scenario ent-default --keep-orgs
```

Pass `--scenario` more than once to run several. To build one org you intend to use, run a
single scenario with `--keep-orgs`, and give it a larger `days` through a copy of the
scenario file passed as `--scenarios-file <copy>`.

### Profiles

A profile is a named set of flags for a kind of org. It is built only when you name it:

```bash
python scripts/build_harness/harness.py profiles
python scripts/build_harness/harness.py run --scenario ent-no-brand --keep-orgs
```

| Profile | Shape | What you get |
|---|---|---|
| `ent-no-brand` | `ent` | Every default capability and the qb sample products, with grey placeholder logos and unbranded pages |
| `ent-baseline` | `ent` | Platform features configured, plus the qb data. No custom pages, optional tools, quote approvals, document generation, sales rep persona or custom billing components |
| `ent-badger` | `ent-mfg` | The Badger brand, the manufacturing core (settings, fields, Apex, flows, access) and the manufacturing data in place of the qb samples, with the manufacturing parts of the pages, the Sales Agreement page, and the manufacturing document templates, account forecast, rebates and guided selling. The guided selling needs product search, so `index_and_search` is on too, which [changes how every product is listed and searched](../../datasets/search_index/README.md#index-and-search-index_and_search-flag-off-by-default) |
| `cdo-template` | `tfid-cdo` | The template org: the default content plus the template bundle and its app. Needs a dev hub that can create orgs from that shape's template |
| `pde` | `tfid-pde` | On 264 a build stops at step 3; `pde-dev-r1` builds to the end, with a different license baseline. A Partner Development Environment, without the custom billing components, kept for 30 days. Needs a dev hub that can create orgs from that shape's template. Build and resume it with `scripts/build_pde_dev_r1.sh`, which also reverts the files the build regenerates ([PDE org build](../../skills/pde-org-build/SKILL.md)) |
| `pde-dev-r1` | `dev-r1` | The `pde` profile on a standard Developer Edition scratch org instead of the snapshot. Needs a dev hub that can create orgs on the shape's instance. Build it with `SHAPE=dev-r1 scripts/build_pde_dev_r1.sh` |

`profiles` prints each one's flags and when it was last tested. For a build without the harness,
`profiles --show <id>` prints the flags as lines to put under `project.custom` in `cumulusci.yml`.

### Create an org from a snapshot

```bash
python scripts/build_harness/harness.py run --scenarios-file <copy> --scenario <scenario_id> --snapshot <Name> --keep-orgs
```

Creates the org from a scratch org snapshot of an earlier build and runs the repair flow
`prepare_snapshot_org` instead of `prepare_rlm_org`. It is for demos and test runs, and does not verify a build.
Pass the scenarios file and scenario the source build used. Snapshots of `ent` builds on instances
the dev hub chose refused every org, whether the build was on release 264 or 266. Snapshots of a
source on a shape that sets `instance` (such as `ent-r0`, which no scenario in `scenarios.json` uses)
worked. Instance targeting is not available on every dev hub, and these results come from one dev hub
and are not confirmed on another dev hub or release.
How to take the snapshot, what a snapshot loses, why an org from one fails and how to check the
result:
[build-harness skill → Start an org from a snapshot](../../skills/build-harness/references/snapshot-orgs.md#start-an-org-from-a-snapshot).

### Resume from checkpoint

```bash
python scripts/build_harness/harness.py resume --run-id <run_id> --scenario dev-default
```

A run started with `--scenarios-file` resumes with the same `--scenarios-file`, because resume reloads
the scenario from that file. This includes a `--snapshot` run built from a scenarios-file copy. Pass
`--keep-orgs` again to keep the org after a successful resume.

### Render report

```bash
python scripts/build_harness/harness.py report --run-id <run_id>
```

### Prune old run artifacts (opt-in)

```bash
python scripts/build_harness/harness.py prune --prune-older-than 7d
```

Optional prune can also run before `run` or `report`:

```bash
python scripts/build_harness/harness.py run --prune-older-than 7d
python scripts/build_harness/harness.py report --run-id <run_id> --prune-older-than 7d
```

`report` also (re)writes analysis artifacts and backfills
`build_provenance.json` for each scenario in that run.

### JSON output mode (AI-friendly)

```bash
python scripts/build_harness/harness.py run --format json
python scripts/build_harness/harness.py resume --run-id <run_id> --scenario dev-default --format json
python scripts/build_harness/harness.py report --run-id <run_id> --format json
```

### Launch the full-screen TUI

Fast path from project root:

```bash
./tui-cci
```

Manual path (after creating the venv as `tui-cci` does):

```bash
.harness/tui-venv/bin/python -m scripts.build_harness.tui
```

The wrapper creates and reuses a repo-scoped venv at `.harness/tui-venv`.
Use `--upgrade` to force a dependency refresh:

```bash
./tui-cci --upgrade
```

TUI behavior:

- Reads scratch org shapes from `orgs.scratch` in `cumulusci.yml`
- Provides a 4-step wizard (org shape → alias/days → flags/start → output)
- Reads default boolean feature flags from `project.custom`
- Groups and orders flags by `project.custom` comment headers and key order
- Shows inline per-flag descriptions from `project.custom` inline comments
- Applies flag changes as runtime-only overrides (no file writes to `cumulusci.yml`)
- Uses pill-style runtime toggles (`○ OFF` / `ON ●`) for boolean flag overrides
- Supports optional local settings with defaults in `scripts/build_harness/tui/settings.json`
  and user overrides in `scripts/build_harness/tui/settings.local.json`:
  - `default_org_shape`: preselect shape in Step 1
  - `theme_mode`: `auto`, `light`, or `dark`
  - `persistent_logging`: `true`/`false` to enable local run artifacts
  - `delete_org_on_failure`: `true`/`false` to control auto cleanup on failed runs
- Supports `Set Default Org` from Command Palette (`Ctrl+P`) to persist the currently highlighted/selected shape
- Auto-generates low-collision alias defaults as `<shape>-tui-<4char>`
- Separates scratch-org startup timing before top-level `prepare_rlm_org` steps:
  - runs `cci org scratch <shape> <alias> --days <n>` (register alias/config)
  - then runs `cci org info <alias>` (forces materialization/credential refresh)
  - then runs top-level `prepare_rlm_org` steps
- Runs top-level `prepare_rlm_org` steps with:
  - TUI runtime overrides materialized into a per-run `cci_project` so CCI subprocesses evaluate `when:` against the selected overrides
  - live `Total Elapsed` (freezes when run ends)
  - live per-step duration updates in the table
  - auto-scroll to newly started step rows
  - command output and pass/fail status
  - completion banner on success/failure/cancel
  - `Stop Build` button while running that switches to `New Build` after completion
- Leaving during a build (`Exit`, `Ctrl+Q`, a plain `kill` of the Python process, a closed terminal) stops the
  running step first and waits up to 30 seconds for it to clean up. If the step had to be killed, the exit screen or the
  terminal says so, and names the process and any copy of a data plan that still holds an access token
- On run failure, attempts scratch delete only when the org was created in that same run

## `when:` evaluation semantics

`harness/config.py::evaluate_when` uses a safe AST evaluator for the subset of
CCI `when:` expressions used by this repo:

- `project_config.project__custom__<flag>`
- `org_config.scratch`
- `org_config.name`
- `and` / `or` / `not` and parentheses
- `==` / `!=` with string or boolean literals

Unsupported expression forms are treated as `True` (fail-open) to match CCI's
defensive behavior and avoid silent step skips.

## Tests

Run the harness unit test suite from repo root:

```bash
.harness/tui-venv/bin/python -m pytest tests/build_harness/
```

The `.harness/tui-venv` venv is created automatically by `./tui-cci` on first run and
already contains all required dependencies. This is the recommended way to run the tests.

**Alternatively**, if you want to use your global (or project) Python environment
instead of the harness venv, install the TUI dependencies first:

```bash
pip install -r scripts/build_harness/tui/requirements.txt
python -m pytest tests/build_harness/ tests/txn_data_harness/
```

Python 3.11+ is required for harness/TUI tests and runtime (`StrEnum` is used by
`scripts/build_harness/tui/state.py`).

## Resume Behavior

The harness executes top-level `prepare_rlm_org` steps in order by reading `flows.prepare_rlm_org.steps` from `cumulusci.yml`.
A `--snapshot` run, and its resume, use `prepare_snapshot_org` the same way.

Each top-level step runs as its own `cci flow run <name>` or `cci task run <name>` command, which carries
none of the step's other settings. A top-level step that sets `options`, `ignore_failure` or `ui_options` is
therefore refused before any org is created or contacted: `run` and `resume` exit with `20`, and the TUI shows
a failed run with the same message. Put the step in a flow of its own that sets them, and run that flow from
the top level, as `purge_recycle_bin` does. CumulusCI ignores `ignore_failure` on a flow step, so set that one
on task steps only. The refusal goes by the key, not its value: `ignore_failure: false` or an empty `options:`
is refused too.

`run` reads the steps in `cumulusci.yml` and selects the scenarios before it creates the run folder, so after an
error there you can fix it and start again with the same `--run-id`. A wrong value inside a scenario
(`org_shape`, `days`, `flag_overrides`) is found later: if `.harness/runs/<run_id>/` exists, use a new id.

On each successful step, it writes `checkpoint.json`:

- `last_successful_step`
- `last_successful_target`
- `org_alias`
- `effective_flags`

If a step fails, `failed_step` and failure metadata are written. `resume` continues from the failed step.
If the harness itself is interrupted, `resume` continues from `failed_step` if the checkpoint has one,
otherwise from the step after `last_successful_step`; a run interrupted during its first step has no
checkpoint and cannot be resumed.

Ctrl-C, Ctrl-\, a plain `kill <pid>` of the harness and closing its terminal all stop it the same way. It sends one
interrupt to the running command and everything the command started, and waits up to 30 seconds for the
command to clean up. Then it kills whatever is left. Pressing Ctrl-C again does not cut the wait short.
If the command had to be killed, the harness says so at the end, in the log too, and names the process and what a
data load left behind. Without that message the stop was clean.
If much output still waited when the step had stopped, only the last 1,000 lines are reported, and the log says how many
were left out. The Build Manager's window also leaves out lines while a step prints faster than it can show them. Its log
files have those, unless `persistent_logging` is off.
The harness itself ends only when the terminal takes its last lines, so resume a terminal paused with Ctrl-S.
`kill -9` skips all of this: the command runs on alone. A data load works in a temp copy of its plan, so even a
killed one leaves the org's access token in the system's temp folder (`sfdmu_load_*`), never in the checkout.

A build started with `nohup` keeps running when the terminal closes. Commands run without access to the
keyboard, so one that asks a question gets no answer. Ctrl-Z pauses the harness only, not the running command.

Resume safety guard:

- resume is blocked when current scenario effective flags do not match checkpoint `effective_flags`

Before resuming, the harness probes the kept org with `sf org display` (45-second
timeout), never with CumulusCI. When display finds a usable org, the probe also runs one
query as the org (`SELECT Id FROM Organization`, same timeout), because display reads the
local authorization and still finds an org whose token was revoked. (The probe at the end
of a failed run skips the query: it only decides whether the org is gone, and a failed
query never means that.) The probe has four outcomes:

- `present`: resume continues.
- `missing` (no authorization, or the org is Expired or Deleted): resume is blocked with
  target `org_missing`, and the run cannot be resumed.
- `timeout` (`org_probe_timeout`) and `error` (`org_probe_failed`): the org may still
  exist, so resume is blocked but still recommended. Re-run `resume`; if it repeats,
  check `sf org list --all`. A failed query also gives `error`: if its message says the
  token was revoked or expired, log in to the org again under the same alias, then resume.

When `sf org display` fails for a reason other than an unknown alias, the probe also runs
`sf org list --all --skip-connection-status --json`. That list is not network-free: the
Salesforce CLI reads each scratch org's status from the dev hub, so the worst case is two
45-second waits per probe, and the probe runs at resume and again at the end of a failed
run. An alias missing from that list is not treated as a deleted org.

Do not check an org by hand with `cci org info`: for an expired scratch org CumulusCI
recreates the org under the same alias, which gives a new, unbuilt org. Use
`sf org display --target-org rlm-base__<alias> --json` instead.

Phase-1 resume scope is top-level `prepare_rlm_org` steps only. Nested sub-flow task-level resume is intentionally out of scope.

## Output Artifacts

Each run writes:

- `run_manifest.json` - run inputs and selected scenarios
- `run_summary.json` - status summary across scenarios
- `report.md` - human-readable report
- `agent_summary.md` - concise decision-oriented summary
- `compatibility_summary.json` - pass/fail matrix with failed signatures and flag involvement
- `dependency_summary.json` - observed step outcomes and failure predecessor hints
- `optimization_recommendations.json` - top slow steps ranked with effort/impact heuristics
- `scenarios/<scenario_id>/scenario_manifest.json`
- `scenarios/<scenario_id>/step_results.jsonl`
- `scenarios/<scenario_id>/checkpoint.json`
- `scenarios/<scenario_id>/build_provenance.json`
- `scenarios/<scenario_id>/scenario.log` - the output of every command; the `password` row of CumulusCI's org table is written as `<redacted>`, here and in the TUI's logs
- `scenarios/<scenario_id>/robot_results/` - Robot output of the scenario, one `<suite>_<timestamp>/` folder per setup-suite run, retries included (kept when the workspace is removed)

`build_provenance.json` includes:

- run-level provenance (`git_sha`, command, start time, `snapshot` when the org came from one)
- scenario identity (`scenario_id`, `org_alias`, `org_shape`)
- effective flags snapshot
- checkpoint summary
- `stamp_git_commit` event details and parsed stamp output (when present)

`report.md` includes:

- per-scenario compatibility status
- failed step signatures
- flag involvement summary
- dependency hints from observed failed-step predecessors
- optimization recommendations (slowest observed steps)

## Exit Codes

- `0` - success
- `10` - scenario/build failure
- `20` - harness configuration/validation error (`run_build` returns 20 for a failed flag check, a broken flag rule or step settings that can't be read or used; the TUI app ignores the return value)
- `30` - resume blocked (missing run/checkpoint/org, the org probe could not confirm the org, or the `project_root_flags` or `flag_rules` check failed)

## Agent Policy

The harness applies policy metadata in `run_summary.json` per scenario:

- `recommended_action`: `none`, `resume`, `rerun_full`, `manual_fix_required`
- `confidence`: `high`, `medium`, `low`
- `operator_message`: suggested next command

Failure classes are heuristic:

- `transient`: timeout/network/platform availability patterns
- `deterministic`: configuration/schema/validation patterns
- `unknown`: not clearly classified

For failed runs, orgs are kept by default so resume can continue from checkpoint.
Use `--keep-orgs` if you also want to keep successful orgs for debugging.
