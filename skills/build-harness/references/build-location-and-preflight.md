# Where to run a build, and the checks before it

Part of the `build-harness` skill ([`SKILL.md`](../SKILL.md)). Read this when a run stops with target `project_root_flags` or
`flag_rules`, when a build has to start from an unusual folder or a new clone, or before changing those checks.

## Where to run a build

Run the local harness or TUI from a regular clone or a linked Git worktree registered with
`git worktree add`. The harness uses the checkout containing its scripts, including local edits.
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

- Before creating or resuming an org, `execution.py::verify_project_flags` first requires the workspace's
  `.git` directory and rejects active CCI root overrides. This catches a wrong root even if the enclosing
  checkout's defaults match the scenario. Second, it runs `cci project info` in the workspace (read-only, no org, about 0.6 seconds) and compares the boolean flags (the only values `when:` reads; the `rlm_*_api_names`, `ps_*` and `dt_*` lists are skipped) with what CumulusCI loaded, exactly (`True`/`False`). A mismatch, a boolean flag absent from the output, a missing `custom:` block (or one with no flags under it), or no boolean flag to check stops the scenario with target `project_root_flags`, phase `preflight` (`status: failed` on `run`, `resume_blocked` on `resume`; the failure is also recorded as a `preflight` row in `step_results.jsonl`; the TUI's `run_build` emits `run_failed` and returns 20, a value the TUI app does not use), and a message naming each flag and the value CumulusCI loaded. Only a `cci` timeout is `transient`. A `cci` that cannot run (missing or not executable), any non-zero exit (its text is not pattern-matched: `cci project info` reads local files with no org call, so a number or name that happens to contain `503` or `timeout` must not read as a passing condition), and a wrong or unreadable setup are `deterministic`; the message carries the chosen line of stderr, or of stdout when stderr is empty. No preflight failure is left `unknown`. On `resume`, only a `transient` failure keeps `can_resume` true (the checkpoint and org are untouched); any other class sets it false, because an `unknown` class would make the policy recommend `resume` on every attempt and an agent following it would loop on exit 30. Even a transient failure is retried only twice: the consecutive transient `project_root_flags` rows at the end of `step_results.jsonl` are counted into `retry_count`. Any later row ends the run, including a step row, another preflight row, or the `success` `project_root_flags` row written when a later attempt passes after an earlier failure; unparsable lines and bytes that are not UTF-8 are skipped. After the second retry the result's `failure_class` is `deterministic`, its signature says the `cci` command timed out on repeated attempts, `can_resume` is false and the policy is `manual_fix_required` (the log row keeps `transient`). The budget is per run directory (its `step_results.jsonl`): `resume` reuses the directory and sees it, while every `run` allocates a new run directory (an existing run id is refused) and starts over, where a single timeout stays `rerun_full`. The parser reads `key: value` and `key:` lines directly under `custom:`. CumulusCI prints a multi-line string value's continuation lines as they are, at column 0 or indented, so lines not shaped like `key: value` or `key:` are ignored, and a column-0 line ends the block only when it is shaped like a top-level key. Limit: a continuation that is itself shaped like `key: value` is read as a flag. If it repeats a real flag with a different value the name is reported as ambiguous and the preflight fails for that flag instead of guessing; a continuation line that is the only occurrence of a name is not detected. A column-0 continuation shaped like a top-level key ends the block early, so flags after it are reported absent (it fails safe). `tests/build_harness/fixtures/cci_project_info.txt` is a trimmed capture of real `cci project info` output, parsed in a test. Every `when:` in the flow, nested tasks included, reads that same `project.custom`, so a matching check means the nested checks see the overrides. Measured 2026-11-24 from a regular clone: with `inapp` and `mcp` overridden on, CumulusCI's flow steps for `deploy_post_inapp`, `load_inapp_dataset` and `deploy_post_mcp` all saw them true from the workspace, and a plain checkout of the same files reported both false.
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
