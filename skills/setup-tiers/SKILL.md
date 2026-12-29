---
name: setup-tiers
description: >-
  What can I do here: find out which setup doors a person has (skill files only,
  Salesforce MCP Server, workstation, full build) and which skills they can use. Use
  when someone asks what this library can do for them, what to install, or when a
  skill's Needs line names a door that is not open; a hand check works with no Python,
  and a detector script is optional. To sign in or install something, use setup.
metadata:
  area: builds
  title: "Setup Tiers"
  router: "Find out what this setup can do: which doors are open and which skills are usable"
  min_door: "knowledge"
  full_doors: "knowledge"
---

# Setup Tiers — What Can I Do Here

<!-- BEGIN GENERATED: needs -->
**Needs:** these skill files only.
<!-- END GENERATED: needs -->

Every skill in this library names the setup it needs, as a **door**. This skill finds out
which doors the person in front of you has, and tells them which skills they can use and
what the missing doors would take. It only looks: it never installs, signs in or enables
anything.

| Door | What it is |
|---|---|
| `knowledge` | These skill files alone. Always open. |
| `mcp` | A Salesforce MCP Server connector on a prepared org. |
| `workstation` | Open only when all of these are present: the `sf` CLI with an unexpired org listed, Python, and the repository's files (plugin or clone). With only some of them it is `partly`. |
| `build` | A clone of this repository with CumulusCI found: the place to run direct CCI commands (a regular git clone with a `.git` directory; `build` includes `workstation`). The toolchain's versions are confirmed by `cci task run validate_setup` (needs no org), which is the authority. |

## Quick Rules

1. **Use the script when Python is present; the hand checks are for when it is not.**
   Run it by its **full path** from the person's own working folder (see The script). The
   hand checks differ in two ways: the hand org count cannot tell expired scratch orgs from
   live ones, so a non-zero count means "an org is listed; whether it is unexpired is
   unconfirmed" (the script answers that), and a failed `sf` is reported as unknown rather
   than folded into "no org".
2. **`mcp` is checked by you, not by a script.** Look in your own tool list for
   `discover` and `dispatch_readonly`. Both must come from the **same** Salesforce MCP
   Server connector. Clients add a prefix (for example `mcp__<server>__discover`) and may
   list tools as deferred; a deferred tool counts. Neither or one means the door is not
   open. The tool names can change in a later release; the current ones are in
   `mcp-integration/references/salesforce-mcp-server.md`.
3. **The script runs only `sf org list --json --skip-connection-status` and `cci version`**,
   takes no arguments and exits 0 whatever it finds (2 for a wrong argument).
4. **Report doors, then skills.** Name the open doors, then say which skills are fully
   usable, usable in part, or out of reach.
5. **Read a skill's need from the Needs line under its title** in that skill's own
   `SKILL.md`. It has one of two shapes: `**Needs:** To read and plan: <setup>. To run
   every step: <setup>.` or `**Needs:** To read, plan and run every step: <setup>.` (a
   skill with no setup says `these skill files only`). Map each phrase to a door:
   these skill files = `knowledge`; the phrase "the `sf` CLI or Python, and the repository
   files a step names (plugin or clone)" = `workstation`. A line that ends "this skill sets up what is
   missing" is the `setup` skill's own: it is usable now, whatever is missing. The `workstation` door is open only when the `sf`
   CLI lists an unexpired org, Python and the repository's files are all present, but when
   it is `partly`, do not sort workstation skills as out of reach wholesale: the detector's
   reason names the missing parts, and a workstation skill is usable when its steps use only
   parts that are present (a skill whose steps are Python scripts and tests over repository
   files needs no org). For each workstation skill the person asks about, read its steps and
   say which missing part, if any, it needs. A regular clone of this repository with CumulusCI found = `build`; `cci task run validate_setup` confirms the toolchain's versions. The router (`skills/README.md`, Needs column) shows the same as
   `minimum → full` (one door when they are equal), with a legend above the table, but it
   may be absent in a skills-only install; the Needs lines are the source. Do not keep
   your own list of skills.
6. **Name the next step, do not take it.** Each missing door has one place to send the
   person (below). Keep it to a sentence.
7. **Say only whether an unexpired org was listed.** A listed org means an authorization is
   stored for it; it does not prove the org still answers. An expired scratch org (marked
   `isExpired`) is not counted (the hand check cannot see the mark: it says "listed, expiry
   unconfirmed"). An empty list does **not** prove no sign-in is stored:
   `sf org list --skip-connection-status` still queries a scratch org's dev hub and drops
   the scratch org when the hub cannot be reached. So with an empty list say "no unexpired
   org was returned; sign-in is unconfirmed", never "no org is signed in", and do not send
   the person to sign in: have them run `sf org list` themselves and see `troubleshooting`
   first. A failed `sf` is unknown, not empty. Never print or repeat usernames,
   aliases, org ids or instance URLs.
8. **A repository path that is not present** (a `scripts/` file, a doc) can be read at
   `https://github.com/bgaldino/rlm-base-dev/tree/main/` followed by the path.

## DO NOT

- **DO NOT** install anything, sign in, or enable a plugin or connector for the person.
- **DO NOT** run any command beyond the hand checks as written (`command -v`, the
  `sf org list … | grep -c` check with its exit-status test, `cci version`) and the script
  below.
- **DO NOT** claim `mcp` from a script result; a script cannot see your connectors.
- **DO NOT** copy a list of skills into your answer from memory; read the Needs lines.
- **DO NOT** write an org name, alias or id into a reply or a file.

## Entry Conditions

| Situation | Use this skill? | Notes |
|---|---|---|
| "What can I do here?", "what do I need to install?" | Yes | Do the hand checks, then report. |
| A skill's Needs line names a door you cannot confirm | Yes | Check that door, then say what is missing. |
| A person wants an org connected, or the `sf` CLI, Python or the repository files installed | No | Use [`setup`](../setup/SKILL.md). It asks before each install. |
| A person wants the toolchain set up or repaired | No | Use `toolchain`. |
| A person wants to connect through the MCP Server | No | Read `mcp-integration/references/salesforce-mcp-server.md`. |

## Hand checks (when Python is not available)

Run these yourself, in order, and write down yes or no for each.

1. **`sf` on PATH.** Ask the shell whether `sf` exists (`command -v sf`). If it does,
   count the listed orgs without showing them, and look at `sf`'s own exit status first:

   ```sh
   out=$(sf org list --json --skip-connection-status 2>/dev/null); rc=$?
   if [ "$rc" -eq 0 ]; then printf '%s\n' "$out" | grep -c '"username"'; else echo "sf failed: $rc"; fi
   ```

   If it prints `sf failed`, the org check is **unknown**: say so and point to
   `troubleshooting`, not to login. A count of `0` (`grep` exits 1 then, which is normal
   here) means no unexpired org was returned and sign-in is **unconfirmed**: not "no org is
   signed in" (scratch orgs can be dropped from the list when their dev hub is
   unreachable). Have the person run `sf org list` themselves and see `troubleshooting`
   before any login. A count above zero means **an org is listed; whether it is unexpired
   is unconfirmed**: the output is hidden, so the `isExpired` marks cannot be applied (an
   expired-only list also counts). Report the org part as "listed, expiry unconfirmed",
   repeat no value from the output, and for a step that needs a working org have the person
   run `sf org list` and confirm none of the entries they will use is marked expired.
2. **Python on PATH.** `command -v python3` or `command -v python`. (The script never reports Python missing: it is running under one.)
3. **This repository's files.** Starting at this script's folder and going up (that folder
   and up to 8 parents), look for the one that holds `scripts/verify_org_state.py`; if none
   does, do the same from the current folder.  If neither does, only the skill files
   are installed. The folder found is the repository root.
4. **A clone here.** Builds run from the current folder, so only the current folder can
   open build. Find the nearest folder with a `.git` entry of any kind, starting there and
   going up (that folder and up to 8 parents); a current folder inside a `.git` folder is in
   no working tree. `GIT_DIR` and `GIT_WORK_TREE` are not consulted. The nearest `.git` entry
   decides, and you never climb past it to a parent clone:
   - a `.git` **directory** beside a `cumulusci.yml` and `scripts/verify_org_state.py`: a
     clone. A plain subfolder of a clone has no `.git` of its own and belongs to it.
   - a `.git` **file** (a worktree or a submodule, even one nested under a main clone, such as
     `<main>/.claude/worktrees/x`): unsafe for direct CCI because it could load another
     checkout's configuration. The build harness and Build Manager can run from a registered
     linked worktree using a private CCI project. Use a regular clone for direct CCI. The repository files are
     still there, so `workstation` is unaffected.
   - a `cumulusci.yml` without that marker is another project's clone, not this repository's.
   - a copy a client keeps for a plugin is never a clone, even with a `.git` directory: its
     resolved path has the folders `plugins/cache`, `plugins/marketplaces` or
     `.tmp/marketplaces` (whole names, any case).
     The client replaces it on update, so nobody should build or work there.
   Report build as not open when the current folder is not in a clone (partly when `cci`
   works, closed when it does not), however you got there. If the repository root from
   check 3 is itself in a clone, the next step is to `cd` to that clone (give its path) and
   run from there. If it is in a plugin's copy, never send the person into it: they work from
   their own folder and run its scripts by full path, and to build they follow `toolchain` and
   use a clone of their own. If a clone is found, is `cci` on PATH, and does `cci version` print a line
   containing `CumulusCI version`? (It may exit non-zero offline; the line is enough.)
5. **MCP.** Rule 2 above.

Reading the answers:

- `knowledge`: open.
- `mcp`: open when check 5 is yes.
- `workstation`: open when all of these are present: `sf` with an unexpired org listed
  (by hand, a non-zero count is only "listed, expiry unconfirmed": report the door as open
  if the org you will use is unexpired, otherwise `partly`), Python, and the repository's files (check 3
  is yes; a git worktree has them). With only some of them it is `partly`
  (no unexpired org returned, `sf` failing, `sf` or Python missing, or only the skill files
  installed); report which parts are present and which are missing, with an empty org list
  as "no unexpired org was returned, so sign-in is unconfirmed", never org details. `partly` is not closed: see
  Reporting.
- `build`: open when `cci` works and a clone with a `.git` directory is found (check 4; a worktree gives `partly`), and `workstation` is open; never
  more open than `workstation`. Partly when only part of that holds. When it is open, the
  next step is always to run `cci task run validate_setup` from the clone to confirm the
  toolchain's versions, SFDMU included; that task, not this check, is the authority.

## The script

Run it by its full path from the person's own working folder:

```sh
python3 "<skill_dir>/scripts/detect_doors.py"
```

`<skill_dir>` is the absolute path of the folder that holds this `SKILL.md`. The repository files are looked for from the script's folder up, then from the current folder up (each examines that folder and up to 8 parents); a clone is looked for only from the current folder up, where builds run; a clone around the files found only gives a `cd <clone>` step, and a plugin's copy gives none: the next step is the person's own folder. It prints a table of door,
state (`yes`, `partly`, `no`), why and next, then a line reminding you that `mcp` is
yours to check. For `partly` the reason has two lines, `present: ...` and `missing: ...`, naming each part (`sf`, an org, Python, the repository files), and the next step covers each once, ending with one "run this again". A missing
Python gets its own step, and it and the missing-files step name the `setup` skill; only a missing `sf` also gets the install page straight away. An empty org list says "no unexpired org was returned, so sign-in is unconfirmed" and sends the person to run `sf org list` and the `troubleshooting` skill before the `setup` skill's sign-in; a failed `sf org list` goes to `troubleshooting` only. Only the current folder's checkout can open the build door, so neither a plugin's files nor the script's own clone hide or stand in for it. It never raises: a missing tool, a timeout or unreadable output becomes
`partly` or `no` with a plain reason. It is standard library only and runs on an older
Python.

## Reporting

1. Say which doors are open, partly open or closed, from the hand checks or the table.
2. For skills, read each skill's **Needs** line: the "To read and plan" setup is its
   minimum door and the "To run every step" setup is its full list (the router shows
   `minimum → full`; when only "To read, plan and run every step" appears, minimum and
   full are the same). When a skill's full list names more than one door, they are
   alternatives: any one of them runs every step. `build` counts as `workstation`. A skill
   is **fully usable** when any door in its full list is open (for `build`, once
   `validate_setup` passes), **usable for reading and
   planning** when only its minimum door is open, and **out of reach** otherwise.
   When `workstation` is `partly`, do not sort workstation skills as out of reach
   wholesale. The detector's reason names the missing parts; a workstation skill is usable
   when its steps use only parts that are present (for example, a skill whose steps are
   Python scripts and tests over repository files needs no org), so for each workstation
   skill the person asks about, read its steps and say which missing part, if any, it needs.
   When listing many skills at once, put workstation skills under "may work: depends on the
   step" with the missing parts named, not under out of reach. Other `partly` doors
   (`build`) count as closed for this sorting.
   A door is the setup a skill asks for, not what the org holds, and the router does not show
   the second. Where a skill the person asks about has an **Org needs** line under its Needs
   line, add, whichever way the skill sorts, that the steps that use what that skill's
   `references/org-needs.md` lists need it to be in the org. This skill does not run its
   queries; `setup`'s closing step says when to.
3. Keep the answer short: doors, what they unlock, and the one next step per closed door.
   For a `partly` `workstation`, say which parts are present and which are missing.

## What each missing door takes

| Door | Where to go |
|---|---|
| `workstation` | This library's [`setup`](../setup/SKILL.md) skill: it installs what is missing (the `sf` CLI, Python, this library's plugin or a clone for the repository files), asking first, and walks the person through signing in. For a missing org, first have them run `sf org list` themselves (see `troubleshooting`): an empty list is not proof that no sign-in is stored, so send them to sign in only if it shows none. The plain alternative is the Salesforce CLI's own install page, `https://developer.salesforce.com/tools/salesforcecli`. Salesforce's sf-skills collection also has setup and login commands, in its `salesforce-development` plugin [Read: 2026-12-23, version 2.11.0]; its hooks need a POSIX host and Python. When it is installed, `setup` uses it for the `sf` check. This repository's files come from the plugin or clone routes in `docs/guides/agent-skill-discovery.md`. |
| `build` | Follow this library's `toolchain` skill. |
| `mcp` | Read `mcp-integration/references/salesforce-mcp-server.md`. |

## Examples

- *"What can I do here?"* with only the skill files: `knowledge` open; `mcp` unknown until
  you look at your tools; the rest closed. Say which skills are readable and point to the
  `workstation` row above for more.
- *A skill says it needs `workstation` and `sf org list` returned no unexpired org:* report
  `workstation` as partly open ("`sf` is installed; no unexpired org was returned, so sign-in
  is unconfirmed") and ask the person to run `sf org list` themselves (see `troubleshooting`)
  before the `setup` skill's sign-in. Do not sign in.

## Validation Checks

Offline: `python tests/test_detect_doors.py` (in a clone) covers the detector with injected
tools and never starts a real process: no tools, `sf` with an empty list (unconfirmed, never "no org is signed in"), expired orgs, `sf`
printing garbage, failing or timing out, `cci` printing its banner and then stalling, missing Python, a skills-only install, the root search (above
the script, then the current folder, the script's root winning for the files), the clone
search (only the current folder's checkout opens build, so a plugin's files above the script never hide a clone around it and the script's own clone, from a folder in no repository, an unrelated repository, a worktree, a folder too deep or unreadable, or a `.git` folder, gives only the `cd <clone>` step; another project's clone without the repository marker does not count), a git worktree, including one nested under a main clone (workstation still open, build `partly`), a plain subfolder of a clone (still a clone), entries without a `username` not counted as orgs, a plugin folder versus a
clone (the cache copy and the marketplace clone of Codex and of Claude Code, with and without `cci`), `cci` with and without its version line, and that an argument runs nothing. It also checks that the script imports only the standard library
and has no install or login argument.

Review checks before you answer: you ran only the hand checks or the script, you took no
setup step, and your reply contains no org name, alias, id or URL.
