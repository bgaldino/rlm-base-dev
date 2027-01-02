# RLM Build Manager TUI

This package provides a full-screen terminal UI for:

- choosing a scratch org shape from `cumulusci.yml`
- choosing the Dev Hub, org alias and scratch org duration
- reviewing and overriding `project.custom` boolean flags for the current run
- registering and materializing the scratch org as explicit pre-step commands
- running top-level `prepare_rlm_org` steps with live status and command output

Flag overrides are runtime-only and are never written back to `cumulusci.yml`.

## Create scoped virtual environment

Python 3.11+ is required (`enum.StrEnum` is used by the TUI state models).

```bash
python -m venv .harness/tui-venv
.harness/tui-venv/bin/python -m pip install -r scripts/build_harness/tui/requirements.txt
```

## Launch

```bash
.harness/tui-venv/bin/python -m scripts.build_harness.tui
```

Or use the root wrapper:

```bash
./tui-cci
```

The wrapper loads gitignored `.env.local` at the repo root before starting the
TUI, for variables the shell has not already set. That is how `CHROME_BINARY`
and `CHROMEDRIVER_PATH` reach Robot when the direnv hook has not exported them.

## Choose a build

**Local build** runs one org in your current checkout. Choose the shape, then
confirm the alias, duration and Dev Hub. Both build modes suggest your Salesforce
CLI default Hub. Pick another authenticated Hub or type its alias to change
only this build.

**Isolated build** gives each job a private Docker workspace. **Check setup**
opens a dedicated page with the same read-only checks as the isolated CLI's
`doctor` for your selected Hub, Docker context and image. Choose an authenticated
Hub or enter an alias. The page reports worker capacity and remaining Hub quotas;
**Check** runs or repeats the checks without changing saved defaults.
The Docker section reports free, occupied and total worker slots for the selected
engine. **Image tag or ID** accepts a local `name:tag`, a digest or a full image ID.
Leave it blank for `rlm-base:latest`. Review pins the resolved ID before launch.

**Isolated builds** lists the isolated jobs on this computer. Isolated jobs
retain their existing controls. Starting the TUI runs no checks.

Start either mode from a clone or a registered linked worktree (not yet verified live). Local builds
see edits in this checkout. Isolated builds use the selected commit unless you
enable **Include uncommitted edits**.

For isolated jobs, **Verify** adds feature checks to the usual readiness checks.
Choose a named profile: **enhanced**, **portals** or **comprehensive**. Each
job uses its own final flags. To run only chosen checks, use `--verify-check`
on the command line. See [verification profiles](../../../docs/guides/isolated-docker-builds.md#choose-what-to-verify)
for the expected states and the standalone read-only command.

Both flag editors support search by name or description. **Reset overrides**
restores the inherited values. Use **Start Build** to launch a local build or
**Apply** to save the selected isolated job's changes for review.

## Optional isolated runs

Use **Back** on the local shape screen to return to the mode selector.
For [isolated builds](../../../docs/guides/isolated-docker-builds.md#what-runs-where),
start with one job and review its settings.

1. Pick a **Project folder** and leave the branch blank for its latest commit,
   or enter a branch or commit. The build profile picker reads that revision.
   Asterisks mark the required Dev Hub, build profile and days (default seven).
2. Edit **Org alias** to choose the exact Salesforce CLI alias. Choose **Edit
   flag overrides** or edit the same settings in **Advanced flag JSON**.
   For a billing build, `{"billing_portal": true, "billing_portal_deploy": false}`
   creates the template and leaves it unpublished.
3. Use **Add** or **Duplicate** for another job with a fresh alias. Click a row
   to change that job. Jobs share the same Docker engine, image and verification
   selection. They run concurrently by default. Lower **Max running** to limit
   resource use or set it to one for a sequential batch.
4. Choose **Check and review**. Confirm the sources, Hubs, lifetimes, flags,
   aliases and resolved image before approving creation. When using another
   engine, enter its context under **Advanced Docker settings**. Shell variables
   in the CLI examples do not configure the TUI.
5. Closing the view leaves submitted jobs running. Reopen **Isolated builds**
   to monitor, recover or open an org with a verified login. The local logging
   and delete-on-failure preferences do not apply to isolated jobs.

## Keyboard navigation

Use Tab and Shift+Tab to move between controls. Up and Down move through the
form or the selected table. Left and Right move between adjacent buttons.
Enter or Space activates a focused button or toggle. In text fields, Space
inserts a space and Left and Right move the cursor. Dropdowns keep their
normal selection keys.

On a job row, Enter moves to the job settings. In **Jobs**, Ctrl+D opens
read-only **Details**, Ctrl+R refreshes task observations, and Escape returns.
Opening details never launches or resumes a build.

## Settings

The TUI reads `scripts/build_harness/tui/settings.json` on startup for defaults,
then overlays `scripts/build_harness/tui/settings.local.json` if present.

**Isolated** detects the dedicated `colima-rlm-builds` context when present,
otherwise the current local Docker context, and pins the installed
`rlm-base:latest` image at review. You can override either under **Advanced Docker settings**.
To save overrides across sessions, set
`isolated_context` to your local Docker context name and `isolated_image` to
the full `sha256:` image ID in `settings.local.json`. An asterisk marks
required fields. The Dev Hub defaults to the Salesforce CLI selection.
You can choose a different saved Hub or enter its alias. The build profile
picker reads scenarios from the selected revision.

Set `default_org_shape` to preselect a shape in step 1.
Set `theme_mode` to control the palette:

- `auto` (default): use terminal/Textual default light-vs-dark mode
- `light`: force Salesforce-inspired light palette
- `dark`: force Salesforce-inspired dark palette

Set `persistent_logging` to control run artifact capture:

- `true` (default): write each TUI build run to `.harness/tui-runs/<run_id>/`
- `false`: disable persistent run artifacts (UI log still works)

Set `delete_org_on_failure` to control scratch org cleanup after a failed build:

- `true` (default): automatically delete the scratch org created in this run
- `false`: preserve the org for inspection after failure

Example:

```json
{
  "default_org_shape": "ent",
  "theme_mode": "auto",
  "persistent_logging": true,
  "delete_org_on_failure": true
}
```

If the value does not match a known `orgs.scratch` key from `cumulusci.yml`,
the TUI falls back to the first shape in the list.

## Local build controls

- Step 1: choose scratch org shape, then `Next`
- Step 2: set Dev Hub, alias and days, then `Next`
- Step 3: search and toggle runtime flags, then `Start Build`
- Step 4: watch output, use `Stop Build` while running; after completion it becomes `New Build`
- Command Palette (`Ctrl+P`): run `Set Default Org` to persist the highlighted/current org shape to `settings.local.json`
- Command Palette writes user overrides to `settings.local.json` (keeps repo defaults clean)
- Use **Exit** or Ctrl+X to exit the application. Escape goes back on setup and wizard screens; on the home screen it exits the application. The isolated review screen only goes back after its check or submission has finished.
- Quitting during a build stops the running step and waits for it to clean up, usually a few seconds; a step that has not ended after 30 is killed. `Delete Org and Exit` deletes the org after that; press `Ctrl+Q` before the check of that delete has started and the org can be left, with the warning. That includes the moment in which a build that has ended still tidies up. Once the check has started, closing waits for it. If the build fails while the question is open, nothing is deleted until you choose; `Back` lets the automatic cleanup run. If it succeeds or is cancelled meanwhile, `Delete Org and Exit` sends one checked delete when the window has not handled that result yet. When it has, it sends nothing, and the terminal gives the recorded id, to compare with `sf org display`, or says that none was recorded. The terminal warns whenever it could not confirm that the org was deleted, for the last build started in the window. The wait for a check and delete has no limit beyond the commands' own: about two minutes at worst. Don't end the wait with `kill -9`: the step would run on alone
- `Stop Build` and quitting both say when a step did not stop in time and was killed, and name the process and anything a data load left behind

## Local build notes

- The TUI materializes a run-scoped `cci_project` workspace under `.harness/tui-runs/` and executes `cci` commands from that workspace so runtime flag overrides affect CCI `when:` behavior.
- Robot output for the run goes to `robot_results/` beside that `cci_project`, not to the repo's `robot/rlm-base/results/`. A successful build removes it with the workspace. A failed or cancelled build that wrote Robot output keeps `.harness/tui-runs/tui-workspace-<UTC stamp>-<alias>-<suffix>/robot_results/` (regardless of `persistent_logging`); delete those folders by hand when done. A Robot wrapper's error names `.../cci_project/robot/rlm-base/results/<suite>_<timestamp>/log.html`; the TUI deletes `cci_project/`, so open the same folder under the sibling `robot_results/` instead.
- Scratch org lifecycle is intentionally split for timing analysis:
  - `cci org scratch <shape> <alias> --days <n>` registers the alias/config, adding `--devhub <hub>` when a hub is selected
  - `cci org info <alias>` forces org materialization before `prepare_core`
- `prepare_rlm_org` execution uses top-level step parsing and `when` evaluation from the harness runner (`scripts/build_harness/harness.py` and `scripts/build_harness/harness/` modules).
- Before it creates an org, the run checks the selected flags against `config/flag_rules.yml`. Flags that contradict each other end the run with the rule's message; a warning is only printed. The override (`flag_rules_allow`) is not a true/false flag, so set it in `cumulusci.yml` ([how](../../../docs/guides/build-harness.md#contradicting-flags)).
- Flag groups and inline descriptions are sourced dynamically from `project.custom` comments/order in `cumulusci.yml`.
- Step 2 pre-fills a valid, low-collision alias using `<shape>-tui-<4char>`.
- If a run fails after scratch org creation, the TUI deletes that org by default (only if it was created in the current run). Set `delete_org_on_failure` to `false` in `settings.local.json` to preserve the org for inspection.
- Before each delete, also for `Delete Org and Exit`, the TUI checks that the alias still names the org that this build signed up. It records the org's id and its Salesforce CLI alias after the signup, and compares that id with the one the alias names now, for the Salesforce CLI and for CumulusCI. If no id was recorded, an id cannot be read or they differ, it sends no delete and prints `Could not confirm that '<alias>' was deleted: Scratch deletion skipped: ...` with the reason.
- The terminal suggests delete commands only when that check matched and the delete then failed or timed out. Otherwise it gives the recorded id, to compare with `sf org display` before you delete anything: the alias may name another org by now.
- Limits of that check:
  - The delete itself goes by alias, as in the harness. If the alias is given to another org between the check and the delete command, or during the signup before the id is read, that other org is the one named. The check narrows that window and does not close it.
  - If the id cannot be read after the signup, the TUI goes on with the build, where the harness stops. A later cleanup then deletes nothing and says so.
  - Stopping a build during the signup gives no warning that an org may remain.
  - After a delete that could not start or timed out, the terminal does not give the reason.
- Output screen behavior:
  - `Total Elapsed` freezes on success/failure/cancel
  - active step duration updates live in the table
  - step table auto-scrolls to newly started rows
  - a large completion banner is shown for success/failure/cancel
