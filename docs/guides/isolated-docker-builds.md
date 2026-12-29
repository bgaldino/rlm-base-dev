# Isolated Docker builds

Use this optional workflow when you want a fresh scratch org without letting the build
write to your checkout. Start with one build. Add another when you want to compare
flags, revisions or Dev Hubs. Your finished org stays available in your host Salesforce CLI.

Already using the [local harness](build-harness.md#before-the-first-build),
the [Build Manager](../../scripts/build_harness/tui/README.md) or the
[regular Docker environment](../../docker/README.md)? You can keep using it unchanged.
Choose **Isolated** in Build Manager or use the command line. Both reuse the RLM Docker image.
It needs no persistent development container, replacement checkout or background service.

## What runs where

| Location | Responsibilities |
|---|---|
| Host | Captures the source and flags, checks limits, monitors jobs, verifies orgs and keeps the scratch logins |
| One disposable container per job | Runs CumulusCI, Salesforce CLI, SFDMU, headless Chromium and Playwright. Creates one scratch org and builds it through the harness |
| Dev Hub | Issues the scratch org, controls capacity, available release and instance support |
| Private job directory | Keeps the frozen input, progress, verification receipts and other evidence after the worker exits |

**Only run trusted code.** The worker receives the selected Dev Hub authorization over standard input.
Use a dedicated least-privilege Hub login. A job can use that login while its worker is alive.
The coordinator never mounts your home or a shared Salesforce or CumulusCI credential directory.
Treat local logs and browser output as sensitive.

## Set up once

Use a regular clone of this repository on macOS or Linux with Bash, Git, Python 3.13,
PyYAML, Salesforce CLI and Docker with a local Unix socket. Run these commands from the
clone root. A linked worktree can supply source later. The host needs no CumulusCI,
SFDMU or browser installation for this path.

1. Check that you have a Dev Hub with scratch capacity and the necessary Revenue Cloud
   entitlements. See [prerequisites](local-installation.md#prerequisites). The host CLI
   must support Salesforce DX URL login from standard input. A web login generally
   provides the refreshable authorization needed by the worker.
2. Use an existing Python environment with PyYAML or create a small host environment.
   Keep the job directory outside Git and accessible to Docker.
3. Choose a running local Docker context. Docker Desktop and a dedicated Colima VM
   are both options. The [Colima setup](build-harness.md#size-a-local-docker-vm-for-two-builds)
   preserves the default context. With a dedicated VM set `CTX=colima-rlm-builds` below.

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

Choose resources **available to the Docker daemon**, leaving room for its OS and your
other work. Each worker has a two-CPU limit and 4 GiB of RAM, including browser shared
memory. The coordinator counts retained workers too.

| Simultaneous workers | Minimum reported by Docker | Suggested VM allocation |
|---|---|---|
| 1 | 2 CPUs, 4 GiB | 2 CPUs, 6 GiB |
| 2 | 4 CPUs, 8 GiB | 4 CPUs, 10 GiB |
| 4 | 8 CPUs, 16 GiB | 8 CPUs, 18 GiB |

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

Run these setup lines in each new terminal, substituting your own alias and context.
The functions below are local Bash shortcuts.

```bash
PY="$HOME/.rlm-builds/venv/bin/python"
HUB=my-build-hub
CTX=$(docker context show)
isolated_build() { "$PY" -m scripts.build_harness.isolated "$@"; }
job_path() { "$PY" -c 'import json,sys; print(json.load(sys.stdin)["job_dir"])'; }
docker --context "$CTX" info --format '{{.NCPU}} CPUs, {{.MemTotal}} bytes'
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

Resolve the installed image to an immutable ID. Substitute your tag or full ID if different.

```bash
IMAGE=$(docker --context "$CTX" image inspect rlm-base:latest --format '{{.Id}}')
printf '%s\n' "$IMAGE"
```

## Start in Build Manager

Launch `./tui-cci` from the clone root. **Local** stays selected by default.
Choose **Isolated** to use Docker. Start with one job. An asterisk (\*) marks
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
It resolves the installed `rlm-base:latest` image to its immutable ID for the
whole batch. Check the context and ID on the review screen. If the selected
engine is stopped or the image is missing, start it or follow the setup above.
Build Manager never switches contexts, starts a VM or pulls an image.
Use **Advanced Docker settings** only to choose another local engine or pin
a specific worker version. You can [save these overrides](../../scripts/build_harness/tui/README.md#settings).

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
and image. Leave feature verification off for an ordinary build.

Check and review the frozen jobs, especially the Hub, commit, local edits, flags
and Salesforce aliases. Only the final creation button authorizes
scratch creation. Closing the screen after submission leaves the coordinator
running. Return to recent jobs to see progress, open an org with a verified
host login or act on a single row. Local cleanup preferences apply only to Local.

## Build one org from the command line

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
isolated_build check --context "$CTX" --image "$IMAGE" --workers 1 "$JOB"
```

`prepare` runs offline. `check` reads live Hub and Docker state without launching a
worker or creating an org. A `ready` result is a point-in-time check. For a first
build or a changed exclusion list, try the optional
[offline smoke test](build-harness.md#prepare-isolated-jobs-and-test-docker-workers).
It uses the Docker CLI's context, so select it for this command only.

```bash
DOCKER_CONTEXT="$CTX" "$PY" -m scripts.build_harness.isolated smoke --image "$IMAGE" "$JOB"
```

Only continue with a reviewed job and a trusted image.

```bash
isolated_build run --context "$CTX" --image "$IMAGE" --workers 1 --allow-create "$JOB"
```

This repeats admission, creates the scratch org and streams progress. Leave the
terminal and Docker running. The final JSON has one result per job. A successful job
reports `passed`, a verified `host_alias` and a disposal time. Open the org on the host:

```bash
ALIAS=$("$PY" -c 'import json,sys; print(json.load(open(sys.argv[1]))["sf_alias"])' "$JOB/job.json")
sf data query --target-org "$ALIAS" --query 'SELECT Id, InstanceName FROM Organization'
sf org open --target-org "$ALIAS"
```

The alias works after worker cleanup. The org expires on the Hub's schedule.
Keep using explicit targets to avoid changing your normal Salesforce defaults.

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
| Task outcome | Direct harness commands have an exit status. Nested CCI log observations identify starts, explicit skips and reported failures. An observed start without a confirmed result becomes `unknown`. Confirm deployed state in Salesforce. |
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

For revisions that support pausing, select a top-level step number from the
captured `prepare_rlm_org` flow. Step numbers can have gaps and change between
revisions. Set the optional stop in the wizard or pass `--stop-after-step N`
to `prepare`. An optional scenario property such as `"stop_after_step": 12`
sets a default. Omit it for a normal build. An explicit number on `run`
overrides the prepared setting. Use `--no-stop-after-step` to clear it.
Use matching options on `check` and `run`. A command-line override applies
to all jobs named on that command.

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
a boundary. A failed step follows normal failure handling. The last step
finishes the build. A paused worker holds a slot until you resume or release
it. Resume continues on the same org at the next unprocessed step. Supply
a new `--stop-after-step` to pause again later. Revisions without the
cooperative hook can still build normally. They cannot accept a scheduled pause.

## Control snapshot size

The coordinator uses a shallow Git clone. It skips the directories in the trusted
launcher's [exclusion list](../../config/isolated-build-excludes.txt) when checking
out the commit and when applying local edits. The writable copy inherits those
omissions. This reduces file count, disk usage and copy time. The shallow Git
database still contains the selected commit's blobs. Exclusions are not a way
to hide credentials from a worker.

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
An exclusion that removes a required input can prevent a build. Test new lists
with the [offline probe](build-harness.md#prepare-isolated-jobs-and-test-docker-workers)
before creating an org.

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
isolated_build run --context "$CTX" --image "$IMAGE" --workers 2 --allow-create --verify-features "$FIRST" "$SECOND"
```

You can also start the second job in a separate terminal while the first is running.
Use the same single-job command with the new job path. Keep at most four workers on
a daemon. Each invocation has its own concurrency limit. Aliases of the same Hub
share its quota. To monitor multiple jobs, pass all their paths to `watch` or `logs`.

## Resolve failures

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
Do not stop the VM, prune containers or remove workers holding the only login.
Use the [VM shutdown instructions](build-harness.md#size-a-local-docker-vm-for-two-builds)
after all workers have been released.

## Find the evidence

| Under the job directory | Use |
|---|---|
| `job.json`, `effective-flags.yml`, `scenario.json` | Revision, captured edits, shape, Hub, alias, days and final configuration |
| `lifecycle.jsonl`, `.telemetry_state.json` | Coordinator phases, observed duration, heartbeat and freshness of log activity and resource samples |
| `work/.harness/runs/<run_id>/scenarios/<scenario_id>/task-events.jsonl` | Per-attempt task observations and conditional decisions, without raw log lines |
| `submission.json` | Acknowledgment and outcome of a detached submission |
| `live.json`, `events.jsonl`, `metrics.jsonl` | State, selected log events, CPU and memory evidence |
| `.readback/` | Optional feature expectations staged before launch and comparison receipts |
| `work/.harness/runs/<run_id>/` | Reports, checkpoint, scenario log, Robot results and step records |

The coordinator always verifies scratch identity, decision tables and search readiness
before successful cleanup. For extra RLM checks add `--verify-features` to `run`.
This stages the expected values before creation and keeps them for recovery.
These optional checks cover estimated tax, large
transactions, asset lifecycle actions and conditional partner permissions. For example,
the custom partner tax grants require the partner bundle, TSO and tax settings. Every
flag is captured, but only these features have dedicated probes. A failed verification
retains the worker so you can investigate and repeat `recover`.

Keep job directories private. They contain source snapshots, org identifiers and
potentially sensitive raw output. When sharing a failure, prefer the relevant sanitized
event and status. Keep the job directory until you have verified access, saved required
evidence and decided you will never need to resume. See the
[coordinator reference](build-harness.md#run-isolated-builds-with-worker-native-scratch-creation)
for timeouts, retries and log behavior.
