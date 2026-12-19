---
name: setup-tiers
description: >-
  What can I do here: find out which setup doors a person has (skill files only,
  Salesforce MCP Server, workstation, full build) and which skills they can use. Use
  when someone asks what this library can do for them, what to install, or when a
  skill's Needs line names a door that is not open; a hand check works with no Python,
  and a detector script is optional.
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
| `knowledge` | The skill files alone. Always open. |
| `mcp` | A Salesforce MCP Server connector on a prepared org. |
| `workstation` | The `sf` CLI, Python and this repository's files (plugin or clone), with an org signed in. |
| `build` | A full clone with the build toolchain (`build` includes `workstation`). |

## Quick Rules

1. **Do the hand checks first.** They need no Python and are enough on their own.
2. **`mcp` is checked by you, not by a script.** Look in your own tool list for
   `discover` and `dispatch_readonly`. Both present means the door is open; neither
   or one means it is not.
3. **The script is optional.** `scripts/detect_doors.py` in this folder checks
   `workstation` and `build` and prints a small table. It runs only `sf org list --json --skip-connection-status`
   and `cci version`, takes no arguments and always exits 0.
4. **Report doors, then skills.** Name the open doors, then say which skills are fully
   usable, usable in part, or out of reach.
5. **Read a skill's need from its Needs line** (under its title) and from the router's
   Needs column in `.cursor/skills/README.md`. Do not keep your own list of skills.
6. **Name the next step, do not take it.** Each missing door has one place to send the
   person (below). Keep it to a sentence.
7. **Say only whether an org is signed in.** Never print or repeat usernames, aliases,
   org ids or instance URLs.

## DO NOT

- **DO NOT** install anything, sign in, or enable a plugin or connector for the person.
- **DO NOT** run any command beyond the hand checks and the script above.
- **DO NOT** claim `mcp` from a script result; a script cannot see your connectors.
- **DO NOT** copy a list of skills into your answer from memory; read the Needs lines.
- **DO NOT** write an org name, alias or id into a reply or a file.

## Entry Conditions

| Situation | Use this skill? | Notes |
|---|---|---|
| "What can I do here?", "what do I need to install?" | Yes | Do the hand checks, then report. |
| A skill's Needs line names a door you cannot confirm | Yes | Check that door, then say what is missing. |
| A person wants the toolchain set up or repaired | No | Use `toolchain`. |
| A person wants to connect through the MCP Server | No | Read `mcp-integration/salesforce-mcp-server.md`. |

## Hand checks (no Python needed)

Run these yourself, in order, and write down yes or no for each.

1. **`sf` on PATH.** Ask the shell whether `sf` exists (`command -v sf`). If it does,
   run `sf org list --json --skip-connection-status` and read only whether any list in
   the result is non-empty; repeat no value from it (no username, alias, id or URL).
2. **Python on PATH.** `command -v python3` or `command -v python`.
3. **A clone here.** Is there a `cumulusci.yml` in the current folder or a parent? If
   so, is `cci` on PATH and does `cci version` succeed?
4. **MCP.** Are `discover` and `dispatch_readonly` among your own tools?

Reading the answers:

- `knowledge`: open.
- `mcp`: open when check 4 is yes.
- `workstation`: open when `sf` and Python are both present and an org is signed in;
  partly when `sf` is present but no org is signed in, or only one tool is present.
- `build`: open when `cci` works and a `cumulusci.yml` is found; partly when only one
  of the two holds.

## The script

From a folder where the skill files are (clone or installed), run:

```sh
python3 .cursor/skills/setup-tiers/scripts/detect_doors.py
```

Use the path where the skill is installed. It prints a table of door, state (`yes`,
`partly`, `no`), why and next, then a line reminding you that `mcp` is yours to check.
It never raises: a missing tool, a timeout or unreadable output becomes `partly` or `no`
with a plain reason. It is standard library only and runs on an older Python.

## Reporting

1. Say which doors are open, partly open or closed, from the hand checks or the table.
2. For skills, read each skill's **Needs** line, or the Needs column of the router. A
   skill is **fully usable** when every door in its full list is open, **usable in part**
   when only the door it names as its minimum is open, and **out of reach** otherwise.
3. Keep the answer short: doors, what they unlock, and the one next step per closed door.

## What each missing door takes

| Door | Where to go |
|---|---|
| `workstation` | The sf-skills `salesforce-development` plugin has the setup and login commands; send the person there rather than repeating them. |
| `build` | Follow this library's `toolchain` skill. |
| `mcp` | Read `mcp-integration/salesforce-mcp-server.md`. |

## Examples

- *"What can I do here?"* with only the skill files: `knowledge` open; `mcp` unknown until
  you look at your tools; the rest closed. Say which skills are readable and point to the
  `workstation` row above for more.
- *A skill says it needs `workstation` and `sf` has no org:* report `workstation` as
  partly open ("`sf` is installed but no org is signed in") and name the plugin's login
  step. Do not sign in.

## Validation Checks

Offline: `python tests/test_detect_doors.py` (in a clone) covers the detector with injected
tools: no tools, `sf` without an org, `sf` printing garbage or timing out, and a clone
with and without `cci`. It also checks that the script imports only the standard library
and has no install or login argument.

Review checks before you answer: you ran only the hand checks or the script, you took no
setup step, and your reply contains no org name, alias, id or URL.
