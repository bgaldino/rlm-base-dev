# Isolated Docker builds

Choose **Isolated build** in [RLM Build Manager](../../scripts/build_harness/tui/README.md)
or run the commands below to build one scratch org or several in parallel.
You can keep using the [local harness](build-harness.md#before-the-first-build)
for a single build without Docker.

Jump to [building one org](#build-one-org-from-the-command-line), [monitoring](#monitor-or-reconnect), [recovery](#resolve-failures) or [cleanup](#clean-up-an-isolated-build).

## What runs where

- The host captures a private snapshot for each job, checks the Dev Hub and
  creates the scratch org. It verifies the org ID and Hub registration, keeps
  the login and sends only that scratch login to the worker.
- Each worker runs the harness in its own Docker container with a writable
  checkout. It receives no Dev Hub credentials or shared CLI directories.
  Worker cleanup leaves the Salesforce org in your host CLI.
- Each job keeps its settings, logs and receipts under `~/.rlm-builds/runs/`
  by default. Run only trusted code and images. Keep these files private,
  especially raw logs, browser output and snapshots with local edits.

## Set up once

Use a Git clone or registered linked worktree (not yet verified live). Start in its root. On macOS
or Linux you need Bash, Git, Python with PyYAML (3.13 recommended), Salesforce CLI, Docker CLI and a
local Docker engine. On Windows run everything inside WSL2, including Git and
Salesforce authentication. Native Windows shells are unsupported.

The standard RLM image supplies CumulusCI, SFDMU, Chromium and browser
automation. You need a [Dev Hub with the required entitlements](local-installation.md#prerequisites)
and CLI support for transferring the new scratch login via standard input. Sign in to the intended Hub if necessary with
`sf org login web --alias my-build-hub`. Leave other defaults unchanged.

Create a private job folder outside Git and make it available to Docker at the
same absolute path. The last two commands set up Python for CLI use. Skip them
if you already have PyYAML or only use `./tui-cci`, which sets up its own environment.

```bash
git --version
python3.13 --version
sf --version
docker context ls
mkdir -p "$HOME/.rlm-builds"
chmod 700 "$HOME/.rlm-builds"
python3.13 -m venv "$HOME/.rlm-builds/venv"
"$HOME/.rlm-builds/venv/bin/python" -m pip install PyYAML
```

### Choose and size an engine

A Docker context selects an engine. Use the same one for image setup, checks
and launch. Each engine has its own images and workers. Use a local Unix socket
and Linux containers. Remote SSH and TCP contexts are rejected.

| Environment | Setup and sizing |
|---|---|
| Docker Desktop on macOS or Linux | Start Docker Desktop. Set CPU, memory and disk in [Settings → Resources](https://docs.docker.com/desktop/settings-and-maintenance/settings/). Ensure the job folder is shared. |
| Native Docker Engine on Linux | Start the local daemon. Use the host's available resources and check bind-mount permissions. No separate VM is needed. |
| Docker Desktop with WSL2 | Enable [integration for your distribution](https://docs.docker.com/desktop/features/wsl/). Set resource limits in [WSL settings](https://learn.microsoft.com/en-us/windows/wsl/wsl-config). Keep the clone and jobs in the Linux home directory. This route has not been live-tested here. |
| Colima on macOS or Linux | Use an existing Docker profile or [create a dedicated profile](#colima-and-worker-mounts). Allocate resources when starting the profile. |

Each worker needs 2 CPUs and 4 GiB **as reported by Docker**, up to four
workers per engine. A paused or retained worker occupies a slot.
Allow 2 GiB extra per VM and leave enough memory for the host.

| Simultaneous workers | Suggested VM allocation |
|---|---|
| 1 | 2 CPUs, 6 GiB |
| 2 | 4 CPUs, 10 GiB |
| 3 | 6 CPUs, 14 GiB |
| 4 | 8 CPUs, 18 GiB |

The harness never starts, stops or resizes a VM. See [mount permissions and other engines](#worker-mounts-and-other-engines).

### Choose a Hub and shape

Start with `ent` for an unpinned Enterprise scratch org. A shape such as `ent-r1`
requests a particular instance. For a pin the coordinator checks that the Hub can set
`ScratchOrgInfo.Instance` and has an active scratch org on the requested instance.
This evidence cannot guarantee another successful signup. With no matching history,
choose an unpinned shape or, if you know the pin works, pass
`--allow-unverified-instance` to both `check` and `run`. It cannot bypass a missing
or non-writable field. A shape is never silently changed.

### Shell setup

In each terminal set `RLM_DEV_HUB` to your Dev Hub alias and `RLM_DOCKER_CONTEXT` to the intended
[Docker context](https://docs.docker.com/engine/manage-resources/contexts/).
Adjust `RLM_BUILD_PYTHON` if using an existing Python environment.
Keep the variables local to this shell. No `export` is needed and the commands
leave your global CLI settings unchanged.

```bash
RLM_BUILD_PYTHON="$HOME/.rlm-builds/venv/bin/python"
RLM_DEV_HUB=my-build-hub
docker context ls
RLM_DOCKER_CONTEXT=$(docker context show)
# RLM_DOCKER_CONTEXT=colima-rlm-builds  # Uncomment to use the optional Colima profile
isolated_build() { "$RLM_BUILD_PYTHON" -m scripts.build_harness.isolated "$@"; }
isolated_job_path() { "$RLM_BUILD_PYTHON" -c 'import json,sys; print(json.load(sys.stdin)["job_dir"])'; }
docker context inspect "$RLM_DOCKER_CONTEXT" --format '{{.Endpoints.docker.Host}}'
```

Check that the endpoint starts with `unix:///` and points to the intended
local engine before continuing.

```bash
docker --context "$RLM_DOCKER_CONTEXT" info --format '{{.OSType}} / {{.NCPU}} CPUs / {{.MemTotal}} bytes'
sf org list limits --target-org "$RLM_DEV_HUB"
```

If the selected daemon lacks a current RLM image, build it from the trusted clone.
Use the repository's existing Dockerfile. Alternatively use an installed, trusted
published image with the worker entrypoint. Find its tag or ID using
`docker --context "$RLM_DOCKER_CONTEXT" image ls --no-trunc`.

```bash
# Only if you need a new image
docker --context "$RLM_DOCKER_CONTEXT" build -f docker/Dockerfile -t rlm-base:latest .
```

If you built a local image with a [custom UID](#worker-mounts-and-other-engines),
substitute its tag below. Resolve the installed image to a fixed ID.

```bash
RLM_WORKER_IMAGE_ID=$(docker --context "$RLM_DOCKER_CONTEXT" image inspect rlm-base:latest --format '{{.Id}}')
printf '%s\n' "$RLM_WORKER_IMAGE_ID"
```

`doctor` checks CLI access, Docker, the image and Hub capacity without creating
an org. It also refreshes existing local quota reservations. Only `doctor`
allows the context and image to be omitted here. It uses
the automatic context and local image lookup. Both `check` and `run` require an
explicit context and a full image ID.

```bash
isolated_build doctor --context "$RLM_DOCKER_CONTEXT" --image "$RLM_WORKER_IMAGE_ID" \
  --dev-hub "$RLM_DEV_HUB" --format json
```

Check `result.context` and `result.image_id`. For two simultaneous jobs on
one Hub, look for at least 2 in each of `worker_slots`, `active_remaining`
and `daily_remaining`. A successful check can still report zero slots.
For multiple Hubs, check each Hub against its own job count and the engine
against the total concurrent workers. If the image is missing, verify you
built it on this context. If worker slots are low, check retained jobs before
resizing. Inspect engine storage with `docker --context "$RLM_DOCKER_CONTEXT" system df` and
host storage with `df -h "$HOME/.rlm-builds"`.

## Start in Build Manager

Run `./tui-cci` and choose **Check setup**. For **Isolated build**, set the Dev
Hub, build profile and days. Use **Add** or **Duplicate** for parallel jobs.
Review each commit, local edits, flags and alias under **Check and review**.
Only the final creation button starts signup. See the [Build Manager controls](../../scripts/build_harness/tui/README.md#optional-isolated-runs)
for image overrides, verification and progress.

## Build one org from the command line

`prepare` captures the selected commit, configuration, profiles and overrides
offline. It includes the trusted launcher's harness and adoption code so that
older source revisions can use the same signup safeguards.
The example builds an unpinned Enterprise org for seven days. Use
`--host-alias billing-test` to choose your own unique alias.

```bash
RLM_JOB_DIR=$(isolated_build prepare --source . --scenario ent-default --shape ent \
  --dev-hub "$RLM_DEV_HUB" --days 7 | isolated_job_path)
printf 'Keep this job path for later: %s\n' "$RLM_JOB_DIR"
cat "$RLM_JOB_DIR/job.json"
cat "$RLM_JOB_DIR/effective-flags.yml"
RLM_ORG_ALIAS=$("$RLM_BUILD_PYTHON" -c 'import json,sys; print(json.load(open(sys.argv[1]))["sf_alias"])' "$RLM_JOB_DIR/job.json")
isolated_build check --context "$RLM_DOCKER_CONTEXT" --image "$RLM_WORKER_IMAGE_ID" \
  --workers 1 --format json "$RLM_JOB_DIR"
```

`check` validates the captured inputs and scratch-only configuration, then reads
live Hub and Docker state. A `ready` result reserves no capacity. Only continue
after reviewing the captured settings and image. `run` repeats admission.

```bash
isolated_build run --context "$RLM_DOCKER_CONTEXT" --image "$RLM_WORKER_IMAGE_ID" \
  --workers 1 --allow-create --format json "$RLM_JOB_DIR"
```

Keep Docker and the terminal running or [launch with `--detach`](#monitor-or-reconnect).
After a `passed` result, confirm the saved evidence and host login, then open
the org using its explicit Salesforce alias.

```bash
isolated_build verify "$RLM_JOB_DIR" --format json
sf data query --target-org "$RLM_ORG_ALIAS" --query 'SELECT Id, InstanceName FROM Organization'
sf org open --target-org "$RLM_ORG_ALIAS"
```

### Hub capacity and command results

With `--format json`, read `result` if `ok` is true. Otherwise inspect
`error.code`, `error.type` and `error.message`. An error can also include
`results`, `job_key`, `next_command` and `capacity`.
Once a worker harness has finished, each job row carries its `exit_code`. A
row with status `failed` and `exit_code` 20 or 30 is a refusal by the worker
harness, such as a blocked resume, not a failed step. A detached job keeps this code in its final record, and `status` shows it (`failed (exit 20)`). A mix of refusals and other failures exits 10.

| Exit code | Meaning |
|---:|---|
| 0 | Success |
| 4 | At least one build paused and all others passed or paused |
| 10 | Failed or mixed job outcomes; `status --wait-for` reached its `--timeout` before the requested status |
| 20 | Validation error; `prune --force --apply` without `--confirm` in JSON mode or without a terminal (`confirmation_required`, see below); every unsuccessful job's worker harness rejected its configuration (worker exit 20) |
| 30 | Resume blocked, by the job state or because every unsuccessful job's worker harness refused to resume from its checkpoint (worker exit 30) |
| 40 | Hub capacity full |
| 50 | Recovery, detached or cleanup state needs attention |
| 130 | Interrupted (Ctrl-C or SIGTERM); the command unwinds its workers before exiting |

For `prune --force --apply`, run the forced preview first and pass its confirmation token with
`--confirm`. Without a terminal, or with `--format json`, the command exits 20 with
`confirmation_required` instead of prompting, and removes nothing.

For `hub_full`, inspect `error.capacity` for `active_remaining`, `daily_remaining`,
`requested`, `pending` and `limiting` (active, daily or both). Wait for capacity.
Deleting an org may free an active slot after propagation. It never restores
daily signups. Avoid automatic retries or deleting unrelated orgs.

Salesforce documents a [five-minute delay in limits accuracy](https://developer.salesforce.com/docs/platform/api-rest/guide/resources-limits.html).
The first successful limits observation after confirmation starts a reservation
window of five minutes plus one second for timestamp precision. A later limits
observation releases the reservation after that window. Counter decreases, worker
disposal and the host clock cannot release it. A short run may finish while its
reservation remains; run `doctor` after the window before pruning the job.
Admission for another job also refreshes reservations. An unresolved signup never
ages out; inspect and recover its original request. Reservations coordinate this
host's builds; other clients can still consume allocation between a check and creation.

## Add a second build when needed

Prepare independent jobs. Replace the example worktree path (linked worktree: not yet verified live) and second Hub alias.
Omit `--include-local` to build only committed files. Use `--ref` for a local branch,
tag or commit. Review eligible untracked files before including local edits.
The command does not fetch remotes or switch your branch.

```bash
RLM_SECOND_DEV_HUB=another-hub
RLM_FIRST_JOB_DIR=$(isolated_build prepare --source . --ref main --scenario ent-default \
  --shape ent --dev-hub "$RLM_DEV_HUB" | isolated_job_path)
RLM_SECOND_JOB_DIR=$(isolated_build prepare --source ../pricing-worktree --include-local \
  --scenario ent-default --shape ent --dev-hub "$RLM_SECOND_DEV_HUB" \
  --flag large_stx=true --days 5 | isolated_job_path)
isolated_build check --context "$RLM_DOCKER_CONTEXT" --image "$RLM_WORKER_IMAGE_ID" \
  --workers 2 --verify "$RLM_FIRST_JOB_DIR" "$RLM_SECOND_JOB_DIR"
isolated_build run --context "$RLM_DOCKER_CONTEXT" --image "$RLM_WORKER_IMAGE_ID" \
  --workers 2 --allow-create --verify "$RLM_FIRST_JOB_DIR" "$RLM_SECOND_JOB_DIR"
```

Pass both job directories to `watch` or `logs` to monitor them together.
`--workers` defaults to 2 and accepts 1–4. `--signup-workers` defaults to 4,
also accepts 1–4 and is capped by `--workers`. Launch jobs separately to select
different engines or verification profiles. Each invocation controls its own
concurrency. Aliases of the same Hub share capacity.

## Monitor or reconnect

To leave the terminal after launch, add `--detach` to the reviewed `run`
command. You can use this option with `recover` and `resume` too. A
`submitted` result means an independent coordinator acknowledged the jobs.
The coordinator repeats admission before creating orgs. Keep Docker and the
host running. Check for admission failures or a stale monitor using `status`.

In another terminal repeat [shell setup](#shell-setup) and set `RLM_JOB_DIR` to the
saved absolute path. `status` lists recent isolated jobs without Docker.

```bash
isolated_build status
isolated_build status "$RLM_JOB_DIR"
isolated_build status "$RLM_JOB_DIR" --wait-for terminal --timeout 300 --format table
isolated_build timeline "$RLM_JOB_DIR"
isolated_build timeline --task publish_community "$RLM_JOB_DIR"
isolated_build watch --steps "$RLM_JOB_DIR"
isolated_build watch --follow "$RLM_JOB_DIR"
isolated_build logs --follow "$RLM_JOB_DIR"
```

- `watch` shows steps, retries, elapsed time and resources. Use `watch --steps`
  to find the step number for your revision. The numbers in examples are illustrative.
- `logs` shows selected events. Ctrl-C ends a follow command safely. Use
  `timeline` or **Isolated builds → Details** for task observations. Filter
  by `--step`, `--attempt` or `--task`. Check the flow too when a task repeats.
- An `observed` task interval measures time between markers. Only a command with
  a recorded outcome can show success or failure. Older snapshots can lack
  events. Check actual deployed state in Salesforce.
- Elapsed time includes waiting. Active time covers measured work, including
  signup and retries. A stale activity timestamp can mean a quiet log.
  Compare the heartbeat and sample age before initiating recovery.
- `status --wait-for` limits how long an observer waits. The coordinator's
  `--timeout` defaults to 10,800 seconds per harness invocation. A timeout or
  Ctrl-C in that foreground coordinator detaches monitoring. The worker can
  keep running. Reconnect using the original context for monitoring,
  verification and cleanup.

```bash
isolated_build recover --context "$RLM_DOCKER_CONTEXT" "$RLM_JOB_DIR"
```

## Pause at a step and resume

Choose a top-level step in the captured `prepare_rlm_org` before the final
step. Set `stop_after_step` in the profile or pass `--stop-after-step N` at
preparation. Explicit CLI values override defaults. `--no-stop-after-step`
clears the setting. Match options on `check` and `run`. Overrides apply to
all jobs on that command.

For an active build, choose **one** of these actions. A request waits for
the harness. It cannot interrupt a stuck task or undo writes.

| Action | Command |
|---|---|
| Cancel an admitted job before checkout | `isolated_build cancel --context "$RLM_DOCKER_CONTEXT" "$RLM_JOB_DIR"` |
| Pause after the current top-level step | `isolated_build stop --context "$RLM_DOCKER_CONTEXT" "$RLM_JOB_DIR"` |
| Schedule a pause after `prepare_tax` (step 12 in this example) | `isolated_build stop --context "$RLM_DOCKER_CONTEXT" --after-step 12 "$RLM_JOB_DIR"` |
| Clear the pending request | `isolated_build stop --context "$RLM_DOCKER_CONTEXT" --clear "$RLM_JOB_DIR"` |
| Continue a confirmed pause | `isolated_build resume --context "$RLM_DOCKER_CONTEXT" "$RLM_JOB_DIR"` |

Wait for `paused` and verified host access. Skipped steps count as boundaries.
A paused worker holds a slot. Resume continues at the next unprocessed step.
An earlier manual pause leaves a later configured stop in place. Use
`resume --no-stop-after-step` to clear it when continuing. A consumed pause stays cleared
even if a resumed attempt fails. Older revisions without pause support can
still build normally.

## Resolve failures

The host waits up to 60 minutes for a scratch definition with a `template`
(including `tfid-pde`) and 10 minutes otherwise. This is separate from the
build timeout. During `signup`, the CLI and dashboard show elapsed signup time.
If the Hub leaves the edition blank, the harness checks the scratch org's own
`OrganizationType` and verifies the org ID again.

A definitive local validation error releases the reservation. If the Hub reports a terminal signup rejection, the worker is released and its reservation follows the normal limits propagation window. An ambiguous response keeps the reservation.

If signup was verified but worker adoption failed, restore Docker access and run `recover` on that job. It retries adoption and launch against the original org.

If signup times out, check `status` and the original Hub before requesting
another org. For an unresolved signup with a retained worker, choose one path
**before** running recovery. Both paths check the original alias, Hub record,
creation time, duration and expiration. Neither submits a second signup.

- To start the original build, confirm the scratch org matches your request.
  Get its 18-character ID with `sf data query --target-org "$RLM_ORG_ALIAS" --query "SELECT Id, OrganizationType FROM Organization"`.
  Run `isolated_build recover --context "$RLM_DOCKER_CONTEXT" --continue-signup "$RLM_SCRATCH_ORG_ID" "$RLM_JOB_DIR"`
  after setting `RLM_SCRATCH_ORG_ID` to that ID. This works only before the first build attempt and preserves
  the planned pause. It also needs the signup request id the job saved when the create reply arrived; without one it refuses and launches nothing, and `status` recommends only the next path. A mismatch leaves the signup unresolved.
- To retain the host login and release the unused worker, run
  `isolated_build recover --context "$RLM_DOCKER_CONTEXT" "$RLM_JOB_DIR"`. Once released, a job
  without a checkpoint cannot start or resume.

If the original alias is unavailable, the signup stays reserved pending
reconciliation. If Salesforce CLI provided an incomplete signup ID, use
`sf org resume scratch --job-id "$RLM_SIGNUP_ID" --wait 60` on the host first.
Set `RLM_SIGNUP_ID` only to the request ID for this job. The most recent signup may belong
to another parallel job.

| What you see | Next action |
|---|---|
| Admission rejected | Check Hub, shape, quota, image and daemon resources. Correct the environment and retry an unused job. To change inputs, prepare a new job. |
| `not_started` | A retained worker paused the queue. Run the unused job once a slot is available. |
| `failed` with confirmed no creation and a disposal time | The worker was removed. Keep the evidence and prepare a replacement job. Other jobs keep running. |
| `failed` with a checkpoint and verified host login | Repair the cause on that scratch org, verify the fix, then use `resume` below. |
| `recoverable` or `cleanup_failed` | Restore the same context and CLI access. Use `recover` to retry monitoring, verification or cleanup. Inspect the evidence if creation is uncertain. |
| Job already in use | Use `watch` to follow its existing coordinator. Wait for that job to release its lock before resuming. |

```bash
isolated_build resume --context "$RLM_DOCKER_CONTEXT" "$RLM_JOB_DIR"
```

Resume keeps the original scratch org, flags and checkpoint. Use a separate disposable
project copy for repairs. Running Salesforce commands inside the sealed `source/`
can write local state and invalidate the snapshot. A change to source, Hub or flags
requires a new job. A failed sibling can be resumed while the rest of the batch runs.
The original batch result still describes its own attempt.

If a launch times out, check `status`. When `cleanup` is offered it can prevent
a delayed start. If the worker started, use `recover` to collect the result.
Keep Docker available until the workers have been released.

## Choose what to verify

Every successful isolated build checks scratch identity, decision tables and
search readiness before releasing the worker. **Verify** adds feature checks.
It starts off. In the TUI, turn it on and pick a named profile. To run only
chosen checks, use `--verify-check` on the command line.
The batch shares one list of checks, evaluated against each job's own flags.

| Selection | What it reads |
| --- | --- |
| `enhanced` (default for `--verify`) | Estimated tax fields, large transaction fields and assignments, asset lifecycle fields and active flows, conditional partner tax grants |
| `portals` | Billing and PRM network names, paths and statuses, plus the PRM bundle permission set |
| `comprehensive` | Both sets of checks plus the Billing UI permission set |
| `--verify-check` (command line only) | Only the checks you name |

An omitted override inherits the project and profile settings. Missing or
non-boolean inputs to a selected check fail validation before signup. A flag
outside the selection adds no probe.

| Inputs | Expected result |
|---|---|
| Billing or Billing Portal off | Billing network absent |
| Both on | `UnderConstruction` for the template, `Live` with `billing_portal_deploy` |
| `prm` on | PRM network `UnderConstruction` or `Live`. The bundle permission set requires `prm_exp_bundle` and `tso` too |
| PRM partner tax grants | Also require `quote_est_tax` and `tax`. Missing prerequisites produce a recorded skip |

A network status confirms publication state only. Test customer access and
site content separately. See [PRM feature flags](../../unpackaged/post_prm/README.md#feature-flags).

Use `verification-profiles` to list available profiles and check IDs. A named
profile or individual check also turns verification on. Use the same options
on `check` and `run`. The preview does not persist options.

```bash
isolated_build verification-profiles --format json
isolated_build check --context "$RLM_DOCKER_CONTEXT" --image "$RLM_WORKER_IMAGE_ID" \
  --verify-profile portals "$RLM_JOB_DIR"
isolated_build run --context "$RLM_DOCKER_CONTEXT" --image "$RLM_WORKER_IMAGE_ID" --allow-create \
  --verify-profile portals "$RLM_JOB_DIR"
```

For a custom selection, repeat `--verify-check` instead of supplying a profile.
To reuse checks against a local build or another authenticated org, supply the
Salesforce CLI alias (`RLM_ORG_ALIAS`) and that build's `scenario_manifest.json`, `job.json` or
`effective-flags.yml`. This read-only command needs no worker. It writes a new
receipt under `~/.rlm-builds/verification/` and leaves build results unchanged.

```bash
isolated_build verify-org --target-org "$RLM_ORG_ALIAS" --flags "$RLM_JOB_DIR/job.json" \
  --verify-check billing_portal --verify-check billing_ui --format json
```

See [adding a profile or check](../../skills/build-harness/references/implementation-notes.md#add-a-read-only-check)
to extend the catalog. The host saves the selection in `live.json` and stages
expectations before signup. Resume and recovery reuse that selection.
A mismatch retains the worker for investigation. `verify "$RLM_JOB_DIR"` checks receipts
and login access without repeating the feature probes.

## Control snapshot size

The [exclusion list](../../config/isolated-build-excludes.txt) applies to
both the commit and local edits. Exclusions reduce checkout size but the
shallow Git database still holds the commit's blobs. Never rely on exclusions
to hide credentials. Workers write to independent copies, using copy-on-write
where supported.

Copy the default list before editing. `--exclude-file` replaces it for a new
job. Keep runtime inputs such as `skills/`, `scripts/`, `robot/`, `config/` and
the shape definition. Use `prepare --full-source` if needed. Privacy and
generated-output safeguards still apply.

```bash
cp config/isolated-build-excludes.txt "$HOME/.rlm-builds/my-excludes.txt"
# Edit your copy, then prepare a new job.
isolated_build prepare --scenario ent-default --dev-hub "$RLM_DEV_HUB" \
  --exclude-file "$HOME/.rlm-builds/my-excludes.txt"
```

After a successful verified build from a commit, worker release also removes
`source/` and any compatibility `runner/` copy. Keep the commit reachable in
Git to reproduce it. Jobs with `--include-local`, failed jobs and paused jobs
retain their snapshots.

## Find the evidence

| Under the job directory | Use |
|---|---|
| `job.json`, `effective-flags.yml`, `scenario.json` | Revision, captured edits, shape, Hub, alias, days and final configuration |
| `lifecycle.jsonl`, `.telemetry_state.json` | Coordinator phases, observed duration, heartbeat and freshness of log activity and resource samples |
| `work/.harness/runs/<run_id>/scenarios/<scenario_id>/task-events.jsonl` | Per-attempt task observations and conditional decisions, without raw log lines |
| `submission.json`, `reconnect.json` | Acknowledgment and outcome of a detached launch or a later resume or recovery |
| `live.json`, `events.jsonl`, `metrics.jsonl` | State, selected log events, CPU and memory evidence |
| `.readback/` | Optional feature expectations staged before launch and comparison receipts |
| `work/.harness/runs/<run_id>/` | Reports, checkpoint, scenario log, Robot results and step records |

## Clean up an isolated build

Start with `isolated_build status "$RLM_JOB_DIR" --format json`. Review the job's
`host_alias`, `actions` and `disposed` fields. A disposed worker has already been
released. Its Salesforce org can still be active.

| What you want to release | What to do | What remains |
|---|---|---|
| A pending signup reservation | Use `cancel` when listed, before checkout starts | The saved job and its source |
| A Docker worker | Successful builds release it automatically. For a failed or paused build, use `isolated_build cleanup --context "$RLM_DOCKER_CONTEXT" "$RLM_JOB_DIR"` only if listed and you have finished investigating | Host login, org, source, reports and logs. Resume is no longer possible |
| A scratch org | Let it expire or preview `delete-org` and confirm the exact alias | Local job evidence. Deletion does not restore daily signups |
| Old source snapshots and logs | Preview `prune`, then apply after reviewing every eligible path | Other jobs, Docker resources and Salesforce orgs |

Workers use temporary credential storage. Their removal discards it. A worker
that exits or is killed is removed with it, and its temporary files, including
data plans that hold an org access token during a load, are kept in memory.
Investigate a failed build from the job folder, not a stopped container. The shared
Docker image, VM, host Dev Hub login and other projects are outside job cleanup.
Never run a Docker-wide prune to clean up a build.

### Retire one org early

Do this **before** pruning its job folder. The saved identity is required for
verification. The command checks the original Hub and released job, then
previews the target. It refuses an uncertain signup or changed alias.

```bash
isolated_build delete-org "$RLM_JOB_DIR" --format json
```

Only if you want to permanently delete this org, set `RLM_ORG_ALIAS` to the reviewed
`host_alias` and run the confirmation separately. The command checks the Hub
for a matching deleted record. If deletion is unconfirmed, check the original
Hub before trying anything else.

```bash
isolated_build delete-org "$RLM_JOB_DIR" --confirm-alias "$RLM_ORG_ALIAS" --format json
```

### Remove old local files

`prune` covers private job directories owned by you under
`~/.rlm-builds/runs/`, including batches nested up to two folders deep.
Jobs stored elsewhere are outside its scope. The default minimum age is 30 days
from preparation, cancellation, submission failure or worker disposal.

```bash
isolated_build prune --format json
```

Review `eligible` and `skipped`. Eligible jobs were never launched or have
a released worker and a confirmed outcome. A created org requires a verified host
login. A definitive rejection becomes eligible after its reservation settles. Normal pruning skips pending claims, active locks, ambiguous outcomes and resumable jobs. Save anything you need before applying. The command rechecks
eligibility and deletes **all** qualifying job directories, including source,
logs and receipts. Compare `removed` with the preview.

```bash
isolated_build prune --older-than-days 30 --apply --format json
```

### Force cleanup of inactive jobs

Use `--force` to discard an inactive job at any age, including a paused,
failed or unresolved build. **This permanently gives up resume and recovery.**
It removes the job folder, local edits captured there, logs, receipts, any
matching idle worker and its credentials, and the job's signup reservation.
An unresolved signup might still consume Hub capacity. Check the Hub first
if you need that org. Salesforce orgs, host logins and the original project
folder are left alone.

Preview one job with its exact directory from `prepare` or its path relative
to `~/.rlm-builds/runs/`. Repeat `--job` for more jobs. An unknown path
rejects the whole selection.

```bash
isolated_build prune --force --job "$RLM_JOB_DIR" --format json
```

Review `result.warning`, `result.jobs` and `result.skipped`. Each selected job
shows its status and whether a worker or reservation will be released. Active
jobs stay protected even when monitoring has disconnected. If Docker cannot
confirm that a worker is idle and belongs to this job, restore access to its
recorded Docker context and preview again. The worker is looked up by its
`rlm-build-*` container name. It counts as gone only when the whole engine answer is that
this container does not exist. An unreachable engine, an error or an
ambiguous answer leaves the worker unknown, and the job is skipped as
`worker_inactivity_unverified`. A name lookup cannot tell which engine started
the worker; see [known limitations](#known-limitations).

In an interactive terminal, the following command shows the preview and asks
you to type its confirmation token before deleting anything.

```bash
isolated_build prune --force --job "$RLM_JOB_DIR" --apply
```

For scripts, set `RLM_PRUNE_CONFIRMATION` to the reviewed `result.confirmation` value explicitly.
A change in eligible jobs or their recorded state invalidates the token.

```bash
isolated_build prune --force --job "$RLM_JOB_DIR" \
  --apply --confirm "$RLM_PRUNE_CONFIRMATION" --format json
```

Omitting `--job` includes **all inactive jobs**, even recently prepared jobs.
Preview that selection with `isolated_build prune --force`. Add
`--older-than-days 7` to keep the last week. Use the same selection when applying.

### Clean up standalone verification receipts

Each `verify-org` invocation saves a private receipt under
`~/.rlm-builds/verification/`. Checks against the same alias keep separate
receipts. The input flags are temporary. A read-back can contain org and user
identifiers, so keep these files private.

Preview completed receipts at least 30 days old with
`isolated_build prune --verification`. Add `--apply` to remove them.
Use `--older-than-days 60` to keep a longer history. This option runs separately
from job cleanup and cannot be combined with `--job` or `--force`.

## Known limitations

These gaps are known and not yet closed. The first applies to isolated and
local harness builds, the second and third to isolated builds only, and the
fourth to local harness builds only.

- **The org identity check has a gap before each step.** The harness checks,
  before each step, that CumulusCI's registration for the alias still names the
  org this build signed up. CumulusCI looks the org up again when its own
  command starts. A registration changed between the check and that lookup is
  caught only at the next step, and for the final scratch org delete it is not
  caught at all. The check compares the `Organization.Id` that CumulusCI has
  stored, not the username the Salesforce CLI uses for the org.
- **A forced prune or a cleanup finds a worker only by its container name.** If the Docker
  context is repointed at a different engine, the lookup there reports the
  worker absent, so `prune --force` or `cleanup` can remove the job folder of a worker still
  running on the original engine. That folder holds the worker's writable bind
  mount and its scenario file, so the worker can lose its inputs and never write its
  exit marker. No scratch org delete is sent: the org is left for you to delete. `cleanup`
  then also drops the checkout. A renamed `rlm-build-*` container is missed the same way,
  so do not rename them. After such a prune, look for a leftover `rlm-build-*` container on
  the original engine and remove it yourself. The opposite case also holds: a container
  at the worker's name that carries the job's run and owner labels (one recreated from the
  worker's configuration, say) is taken for the worker, and `prune --force` and `cleanup`
  remove it.
- **A `cci` behind a version-manager shim may need `RLM_CCI_PYTHON`.** The registration check
  runs with the Python behind the `cci` on `PATH`. When `cci` is a pyenv shim, the `python3`
  beside it can resolve to a version without CumulusCI, and a run or resume then stops at
  `org_binding_unconfirmed`. Set `RLM_CCI_PYTHON` to the interpreter that has CumulusCI.
- **Docker restarts and engine changes are not handled.** A Docker daemon or VM
  restart, or a change of engine behind the context, may fail a build. Recover
  or rebuild it; the harness does not try to follow the worker.
- **A configured scratch org left by an unreadable signup needs a person.** This
  applies to local harness builds only: isolated workers always adopt their org
  with `--adopt-scratch-id`, and their registrations deliberately omit
  `config_file`. When the org's `Organization.Id` cannot be read after signup,
  a local build stops with `org_identity_unrecorded` and keeps the org. The
  harness cannot adopt or delete it: adoption refuses a registration that
  carries a `config_file`, and the local harness's registrations do. The manual delete in
  [Replace a scratch org and rebuild](org-operations.md#replace-a-scratch-org-and-rebuild)
  acts on whatever org the alias names when you run it. It assumes the alias
  still names the org this build signed up, which nothing recorded can confirm.
  Before you delete, check with `sf org display` that the org's username and
  creation time match this build.

## Colima and worker mounts

Skip this section if you already have a local Docker engine. Install Colima and
the Docker CLI, check `colima list` and create the private job directory from
[one-time setup](#set-up-once).
These [Colima start options](https://www.colima.run/docs/commands/) create
a profile for two workers without changing the selected Docker context.
Adjust CPU and memory for [your concurrency](#choose-and-size-an-engine).

```bash
colima start rlm-builds --runtime docker --activate=false \
  -c 4 --memory 10 --mount "$HOME/.rlm-builds:w"
docker context ls
```

For later starts use `colima start rlm-builds --activate=false`. Use
`colima stop rlm-builds` only after every worker has been released. Stopping
a VM removes its workers and their temporary credentials, even for paused jobs. To resize, first
release the workers, stop the profile, then start it with the new CPU and
memory settings. Recheck capacity afterwards.

### Worker mounts and other engines

The worker must read its scenario and write the private checkout before
the host requests a signup. On native Linux compare `id -u` with the image
default of 1000. The image build fails if another image user already has the requested UID. For a different non-root UID on standard bind mounts,
use the [guide's shell setup](#shell-setup)
and build a local tag from the repository root.

```bash
docker --context "$RLM_DOCKER_CONTEXT" build --build-arg RLM_UID="$(id -u)" -f docker/Dockerfile -t rlm-base:local .
```

Use `rlm-base:local` when resolving the image. On Docker Desktop or a rootless
daemon, check ownership mapping and file sharing if worker setup fails.
Keep the private job directory at mode 0700.

Other backends need Linux containers, a local Unix socket, writable mounts,
resource limits, temporary filesystems and Docker inspection, process listing
and execution commands. Try one disposable job before increasing concurrency.
