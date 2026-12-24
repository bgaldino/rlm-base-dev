# Loader and gate runner in detail

Part of the `overlay-pack` skill ([`SKILL.md`](../SKILL.md)). Read this before writing or changing a loader or a gate runner. What to do
when a step fails is in `SKILL.md`.

## Loader

A loader must do the following. The proved loader is one Python file run with CCI's
Python, using only `cci` and `sf`.

**Stage.** Copy the pack to `<work>/stage/pack`, skipping `stage.exclude`. Create a
`foundations` link at `<work>/stage/foundations` pointing at a Foundations checkout
(a regular clone, not a worktree). Make each `metadata_copies` entry under
`<work>/stage/meta/<name>` and drop its listed files. The work folder is per org and
outside both repos. Restage on a load from the first step or with `--restage`; a
resume with `--from` reuses the existing stage.

**Resolve and run.** Flatten the layers into one ordered step list, fill the
placeholders, and run each step. `run` commands run with the Foundations checkout as
their working folder unless `cwd: pack`, so CCI finds its project. The sf alias is CCI's
prefixed form of the CCI alias (`<project>__<alias>`; `cci-orchestration`).

**Record.** Each step writes `<work>/logs/<NN>-<id>.log`, and `<work>/state.json`
records its exit, end time and seconds. On a nonzero exit, print the log's tail and
`resume with --from <id>`, then exit with the step's code.

The loader and gate-runner commands in `SKILL.md` → **Running a load** show how the proved build laid them out
(`tools/load.py`, `tools/gate.py` in the pack); yours take whatever names and paths
your pack gives them.

A person can do Setup-only steps while the loader runs earlier layers, since they need
only the base build. On the proved load the `check` passed when the loader reached it.

**Options.** The option table is in `SKILL.md` → **Loader behaviour**. An unknown `--from` or `--to` id is refused with the
list of ids, and `--dry-run` prints each resolved step's layer, id, kind, and command or folder.

## Gate runner

The load proves the build only when the gates' golden tests pass again on the new org.
A gate runner reruns them in the order they ran during the build:

- Run from the stage (`<work>/stage/pack`, with its `foundations` link), so result
  files land there, not in the pack. Refuse to run without a stage.
- Pass the IDs a later runner needs (an order, its root asset, quote IDs) from the
  earlier runner's result file, chosen by org and write time.
- Wait for decision-table refreshes to complete before pricing gates
  ([the wait rule](../../decision-tables/SKILL.md#wait-for-fresh-tables-before-pricing)), and refresh first where a
  test needs data the previous one changed.
- Record each runner's exit and keep going; stop a runner only when an input it needs
  is missing (exit 2). A `summary` reads pass and fail per case from the result files.
- Start each per-org runner from empty state; delete replay state carried in the stage.
