# Isolated Docker builds

Use this workflow to build in isolated Docker workers while keeping Dev Hub credentials
on the host. The host creates and verifies each fresh scratch org, then sends only that
scratch login to its worker. The finished org stays available in the host Salesforce CLI.

Already using the [local harness](build-harness.md#before-the-first-build),
the [Build Manager](../../scripts/build_harness/tui/README.md) or the
[regular Docker environment](../../docker/README.md)? You can keep using it unchanged.
Choose **Isolated** in Build Manager or use the command line. Both reuse the RLM Docker image.
It needs no persistent development container, replacement checkout or background service.

## What runs where

| Location | Responsibilities |
|---|---|
| Host | Captures source and flags, checks Hub limits, creates and verifies scratch orgs, monitors jobs and keeps the scratch logins |
| One isolated container per job | Receives only its scratch login, records it as a scratch org in CCI without a signup path, then runs the build harness |
| Dev Hub | Issues the scratch org, controls capacity, available release and instance support |
| Private job directory | Keeps the source revision, settings, progress, logs and verification receipts after the worker exits |

**Only run trusted code.** The worker never receives a Dev Hub authorization. The host
checks the selected Hub identity and capacity, creates the org once, verifies the matching
`ScratchOrgInfo` record and Organization ID, and transfers only the scratch login. The
worker's CCI registration is checked as a created `ScratchOrgConfig` with the expected
org ID and no config file that could trigger lazy signup. The coordinator never mounts
your home or a shared Salesforce or CumulusCI credential directory. Treat local logs and
browser output as sensitive.

Before the host requests a signup, the worker reserves its Docker slot and checks
that it can read the scenario and write to the private checkout. On Linux, the image
user needs access to the bind mounts. Match the worker UID to your host account
when building the image and keep the job directory private.

Salesforce URL login alone can leave the CLI treating the scratch org as a regular org. After
matching its identity to the active Hub record, the coordinator restores the scratch
flag and expiration using the worker CLI’s bundled library. The worker starts with
one login. Persona setup can add logins for users of that same org. A login for
another org fails verification.

## Set up once

**Start with an existing local Docker engine if you have one.** A dedicated VM
is optional. One engine can run all your jobs, with a separate container for each.
If your engine uses a VM, manage its resources with that engine's tools.
The harness starts workers and never starts, stops or resizes a VM.

Use a Git clone or linked worktree on macOS or Linux with Bash, Git, Python 3.13, Salesforce CLI
and the Docker CLI. On Windows run the entire workflow in a WSL2 Linux distribution,
including Git, Python and Salesforce authentication. Native Windows shells are
unsupported. Launch from the root of the checkout containing the harness you want to run.
By default each job snapshots that checkout's HEAD. Select a different linked
worktree with **Project folder** or `prepare --source ../other-worktree`.
Turn on **Include uncommitted edits** or use `--include-local` to include edits
from the selected worktree. Each snapshot gets its own Git directory. The RLM image supplies CumulusCI, SFDMU, Chromium and browser automation.
`./tui-cci` sets up its own Python environment on first launch. The separate
Python environment below is for CLI commands such as `doctor`.

1. Check that you have a Dev Hub with scratch capacity and the necessary Revenue Cloud
   entitlements. See [prerequisites](local-installation.md#prerequisites). The host CLI
   must support Salesforce DX URL login from standard input. A web login generally
   provides the refreshable authorization needed by the worker.
2. Use an existing Python environment with PyYAML or create a small host environment.
   Keep the job directory outside Git and accessible to Docker.
3. Create the private job folder before sharing it with your engine. The same
   absolute path must be available for Docker bind mounts.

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

### Size the engine

Start with two workers if you have room. Use the resources **reported by Docker**.
Each worker needs 2 CPUs and 4 GiB. The suggested VM size adds 2 GiB for overhead.
Also leave enough memory on the host for the OS, editor and other work. If you
cannot spare that much, reduce concurrency. The coordinator counts retained workers
too, so a paused job uses a slot. Four is the current limit per daemon.

| Simultaneous workers | Minimum reported by Docker | Suggested VM allocation |
|---|---|---|
| 1 | 2 CPUs, 4 GiB | 2 CPUs, 6 GiB |
| 2 | 4 CPUs, 8 GiB | 4 CPUs, 10 GiB |
| 3 | 6 CPUs, 12 GiB | 6 CPUs, 14 GiB |
| 4 | 8 CPUs, 16 GiB | 8 CPUs, 18 GiB |

### Choose one local engine

A Docker **context** is the name the CLI uses to connect to an engine. Choose
one method below, then use the same context to build the image, run `doctor`
and launch jobs. Each engine has its own images and containers.

| Environment | Setup and sizing |
|---|---|
| Docker Desktop on macOS or Linux | Start Docker Desktop. Set CPU, memory and disk in [Settings → Resources](https://docs.docker.com/desktop/settings-and-maintenance/settings/). Ensure the job folder is shared. |
| Native Docker Engine on Linux | Start the local daemon. Use the host's available resources and check bind-mount permissions. No separate VM is needed. |
| Docker Desktop with WSL2 | Enable [integration for your distribution](https://docs.docker.com/desktop/features/wsl/). Set resource limits in [WSL settings](https://learn.microsoft.com/en-us/windows/wsl/wsl-config). Keep the clone and jobs in the Linux home directory. This route has not been live-tested here. |
| Colima on macOS or Linux | Use an existing Docker profile or create the optional profile below. Allocate resources when starting the profile. |

Other backends need the Docker CLI, a **local Unix socket**, Linux containers,
writable bind mounts, resource limits, temporary filesystems and Docker's
inspection, process-list and execution commands. A compatible socket alone
does not establish support. Remote TCP and SSH contexts are rejected.
For a new backend, verify one disposable job before increasing concurrency.

#### Optional dedicated Colima profile

Skip this section if you already have an engine. With Colima and the Docker CLI
installed, check `colima list` first. For a **new** two-worker profile, use the
[Colima start options](https://www.colima.run/docs/commands/) below. Adjust
`-c` and `--memory` using the sizing table. The mount shares the job root
with the VM. Each worker receives only its own job mounts.

```bash
colima start rlm-builds --runtime docker --activate=false \
  -c 4 --memory 10 --mount "$HOME/.rlm-builds:w"
docker context ls
```

For later starts use `colima start rlm-builds --activate=false`. Use
`colima stop rlm-builds` only after every worker has been released. Stopping
a VM can lose temporary credentials even for paused jobs. To resize, first
release the workers, stop the profile, then start it with the new CPU and
memory settings. Recheck capacity afterwards.

### Choose a Hub and shape

Set `HUB` to a Salesforce CLI alias you already have. If you need a login, run
`sf org login web --alias my-build-hub` and sign into the intended Hub. You do not
need to change any defaults. A Hub alias and a scratch org alias identify different orgs.

Start with `ent` for an unpinned Enterprise scratch org. A shape such as `ent-r1`
requests a particular instance. For a pin the coordinator checks that the Hub can set
`ScratchOrgInfo.Instance` and has an active scratch org on the requested instance.
This evidence cannot guarantee another successful signup. With no matching history,
choose an unpinned shape or, if you know the pin works, pass
`--allow-unverified-instance` to both `check` and `run`. It cannot bypass a missing
or non-writable field. A shape is never silently changed.

### Choose the image

In each new terminal, substitute your Hub alias and select the intended
[Docker context](https://docs.docker.com/engine/manage-resources/contexts/).
The example starts with your current context. For the optional profile above,
uncomment the `CTX=colima-rlm-builds` line. Passing `--context` keeps your
global Docker selection unchanged. The functions below are local Bash shortcuts.

```bash
PY="$HOME/.rlm-builds/venv/bin/python"
HUB=my-build-hub
docker context ls
CTX=$(docker context show)
# CTX=colima-rlm-builds
isolated_build() { "$PY" -m scripts.build_harness.isolated "$@"; }
job_path() { "$PY" -c 'import json,sys; print(json.load(sys.stdin)["job_dir"])'; }
docker context inspect "$CTX" --format '{{.Endpoints.docker.Host}}'
```

Check that the endpoint starts with `unix:///` and points to the intended
local engine before continuing.

```bash
docker --context "$CTX" info --format '{{.OSType}} / {{.NCPU}} CPUs / {{.MemTotal}} bytes'
sf org list limits --target-org "$HUB"
```

If the selected daemon lacks a current RLM image, build it from the trusted clone.
Use the repository's existing Dockerfile. Alternatively use an installed, trusted
published image with the worker entrypoint. Find its tag or ID using
`docker --context "$CTX" image ls --no-trunc`.

```bash
# Only if you need a new image
docker --context "$CTX" build -f docker/Dockerfile -t rlm-base:latest .
```

On native Linux with standard Docker bind mounts, check `id -u`. If it differs
from the image default of 1000, build a local image with a matching non-root UID.
Use a separate tag if you share the daemon. Docker Desktop normally handles file
ownership translation. If your daemon remaps user IDs, check that the worker can
read the private files and write the checkout before starting a build. Keep the
job folder at mode 0700.

```bash
docker --context "$CTX" build --build-arg RLM_UID="$(id -u)" -f docker/Dockerfile -t rlm-base:local .
```

Resolve the installed image to an immutable ID. Substitute your tag or full ID if different.

```bash
IMAGE=$(docker --context "$CTX" image inspect rlm-base:latest --format '{{.Id}}')
printf '%s\n' "$IMAGE"
```

Run the read-only doctor before preparing or running jobs. It checks the host CLI,
Hub identity and capacity, Docker context and pinned image. It creates no org.
Context and image can be omitted to use the TUI defaults. Its result includes the
selected `context`, `image_id`, available Docker `worker_slots`, and the Hub's
`active_remaining` and `daily_remaining` counts.

```bash
isolated_build doctor --context "$CTX" --image "$IMAGE" --dev-hub "$HUB" --format json
```

Check `result.context` and `result.image_id`. For two simultaneous jobs on
one Hub, look for at least 2 in each of `worker_slots`, `active_remaining`
and `daily_remaining`. A successful check can still report zero slots.
For multiple Hubs, check each Hub against its own job count and the engine
against the total concurrent workers. If the image is missing, verify you
built it on this context. If worker slots are low, check retained jobs before
resizing. Inspect engine storage with `docker --context "$CTX" system df` and
host storage with `df -h "$HOME/.rlm-builds"`.

## Start in Build Manager

Launch `./tui-cci` from the clone root. **Local** stays selected by default.
**Check setup** opens a read-only check of the selected Dev Hub and Docker
engine. It suggests your Salesforce CLI default and lets you choose another
authenticated Hub or enter its alias. The selection only applies to that check.
The Docker section shows the resolved image ID, CPUs, memory and free, occupied
and total worker slots. Retained workers also occupy slots. The Dev Hub section
shows active slots and daily signups remaining.

**Recent builds** shows isolated jobs from either interface alongside local CLI
and TUI runs recorded in this checkout. The **Runner** column distinguishes
them. Local rows show the CCI org alias and read-only step details. Isolated
rows show the Salesforce alias and retain their worker controls. Local runs
without completion evidence are marked incomplete, which can include runs
still in progress. A TUI session with persistent logging disabled has no
saved history to display.

Start with one job. An asterisk (\*) marks
required fields. Each job needs a Dev Hub, build profile and number of days.
All other fields are optional. Build Manager uses the [standard exclusion list](../../config/isolated-build-excludes.txt).
Use the command line for a custom list.

The project folder defaults to this checkout. Keep the branch blank to build its
latest commit or choose another branch or worktree. Pick a build profile from
that revision. The Dev Hub field starts with the current Salesforce CLI default
when available. Pick a saved Hub or enter an alias manually. Your CLI defaults
stay unchanged.

**Check and review** uses the dedicated `colima-rlm-builds` context if installed,
otherwise your current Docker context. Only local Unix sockets are accepted.
Leave **Image tag or ID** blank for `rlm-base:latest`, or enter an installed
`name:tag`, digest or full image ID. Setup and review resolve the local image
to an immutable ID for the whole batch without pulling anything. CLI `run` and
`check` still require a pinned image. Check the context and ID on the review screen. If the selected
engine is stopped or the image is missing, start it or follow the setup above.
Build Manager never switches contexts, starts a VM or pulls an image.
The shell variable `CTX` does not configure the TUI. If review selects a different
engine or image than `doctor`, enter the checked context and image ID under
**Advanced Docker settings**. You can [save these overrides](../../scripts/build_harness/tui/README.md#settings).

The default is a committed checkout for seven days. Include local changes explicitly.
Each job starts with its own **Org alias**. Edit it to choose the exact alias for
`sf org open --target-org` on your computer. **Duplicate** always generates a fresh
alias. Use a unique name. Review rejects aliases that are already in use.
The worker keeps its generated CumulusCI alias internally.

Choose **Edit flag overrides** to see the selected job’s flags and descriptions.
Apply changes to that job or cancel to keep its previous settings.
**Advanced flag JSON** edits the same overrides as a JSON object such as
`{"billing_portal": true, "billing_portal_deploy": false}`. In a billing build
this creates and publishes the template while skipping the project site bundle.
Check the final flags in review before starting the job.

For the [PRM site bundle](../../unpackaged/post_prm/README.md#feature-flags),
`prm`, `prm_exp_bundle` and `tso` enable the deployment step. The shape also
needs the entities referenced by the site. In an Enterprise scratch build,
the bundle failed validation on the Referral component because the org did
not expose Referral or Voucher. Setting the flags alone cannot grant those
capabilities. Check site publication and member access separately.

For multiple orgs, use **Add** or **Duplicate** in the Jobs panel. Select a row to edit it. Review
each source, Hub, shape, lifetime and flags separately. Jobs run concurrently by default, up to four at a time. Lower **Max running**
to limit resource use or set it to one for a sequential batch. All rows use the same daemon
and image. Leave **Verify** off for the usual readiness checks. Switch it on
to pick a verification profile or choose **Custom** and select individual checks.
The selection applies to the batch. Each job uses its own effective flags.

Check and review the frozen jobs, especially the Hub, commit, local edits, flags
and Salesforce aliases. Only the final creation button authorizes
scratch creation. Closing the screen after submission leaves the coordinator
running. Return to recent jobs to see progress, open an org with a verified
host login or act on a single row. Local cleanup preferences apply only to Local.

## Build one org from the command line

`prepare` freezes the selected source revision, its project config and scenario
definitions, along with the selected profile and flags. It also carries the
current approved harness runner, host-adoption helper and scratch-only step
definitions into that frozen input. This lets an older revision, including one
before the current runner was merged, use the current signup safeguards without
changing its selected project configuration or scenario data.

Prepare the current commit with default flags and a seven-day lifetime.
Optionally add `--host-alias billing-test` to `prepare` to choose a host CLI alias.
By default the CLI generates one from the project, profile and run ID. Run the
checks separately so you can review the plan before using any scratch capacity.

```bash
JOB=$(isolated_build prepare --source . --scenario ent-default --shape ent \
  --dev-hub "$HUB" --days 7 | job_path)
printf 'Keep this job path for later: %s\n' "$JOB"
cat "$JOB/job.json"
cat "$JOB/effective-flags.yml"
isolated_build check --context "$CTX" --image "$IMAGE" --workers 1 --format json "$JOB"
```

`prepare` runs offline. `check` validates the captured host-adoption helper and
scratch-only step definitions, then reads live Hub and Docker state without creating
an org. A `ready` result is a point-in-time check.

Only continue with a reviewed job and a trusted image.

```bash
isolated_build run --context "$CTX" --image "$IMAGE" --workers 1 --allow-create --format json "$JOB"
```

This repeats admission, creates the scratch org on the host, transfers only the
verified scratch login and streams progress. Leave the terminal and Docker running.
With `--format json`, success is `{ "ok": true, "result": [...] }`; errors are
`{ "ok": false, "error": { "code", "type", "message" } }` and may include
`results`, `job_key` or `next_command`. Error messages are generic and redacted.
`--workers` accepts 1–4 workers and defaults to 2. `--signup-workers` accepts 1–4
concurrent host signups, defaults to 4 and is also bounded by `--workers`. A successful
job reports `passed`, a verified `host_alias` and a disposal time. Open the org on the host:

```bash
ALIAS=$("$PY" -c 'import json,sys; print(json.load(open(sys.argv[1]))["sf_alias"])' "$JOB/job.json")
sf data query --target-org "$ALIAS" --query 'SELECT Id, InstanceName FROM Organization'
sf org open --target-org "$ALIAS"
```

The alias works after worker cleanup. The org expires on the Hub's schedule.
Keep using explicit targets to avoid changing your normal Salesforce defaults.

Verify a completed job from the host using its saved run evidence and current host
login. This is read-only and checks readiness, org identity, step outcomes and flags:

```bash
isolated_build verify "$JOB" --format json
```

### Hub capacity and command results

The host checks both `ActiveScratchOrgs` and `DailyScratchOrgs` before signup.
If the result is `hub_full`, the structured error reports `active_remaining`,
`daily_remaining`, `requested`, `pending` and a `limiting` list containing
`active`, `daily`, or both. Do not retry automatically or delete unrelated orgs.
Deleting an org can restore an active slot after Salesforce propagates the
change; it does not replenish the Hub's daily signup allowance.

For JSON output, successful calls use `{ "ok": true, "result": ... }`. Errors
use `{ "ok": false, "error": { "code", "type", "message" } }`; optional fields
include `results`, `job_key`, `next_command` and capacity details. Messages are
generic and redacted.

| Exit code | Meaning |
|---:|---|
| 0 | Success |
| 4 | At least one build paused and all others passed or paused |
| 10 | Failed or mixed job outcomes |
| 20 | Validation error |
| 30 | Resume blocked |
| 40 | Hub capacity full |
| 50 | Recovery, detached or cleanup state needs attention |

## Monitor or reconnect

To leave the terminal after launch, add `--detach` to the reviewed `run`
command. You can use this option with `recover` and `resume` too. A
`submitted` result means an independent coordinator acknowledged the jobs.
The coordinator repeats admission before creating orgs. Keep Docker and the
host running. Check for admission failures or a stale monitor using `status`.

In another terminal set `PY`, define `isolated_build` as above and set `JOB` to the saved
absolute directory. To find it again, look under `~/.rlm-builds/runs/`.

```bash
isolated_build status
isolated_build status "$JOB"
isolated_build status "$JOB" --wait-for terminal --timeout 300 --format table
isolated_build timeline "$JOB"
isolated_build timeline --step 13 --task publish_community "$JOB"
isolated_build watch --steps "$JOB"
isolated_build watch --follow "$JOB"
isolated_build logs --follow "$JOB"
```

`watch` shows steps, retries, elapsed time, activity and resource measurements.
`logs` shows selected task and step events. Each follow command runs until the job
ends or you leave it with Ctrl-C. Neither command owns the build.

In Build Manager, open **Recent builds**, select a job and choose **Details**.
The same information is available locally through `status` and `timeline` even
when Docker is stopped. Supply several job directories to compare them.
Use `--step`, `--attempt` or `--task` to filter the timeline. For example, use
`--step 13` for the billing flow in this revision. Check the flow as well as
the task name because other steps can publish different sites.

| What you see | How to interpret it |
|---|---|
| Task outcome | Direct harness commands have an exit status. Nested CCI log observations identify starts, explicit skips and reported failures. For nested tasks, `task_interval` reports `observed` and seconds until the next marker or parent exit. That interval does not prove success. Older jobs may show `unknown`. Confirm deployed state in Salesforce. |
| Missing timeline | An older snapshot or unavailable evidence can leave the list empty. This proves nothing about whether a task ran. |
| Elapsed, active and paused | Elapsed includes waiting. Active covers measured worker setup, execution, verification and cleanup. Paused time is separate. An interruption can leave gaps in measured time. |
| Retries and signup | Retry time includes superseded work and excludes backoff. Signup measures the recorded creation and materialization commands. These overlap with active time. |
| Heartbeat, sample age and activity | A quiet log, a delayed monitor poll and a missing resource sample are separate signals. A long verification call can delay a poll. Check before recovering a job. |
| Host access, verification and worker release | A failed build can have a verified login and a retained worker. Readiness and disposal are separate outcomes. |

The harness writes local observations without changing CCI tasks or normal
logs. It sends no telemetry off the machine. A captured revision must include
the task writer to report nested outcomes. A newer coordinator can still
report lifecycle phases for older revisions.

**Ctrl-C in the foreground coordinator detaches monitoring.** The worker continues its current
build. Raw logs still land on disk. Sampling, login transfer and cleanup need
an attached coordinator. Leave Docker running and reconnect with the original context.

```bash
isolated_build recover --context "$CTX" "$JOB"
```

## Pause at a step and resume

For revisions that support pausing, select a top-level step before the final
step in the captured `prepare_rlm_org` flow. The last step cannot be a pause
target because reaching it completes the build. Step numbers can have gaps and
change between revisions. Set the optional stop in the wizard or pass
`--stop-after-step N` to `prepare`. An optional scenario property such as
`"stop_after_step": 12` sets a default. Omit it for a normal build. An explicit
number on `run` overrides the prepared setting. Use `--no-stop-after-step` to
clear it. Use matching options on `check` and `run`. A command-line override
applies to all jobs named on that command.

For an active build, choose **one** of these actions. A request waits for
the harness. It cannot interrupt a stuck task or undo writes.

| Action | Command |
|---|---|
| Cancel an admitted job before checkout | `isolated_build cancel --context "$CTX" "$JOB"` |
| Pause after the current top-level step | `isolated_build stop --context "$CTX" "$JOB"` |
| Schedule a pause after step 12 | `isolated_build stop --context "$CTX" --after-step 12 "$JOB"` |
| Clear the pending request | `isolated_build stop --context "$CTX" --clear "$JOB"` |
| Continue a confirmed pause | `isolated_build resume --context "$CTX" "$JOB"` |

Wait for `paused` and verified host access. A skipped step still counts as
a boundary. A failed step follows normal failure handling. A paused worker
holds a slot until you resume or release it. Resume continues on the same org
at the next unprocessed step. A consumed stop stays cleared if that resume
fails; supply a new `--stop-after-step` to pause again later. Revisions without the
cooperative hook can still build normally. They cannot accept a scheduled pause.

## Control snapshot size

The coordinator uses a shallow Git clone. It skips the directories in the trusted
launcher's [exclusion list](../../config/isolated-build-excludes.txt) when checking
out the commit and when applying local edits. The writable copy inherits those
omissions. This reduces file count, disk usage and copy time. The shallow Git
database still contains the selected commit's blobs. Exclusions are not a way
to hide credentials from a worker.

The default list omits documentation, schema reports, image construction files
and editor and agent configuration. On macOS and Linux the coordinator requests
a copy-on-write clone for `work/` where the filesystem supports it. The worker
writes to its own files. Other filesystems use an independent copy.

After a new build from a commit passes verification and releases its worker,
the coordinator removes `source/` and any compatibility `runner/` copy.
Look in `job.json` for `source.commit`, the branch, source digest, exclusions,
effective flags and build plan. The step results, logs, timeline, verification
receipts and host login remain available. To reproduce the source later, keep
the commit reachable in Git. A commit hash alone cannot restore local edits,
so jobs prepared with `--include-local` keep their snapshot. Failed and paused
jobs also keep their source. This change leaves older jobs untouched.

Edit that list for future jobs or pass a separate file to `prepare`. Use one literal
directory per line relative to the clone root. Lines starting with `#` and blank
lines are ignored. A trailing slash is optional. Use letters, numbers, periods,
underscores and hyphens in directory names. Wildcards, absolute paths, parent
traversal and Git control directories are rejected. The custom list **replaces**
the defaults, so copy the default file before adding exclusions.

```bash
cp config/isolated-build-excludes.txt "$HOME/.rlm-builds/my-excludes.txt"
# Edit your copy, then prepare a new job.
isolated_build prepare --scenario ent-default --dev-hub "$HUB" \
  --exclude-file "$HOME/.rlm-builds/my-excludes.txt"
```

Use `prepare --full-source` with the usual scenario and Hub options for a revision
that needs omitted directories. Privacy and generated-output safeguards still
apply. Look in `job.json` under `source.excluded_directories` to see the frozen list.
Changes to the list do not change existing jobs. Keep runtime directories such
as `skills/`, `scripts/`, `robot/`, `config/` and the selected org definition.
An exclusion that removes a required input can prevent a build. Run `check` on
the prepared job before creating an org; it validates the captured source and
current Hub and Docker admission state.

## Add a second build when needed

Prepare independent jobs. Replace the example worktree path and second Hub alias.
Omit `--include-local` to build only committed files. Use `--ref` for a local branch,
tag or commit. Review eligible untracked files before including local edits.
The command does not fetch remotes or switch your branch.

```bash
FIRST=$(isolated_build prepare --source . --ref main --scenario ent-default \
  --shape ent --dev-hub "$HUB" | job_path)
SECOND=$(isolated_build prepare --source ../pricing-worktree --include-local \
  --scenario ent-default --shape ent --dev-hub another-hub \
  --flag large_stx=true --days 5 | job_path)
isolated_build check --context "$CTX" --image "$IMAGE" --workers 2 "$FIRST" "$SECOND"
isolated_build run --context "$CTX" --image "$IMAGE" --workers 2 --allow-create --verify "$FIRST" "$SECOND"
```

You can also start the second job in a separate terminal while the first is running.
Use the same single-job command with the new job path. Keep at most four workers on
a daemon. Each invocation has its own concurrency limit. Aliases of the same Hub
share its quota. To monitor multiple jobs, pass all their paths to `watch` or `logs`.

## Resolve failures

The host waits up to 60 minutes for a scratch definition with a `template`
(including `tfid-pde`) and 10 minutes otherwise. This is separate from the
build timeout. During `signup`, the CLI and dashboard show elapsed signup time.
If the Hub leaves the edition blank, the harness checks the scratch org's own
`OrganizationType` and verifies the org ID again.

If signup times out, check `status` and the original Hub before requesting
another org. For an unresolved signup with a retained worker, choose one path
**before** running recovery. Both paths check the original alias, Hub record,
creation time, duration and expiration. Neither submits a second signup.

- To start the original build, confirm the scratch org matches your request.
  Get its 18-character ID with `sf data query --target-org "$ALIAS" --query "SELECT Id, OrganizationType FROM Organization"`.
  Run `isolated_build recover --context "$CTX" --continue-signup "$ORG_ID" "$JOB"`
  using that ID. This works only before the first build attempt and preserves
  the planned pause. A mismatch leaves the signup unresolved.
- To retain the host login and release the unused worker, run
  `isolated_build recover --context "$CTX" "$JOB"`. Once released, a job
  without a checkpoint cannot start or resume.

If the original alias is unavailable, the signup stays reserved pending
reconciliation. If Salesforce CLI provided an incomplete signup ID, use
`sf org resume scratch --job-id "$SIGNUP_ID" --wait 60` on the host first.
Use only the ID belonging to this request. The most recent signup may belong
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
isolated_build resume --context "$CTX" "$JOB"
```

Resume keeps the original scratch org, flags and checkpoint. Use a separate disposable
project copy for repairs. Running Salesforce commands inside the sealed `source/`
can write local state and invalidate the snapshot. A change to source, Hub or flags
requires a new job. A failed sibling can be resumed while the rest of the batch runs.
The original batch result still describes its own attempt.

If you decide to abandon a failed build with verified host access, release that
worker with `isolated_build cleanup --context "$CTX" "$JOB"`. This ends its ability to
resume. Cleanup checks ownership and host access. It never deletes the Salesforce org.
If Docker times out during launch, check the actions in `status` first. For a
verified login and a launch that never started, `cleanup` can block a delayed
start and release the worker. If the worker started first, use `recover` to
collect its result. Older workers without this protection require an exit record.
Do not stop the VM, prune containers or remove workers holding the only login.
Keep the selected Docker context available until all workers have been released.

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

## Choose what to verify

Every successful isolated build checks scratch identity, decision tables and
search readiness before releasing the worker. **Verify** adds feature checks.
It starts off. In the TUI, turn it on and pick a profile or select **Custom**.
The batch shares one list of checks, evaluated against each job's own flags.

| Selection | What it reads |
| --- | --- |
| `enhanced` (default for `--verify`) | Estimated tax fields, large transaction fields and assignments, asset lifecycle fields and active flows, conditional partner tax grants |
| `portals` | Billing and PRM network names, paths and statuses, plus the PRM bundle permission set |
| `comprehensive` | Both sets of checks plus the Billing UI permission set |
| Custom | Only the checks you select |

Use `verification-profiles` to list available profiles and check IDs. A named
profile or individual check also turns verification on. Use the same options
on `check` and `run`. The preview does not persist options.

```bash
isolated_build verification-profiles --format json
isolated_build check --context "$CTX" --image "$IMAGE" --verify-profile portals "$JOB"
isolated_build run --context "$CTX" --image "$IMAGE" --allow-create --verify-profile portals "$JOB"
```

For a custom selection, repeat `--verify-check` instead of supplying a profile.
To reuse checks against a local build or another authenticated org, supply the
Salesforce CLI alias and that build's `scenario_manifest.json`, `job.json` or
`effective-flags.yml`. This read-only command needs no worker. It writes a new
receipt under `~/.rlm-builds/verification/` and leaves build results unchanged.

```bash
isolated_build verify-org --target-org "$SF_ALIAS" --flags "$JOB/job.json" \
  --verify-check billing_portal --verify-check billing_ui --format json
```

### How checks interpret flags

An omitted override inherits the project's default and any build profile changes.
A required flag missing from the effective settings, or a non-boolean value for
that flag, fails validation before signup. A flag without a selected check is
recorded and has no extra verification.

- Off can still require a read. For instance, the Billing network must be absent
  when billing or the portal is disabled. With both enabled, the expected status
  is `UnderConstruction` for the template and `Live` with `billing_portal_deploy`.
- PRM accepts `UnderConstruction` or `Live` when enabled. The partner permission
  set is expected with `prm`, `prm_exp_bundle` and `tso`. Partner tax grants
  also require `quote_est_tax` and `tax`. Without those prerequisites the grant
  check records a skip. Network status and permission sets do not prove every
  page deployed or that a customer can sign in.

To reuse a combination, add a lowercase profile name with a list of existing
IDs to [verification-profiles.yml](../../config/verification-profiles.yml) in
the checkout launching the harness. Keep `enhanced` and reserve `custom` for
manual selection. For example, this additional entry gives both interfaces
a reusable Billing profile.

```yaml
billing-site:
  - billing_ui
  - billing_portal
```

Use `--verify-profile billing-site` or select it in **Verify** after reopening the
wizard. For a new kind of observation, [register a read-only check](../../skills/build-harness/references/implementation-notes.md#add-a-read-only-check)
in the host harness. Job source cannot select arbitrary commands.

The host resolves the list once and saves it in `live.json`.
Before signup it writes `.readback/features-expected.json`. The comparison goes
in `.readback/features.json`. Resume and recovery use the original selection.
A mismatch retains the worker for inspection and `recover`. The separate
`verify JOB` command validates completed receipts and current login access
without repeating feature probes.

Keep job directories private. They contain source snapshots, org identifiers and
potentially sensitive raw output. When sharing a failure, prefer the relevant sanitized
event and status. Keep the job directory until you have verified access, saved required
evidence and decided you will never need to resume. See the
[coordinator and monitoring guidance](#monitor-or-reconnect) for timeouts, retries
and log behavior.

## Clean up an isolated build

Start with `isolated_build status "$JOB" --format json`. Review the job's
`host_alias`, `actions` and `disposed` fields. A disposed worker has already been
released. Its Salesforce org can still be active.

| What you want to release | What to do | What remains |
|---|---|---|
| A pending signup reservation | Use `cancel` when listed, before checkout starts | The saved job and its source |
| A Docker worker | Successful builds release it automatically. For a failed or paused build, use `cleanup` only if listed and you have finished investigating | Host login, org, source, reports and logs. Resume is no longer possible |
| A scratch org | Let it expire or preview `delete-org` and confirm the exact alias | Local job evidence. Deletion does not restore daily signups |
| Old source snapshots and logs | Preview `prune`, then apply after reviewing every eligible path | Other jobs, Docker resources and Salesforce orgs |

Workers use temporary credential storage. Their removal discards it. The shared
Docker image, VM, host Dev Hub login and other projects are outside job cleanup.
Never run a Docker-wide prune to clean up a build.

### Retire one org early

Do this **before** pruning its job folder. The saved identity is required for
verification. The command checks the original Hub and released job, then
previews the target. It refuses an uncertain signup or changed alias.

```bash
isolated_build delete-org "$JOB" --format json
```

Only if you want to permanently delete this org, set `ALIAS` to the reviewed
`host_alias` and run the confirmation separately. The command checks the Hub
for a matching deleted record. If deletion is unconfirmed, check the original
Hub before trying anything else.

```bash
isolated_build delete-org "$JOB" --confirm-alias "$ALIAS" --format json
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
a released worker and a confirmed outcome. A signup requires a verified host
login. Normal pruning skips pending claims, active locks, ambiguous outcomes and resumable jobs. Save anything you need before applying. The command rechecks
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
isolated_build prune --force --job "$JOB" --format json
```

Review `result.warning`, `result.jobs` and `result.skipped`. Each selected job
shows its status and whether a worker or reservation will be released. Active
jobs stay protected even when monitoring has disconnected. If Docker cannot
confirm that a worker is idle and belongs to this job, restore access to its
recorded Docker context and preview again.

In an interactive terminal, the following command shows the preview and asks
you to type its confirmation token before deleting anything.

```bash
isolated_build prune --force --job "$JOB" --apply
```

For scripts, pass the reviewed `result.confirmation` value explicitly.
A change in eligible jobs or their recorded state invalidates the token.

```bash
isolated_build prune --force --job "$JOB" --apply --confirm "$TOKEN" --format json
```

Omitting `--job` includes **all inactive jobs**, even recently prepared jobs.
Preview that selection with `isolated_build prune --force`. Add
`--older-than-days 7` to keep the last week. Use the same selection when applying.
