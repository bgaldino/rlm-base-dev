---
description: List, claim, release or close a durable todo pack in the artifacts tracker
argument-hint: list | show <id> | claim <id> | release <id> | close <id> --pr <n> (or --no-pr)
---

Operate the durable todo tracker, following `skills/todo-tracker/SKILL.md`.

Requested: **$ARGUMENTS**

The tool is `python .agents/artifacts/todos/index.py`. It does the stamping, git
`mv`, index regeneration, validation, commit and push — **do not hand-edit pack
frontmatter.** If `.agents/artifacts/` is missing, the tracker is not cloned on this
workstation; see the skill's *First run* section and stop rather than guessing at
what the tracker holds.

Map the argument to a subcommand:

- **`list`** (or no argument) — `index.py list`. Report open items with claim age,
  blockers and bundles. Flag anything showing **⚠ STALE**.
- **`show <id>`** — `index.py show <id>`. Read the **whole** pack, not just the
  title: *Already established* and *Do not redo* are what stop you re-deriving work
  already paid for.
- **`claim <id>`** — `index.py claim <id>`. It pulls, stamps and **pushes**; the push
  is what makes a simultaneous claim collide instead of duplicating a day of work.
  If it refuses or the push is rejected, someone else holds it — pull, re-read, pick
  something else. Never work a claimed item in parallel.
- **`release <id>`** — `index.py release <id>`. Release only for an actual
  handoff, abandonment, or explicit decision to park the item for another owner.
  Record remaining work and the branch/uncommitted-change locations in the pack
  log first. Keep the same claim through implementation, CI, review rounds,
  follow-up fixes, and approval waits; ending a turn or pass is not a release event.
  Record the current PR/head, review/CI state, and next action without resetting
  the claim timestamp. Before releasing an apparently stale claim, check the pack
  log and linked PR for ongoing ownership and record the evidence and reason.
- **`close <id>`** — **rewrite the body first**: replace *What and why* with an
  **Outcome** (what was delivered and where), keep *Already established*, and add
  durable findings plus any follow-on work split out. Then
  `index.py close <id> --pr <n>`, naming the pull request that delivered the pack
  (repeat `--pr` for several), or `--no-pr` when none did; one of the two is
  required. If the request gives neither, take the PR from the pack's log and check
  it on GitHub; never pass `--no-pr` just to get past the refusal. `close`
  also refuses a pack with no `## Outcome` section, or with an unticked `- [ ]`
  acceptance item (outside the log) that does not end in `→ NNN`, naming the other
  pack that now owns it. Either refusal means the closeout is not finished, so
  finish it rather than passing `--force`. Close on **agreed
  acceptance**: honor any user-required review, merge-approval, or landing gate;
  green checks alone do not satisfy those gates. When acceptance does not require
  landing, close on verified delivery and state that it is unmerged. `close`
  clears the claim; do not release it separately between review and acceptance.
  If the pack names a `github_issue`, close that too, citing the PR or commit.

Two rules worth repeating because breaking them is silent:

- `claimed_by` is a **person**, never an agent.
- `bgaldino/rlm-base-dev` is **public**. Anything going into a GitHub issue must
  carry no org aliases, instance URLs, or unreleased-release detail — the issue is a
  public-safe pointer, the pack is the payload.

Finish by running `python .agents/artifacts/todos/index.py --check`; it must report
0 problems and a current index.
