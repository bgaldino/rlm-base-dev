# Where to run a build, and the checks before it

Part of the `build-harness` skill ([`SKILL.md`](../SKILL.md)). Read this when a run stops with target `project_root_flags` or
`flag_rules`, when a build has to start from an unusual folder or a new clone, or before changing those checks.

## Where to run a build

Run the local harness or TUI from a regular clone or a linked Git worktree registered with
`git worktree add`. No live build from a linked worktree has been run yet, so that path is not yet verified live. The harness uses the checkout containing its scripts, including local edits.
Use that checkout for resume too. For isolated builds see the [Docker guide](../../../docs/guides/isolated-docker-builds.md).

- CumulusCI searches upwards for a `.git` directory. A linked worktree has a `.git` file.
  Running CCI directly there can select the enclosing checkout or miss the project entirely.
  Even a successful `cci project info` in that folder cannot tell you which checkout it selected.
- The CLI and TUI run CCI inside the scenario's generated `cci_project/`. For a regular clone
  the workspace still links the checkout's `.git` directory. For a linked worktree the harness
  checks Git's registration in both directions, creates a workspace `.git` directory with a private
  copy of the worktree's HEAD and index, and uses the shared Git directory for configuration and refs.
  This keeps the worktree's branch and commit, scenario flags, task code and Robot output together.
  Generated files can still change the source checkout through workspace links.
- If the project fails preflight, check `git worktree list`, check that the worktree has not moved
  or lost its registration, and remove environment overrides for CCI project discovery. Do not
  point `CUMULUSCI_REPO_ROOT` at the worktree. That would skip the generated flags and Robot paths.

## Project and flag checks

Before creating or resuming an org, `execution.py::verify_project_flags` runs these checks.

- Require a workspace `.git` directory and reject CCI root overrides. Matching defaults
  alone cannot identify the right checkout.
- Run `cci project info` in the workspace, without an org. Compare each expected
  boolean flag with the exact value CCI loaded under `custom:`. Nested `when:`
  conditions use that same configuration. Lists are skipped. Missing, conflicting
  or unreadable flags, or no booleans to compare, fail the check.
- Inspect the `preflight` row for `project_root_flags` in `step_results.jsonl`.
  A mismatch reports the flag and loaded value. The CLI records `failed` on a
  new run or `resume_blocked` on resume. The TUI emits `run_failed` and returns 20.
- Only a CLI timeout counts as transient. A missing executable, nonzero exit or
  bad setup needs repair. A transient resume failure leaves the checkpoint and
  org untouched. After two retries, the result becomes `manual_fix_required`.
  The log keeps the underlying timeout. Count consecutive transient failures
  at the tail of this run's step log. A later valid row resets the count.
  A new run starts a fresh budget.
- Parsing caveat. CCI prints continuation lines for multiline values without
  quoting. A continuation shaped like a key can appear to be a flag or end
  the block. Conflicting duplicates fail safely, but a lone duplicate-looking
  line is indistinguishable from a real key. See the fixture in
  `tests/build_harness/fixtures/cci_project_info.txt`.

- After that check the harness and the TUI check the flags against `config/flag_rules.yml` (`tasks/flag_rules.py`). A broken error rule stops the scenario with target `flag_rules`, before any org is created or resumed; a warning is printed. The override, `flag_rules_allow` in the scenario's `flag_overrides`, names single rules. See [Contradicting flags](../../../docs/guides/build-harness.md#contradicting-flags). `prepare_core` step 0 repeats the check inside the build.
- **A new clone or worktree has no `.env.local`.** Git ignores that file, and it is where a workstation keeps the Chrome for Testing
  pair (`CHROME_BINARY`, `CHROMEDRIVER_PATH`). The harness and `./tui-cci` each read it only from the root of their own
  checkout (`harness.py::main`, `tui-cci`) and say nothing when it is absent. So a build from the new checkout runs without the
  pair: on stock Chrome when the `cci` in use has another driver or can install one, and otherwise it stops at
  `validate_setup` with `ChromeDriver` among the failed checks. Copy `.env.local` from the main checkout into the new checkout
  before you start or resume a build there. To see which browser a build used, read its `validate_setup` lines for
  `Chrome/Chromium` and `ChromeDriver`: with the pair in effect they end `(from CHROME_BINARY)` and
  `(from CHROMEDRIVER_PATH)`. A `resume` prints them again only when it re-runs `prepare_core`; otherwise the lines in its
  log are from the start of the build. A value already exported in the shell wins over the file, and direnv exports the
  file only inside the checkout it belongs to. [Measured: 2026-12-26, builds from new clones on a workstation with the
  pair set]
