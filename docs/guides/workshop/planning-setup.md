# Implementation planning: set up your pack and watch it fill

[Workshop index](README.md) · [Example prompts](../example-prompts.md) · [Prep page](../partner-workshop-prep.md) · [Cheat sheet](attendee-cheat-sheet.md)

On Day 2 you plan a Revenue Cloud build from the QuantumBit Commercial Quoting & Costing
Tool, a fictional workbook your facilitator shares. The
[implementation-planning skill](../../../.cursor/skills/implementation-planning/SKILL.md)
asks you intake questions, writes the plan, and stops for your approval before anything
is built. Every file the plan and the build create goes into one folder, the **pack**.

This page gets the pack onto your machine where you can see it, so you can read the plan
as it is written and watch the pack fill in as the build runs. Do it before the session
starts: it takes about five minutes.

**You need:** a coding agent (Claude Code, Cursor, Codex or Copilot) and the workbook
file from your facilitator. The implementation-planning skill's Needs line asks for the skill files alone to read and
plan (`knowledge`). The
setup script in step 1 is one of the repository's files, so it comes with a clone or a
plugin install, and not with the skills zip or the installer
([discovery guide](../agent-skill-discovery.md)). It has been run from a clone, and from
a copy of the repository with no git data, which is how a plugin install keeps it. It has
not been run from a real plugin install. You do not
need the build toolchain to plan; a build that follows an approved plan needs what each
skill it uses says on its Needs line. On Windows, work inside WSL, as for the rest of the
workshop.

## 1. Create the pack

From the root of your Foundations clone, run the setup script with the path to the
workbook you downloaded:

```bash
scripts/bash/setup-workshop-pack.sh "<path to the workbook .xlsx>"
```

It creates `qb-workshop-pack` **beside** your clone, never inside it. For a clone at
`~/Documents/GitHub/revenue-cloud-foundations`, that is
`~/Documents/GitHub/qb-workshop-pack`. The last line it prints is the pack's full path:
keep it, you need it in steps 2 and 3. To put the pack somewhere else, pass the folder as
a second argument.

**From a plugin install** there is no clone to put the pack beside, so the folder is
required. Run the script by its full path under the plugin's install folder (ask your
agent where the plugin is installed) and give the pack folder:

```bash
"<install folder>/scripts/bash/setup-workshop-pack.sh" "<path to the workbook .xlsx>" "$HOME/qb-workshop-pack"
```

Without the second argument it stops and asks for one. It writes nothing into the install
folder. Wherever this page says "your Foundations clone", read "the session where the
plugin is installed".

**With only the skill files** (the zip or the installer) the script is not there. Use a
plugin install or a clone for this page.

The script:

- checks the workbook is the workshop's revision 1.2 (by checksum) and stops if not;
- creates the empty folders listed in step 4, and `source/` with the workbook in it;
- makes the pack its own local git repository, with one commit;
- refuses a folder that already has files, a symbolic link, and any folder inside a git
  repository (the Foundations clone included).

It writes no plan and no build files. Those come from your session.

## 2. Make the pack visible to you and to the agent

Start the agent in your **Foundations clone**: the skills and the repository's files are there.
The pack is a second folder, so open it as well, or you will not see what the agent
writes there.

| Agent | Open the pack |
|---|---|
| Claude Code (terminal) | Start with `claude --add-dir <pack path>`, or type `/add-dir <pack path>` in a running session |
| Claude desktop app (Code tab) | Ask Claude to add `<pack path>` to the session, and approve the request. The file pane only opens files in the session's folders |
| Cursor or VS Code | **File → Add Folder to Workspace…** and pick the pack (or run `cursor --add <pack path>`) |
| Other agents | Open the Foundations clone, and give the pack's full path in the starting prompt |

Whatever the agent, also keep the pack open in Finder, File Explorer or your editor's file
tree. That view never depends on the agent.

## 3. Start the plan

Start a **new** session, so it plans from the workbook alone. Paste this, with your pack's
full path in place of `<pack path>`:

```text
Use the implementation-planning skill to plan a Revenue Cloud build from the workbook
at <pack path>/source/qb-commercial-tool-v1.2.xlsx.
The plan and every build file live in <pack path>, a private pack beside this
Foundations clone. Write plan.md there, and nothing under the Foundations clone.
Ask me the intake questions first, one at a time. Stop for my approval before you
build anything. Each time you write or change a file, give me its full path.
```

What happens next:

1. **Intake.** The agent reads the workbook and asks you questions about purpose, scope,
   where the build lives and how to split the work. It writes nothing until you answer.
2. **The plan.** `<pack path>/plan.md` appears and fills in section by section: decisions,
   the mapping to Revenue Cloud, golden tests, phases, risks.
3. **Approval.** The agent stops and waits. Nothing is built before you approve.
4. **The frozen copy.** When you approve, the plan is copied to `plan-as-approved.md`.
   From then on `plan.md` is revised to match what was built, and the frozen copy keeps
   what was predicted.

## 4. Watch the pack fill in

| When | Where to look |
|---|---|
| After intake | `plan.md` |
| At approval | `plan-as-approved.md` |
| Extraction (phase P1) | `tools/` (the converter), `tests/` (its acceptance tests), `design/` (the design model), `golden/` (the golden values) |
| Live spikes | `spikes/<area>/`, one write-up per spike |
| Build phases | `catalog/`, `cml/`, `pricing/`, `billing/`, `approvals/`, `rounds/`, `ux/`, `dro/`, `lifecycle/`, `sessions/`, `harness/` |
| Every gate | `verification/` (the verification ledger) and section 7 of `plan.md` (the evidence log) |
| Fresh-org load and sign-off | `validation/`, `walkthrough/` |

The pack is a git repository, so its history is a timeline of the build. From any
terminal:

```bash
git -C <pack path> log --oneline
```

```bash
git -C <pack path> status --short
```

The first lists each step the session committed. The second shows files written since the
last commit.

## If you cannot find the plan

- **Ask the agent for the path:** "Print the full path of `plan.md` and every file you
  wrote this session." Then open that path yourself.
- **It is in a temporary or scratch folder** (a path with `tmp`, `temp` or `scratchpad`
  in it): ask the agent to move it into `<pack path>`. Temporary folders can be cleared
  at any time.
- **It is inside the Foundations clone:** move it to the pack and commit nothing in the
  clone. The plan and the build belong in the pack, not in the public repository.
- **The agent says it cannot access the pack:** repeat step 2, then ask it to try again.
- **The pack folder doesn't exist:** step 1 didn't finish. Run it again and read its
  last line.

## Start over

To plan again from scratch, rename or delete the pack folder, run step 1 again, and start a
new session. Don't give a new session another pack's plan: a plan written from the
workbook alone is the one the workshop compares.
