# Use the skills in your coding agent

This is the page for getting the skills into your coding agent. You can start with no
clone and no build tools: pick an install route below, then ask your agent to
use the [`setup-tiers`](../../skills/setup-tiers/SKILL.md) skill to see what
your setup can run. A clone stays the route for anyone who builds orgs or edits this
repository.

If you have only the repository's link, start with the README's
[Set up with your agent](../../README.md#set-up-with-your-agent): your agent can do the install, asking first.

## Which route

There are four ways to get the skills: the zip, the installer, the plugin and a clone.
Three avoid a clone.

- **Claude Code or Codex:** the plugin. It is the one route that brings the scripts without
  a clone.
- **You need the scripts on another client:** clone.
- **Skills only, any client:** the zip (about 2.1 MB) or the installer.

Which routes have been tried in which client is in [What was verified](#what-was-verified).

## Install routes

Each of the four is made from the one copy of the skills in the repository,
`skills/`: nothing is duplicated there. What a route puts on your computer can
hold more than one copy (one of the installer's per-project runs left two: see below).

| Route | Needs | What it carries | What that lets you do |
|-------|-------|-----------------|-----------------------|
| **Zip** | Nothing installed. Download, unzip | A folder per skill and `LICENSE.txt`. No `scripts/`, `docs/`, `datasets/` or `AGENTS.md` | Read and plan with the skills that need only their own files, which is most of them (`knowledge`); each skill's Needs line says |
| **`npx skills add`** | Node 22.20 or later, and Git | The same skill folders, installed per project or per user | The same as the zip |
| **Plugin** (Claude Code, Codex) | The client's plugin command | A copy of the whole repository in the plugin cache: the skills plus its scripts, docs and data (large; [size](#3-plugin)) | Also run the repository's read and verify scripts against an org, once you have the Salesforce CLI, Python and a signed-in org (`workstation`) |
| **Clone** | Git, symlink support | Everything, under git | All of the above; with the build toolchain installed, build orgs and load data (`build`); contribute changes |

A skills-only copy (zip or installer) still lets a skill name a script or a doc: see
[Files outside a skill](#files-outside-a-skill) for where to read it. Installing the build
toolchain is its own step: [local installation](local-installation.md).

### 1. Zip (no prerequisites)

The zip, `rlm-base-skills-<version>.zip`, is attached to releases tagged
`skills-v<version>` on the repository's
[Releases page](https://github.com/bgaldino/rlm-base-dev/releases). If no such
release is listed there yet, use another route. Unzip it so each skill folder sits
directly inside your client's skills folder (the folders below are the ones the
installer's and Copilot's documentation name, read 2026-12-18; which of them have been
tried with the zip is in [What was verified](#what-was-verified)):

| Client | Personal skills folder (all your projects) | Project skills folder (inside the repository) |
|--------|-----------------------------------------------|-------------------------------------------------|
| Claude Code | `~/.claude/skills` | `.claude/skills` |
| Codex, Cursor | `~/.agents/skills` | `.agents/skills` |
| GitHub Copilot | `~/.copilot/skills` or `~/.agents/skills` | `.agents/skills` (the installer's folder for Copilot) |

The personal and project folders are not interchangeable: do not derive one from the
other by adding or dropping `~/`. `~/.copilot/skills` is listed as a personal folder only;
`.copilot/skills` is not listed as a project folder because no source for it was found. The GitHub Copilot CLI's own
help (`1.0.129`) also names `.github/skills` and `.claude/skills` as project folders; only
`.agents/skills` was tried here, so only it is listed.

The zip holds one folder per skill and, at its root beside them, the repository's `LICENSE.txt`
(Apache-2.0, which requires passing a copy to recipients), and `NOTICE` if the repository has one.
Those are files, not skill folders: copy only the skill folders into the skills folder (keep
`LICENSE.txt` with your copy of the skills). The zip contains no symbolic links (the build refuses them). Unzipping it on
Windows has not been tried yet. It holds the skills only: files a skill points at elsewhere in the
repository are not in it (see [Files outside a skill](#files-outside-a-skill)).

### 2. `npx skills add` (Node 22.20 or later, and Git)

```sh
npx skills add bgaldino/rlm-base-dev
```

Per the installer's own documentation (read 2026-12-18), it puts
skills in `.claude/skills` for Claude Code and in `.agents/skills` for Codex,
Cursor and Copilot, per project or per user. Run per user and without prompts
(`--all -y -g`) in a clean container, it put the skill folders in `~/.agents/skills` and
links to them in `~/.claude/skills`. Run per project (`--all -y`), it put them in the
project's `.agents/skills`, with links in `.claude/skills` and a `skills-lock.json` file; on
2026-12-20 it also left a second copy in `agent/skills`, which installer `1.12.2` did not on
2026-12-23 ([What was verified](#what-was-verified)).

With `-y` it replaces a skill of the same name without asking, so look first at what the folder holds.
`npx skills remove bgaldino/rlm-base-dev -y`, run in the project, removes this library's skills and leaves
others [Measured: 2026-12-23, installer `1.12.2`, per project, clean container].

**Updating.** `npx skills update -p -y` in the project, or `npx skills update -g -y` for a
per-user install, refreshes the skills you already have. It does not add skills the library has
gained since; in a project, `npx skills update -p -y --discover` does (not tried per user).

[Measured: 2026-12-23, installer `1.12.2`, clean containers]; the runs are in
[Since the move](#since-the-move-to-skills).

### 3. Plugin

Claude Code:

```sh
claude plugin marketplace add bgaldino/rlm-base-dev
claude plugin install revenue-cloud-foundations@rlm-base
```

Codex:

```sh
codex plugin marketplace add bgaldino/rlm-base-dev
codex plugin add revenue-cloud-foundations@rlm-base
```

A plugin install copies the whole repository into the client's plugin cache, so skills can
run this repository's scripts and read its data. Measured from the GitHub source on
2026-12-20: about 155 MB in Claude Code, which also keeps a clone of the marketplace (about
235 MB), and about 425 MB in Codex, whose copy keeps the git history; Codex keeps a clone of the
marketplace too, about the same size again [Measured: 2026-12-23]. Both clients need Git. The
[`setup`](../../skills/setup/SKILL.md) skill can run these commands for you, asking first, and
says [how to remove the plugin](../../skills/setup/references/installs.md#this-librarys-plugin).

**Updating.** The plugin manifests set no `version`, so in Claude Code the commit is the
version and each new commit is an update. Per Claude Code documentation (read 2026-12-18), auto-update is off
by default for third-party marketplaces: run `claude plugin marketplace update rlm-base` and then
`claude plugin update revenue-cloud-foundations@rlm-base` to get the latest skills. Each version gets a new cache folder and old ones are removed after
14 days, so files a script wrote into the install folder are not carried over: see
[Running scripts from a plugin install](#running-scripts-from-a-plugin-install). Everything under **Updating** so far describes
Claude Code. In Codex, `codex plugin marketplace upgrade rlm-base` moved the installed copy to the
newest commit, in the same `local` folder. No GitHub Copilot plugin manifest ships: per GitHub's documentation (read
2026-12-18; not tried here), Copilot's plugin format fixes skills at `skills/`.
Ours are there now, but no manifest has been written or tried. Copilot users take the zip, the
installer or a clone.

### 4. Clone

Follow [Use a clone](#use-a-clone) below.

## Four doors: what each setup can do

Every skill states the setup it needs in a "Needs" line under its title, and the
[skill catalog](../../skills/README.md) repeats it in a Needs column. The library
calls each setup a door. The [`setup-tiers`](../../skills/setup-tiers/SKILL.md)
skill defines the four (the build toolchain setup includes the workstation one), checks
which you have, and names the next step for one you lack.
Ask your agent: "Use the setup-tiers skill. What can I do here?"

The install route is part of three of them (the table above). The fourth, a Salesforce
MCP Server connector on a prepared org (`mcp`), lets an agent read and act on that org
through the connector. It does not depend on the route, and no other setup implies it: see
[how](../../skills/mcp-integration/references/salesforce-mcp-server.md).

## What was verified

Only this has been run. Anything not listed is not yet verified, and the guide
makes no claim about it. Not tried: Cursor with the zip, installer or plugin, Windows, and a
published release of the zip (the zip tried in clients on 2026-12-20 was built
by the release workflow run by hand, which keeps it as a workflow artifact).

The first table was run on 2026-12-20, when the skills were still under `.cursor/skills/`. What
has been checked since they moved to `skills/` is in [Since the move](#since-the-move-to-skills);
the setup question, the script runs, and a zip or installer copy inside a client have not been rerun, except for the two "during a session" rows there. The library
held 53 skills both times, except where a row there says otherwise. The plugin and zip rows were run on macOS, except where a row says a container; the installer rows in a Linux container, with the per-project row's client sessions on macOS.
"All found" means the client listed every one of them by name, none missing. "Setup
question" means that, asked what a person with only the skills and a browser sign-in to an
org can do, the session used `setup-tiers` without being told to and gave its answer.

| Route and client | Status |
|------------------|--------|
| Plugin, Claude Code `2.1.353` (installed from the GitHub source for the user, in a fresh profile, run from an empty folder) | Both commands succeed and the installed version is the commit. All found under the plugin's name, none twice. A session picked `odt-authoring` for a data-mapper question. From your own folder, `scripts/ai/query_erd.py describe Quote` and the two documented `--help` commands run and write nothing into the install folder. Called from inside the install folder, the scripts' output rule stops. The setup question was not asked. After a later commit, `claude plugin marketplace update rlm-base` and then `claude plugin update revenue-cloud-foundations@rlm-base` moved the install to that commit, and a new session found all of them again |
| Plugin, Codex CLI `0.179.0` (installed from the GitHub source into a fresh Codex home, run from an empty folder) | Both commands succeed and `codex plugin list` shows it installed and enabled, with `local` as its version. All found under the plugin's name, none twice. Asked which setup tiers the computer supports, the session used `setup-tiers` without being told to. The two documented `--help` commands run from your own folder. Called from inside the install folder, the scripts' output rule stops. After a later commit, `codex plugin marketplace upgrade rlm-base` moved the installed copy to that commit; no session was run after it |
| Zip, Claude Code `2.1.353` (personal skills folder of a fresh profile, run from an empty folder) | All found, `odt-authoring` once. Setup question passed. Asked to run a script the zip does not carry, it named the missing files and pointed to a clone |
| Zip, Codex CLI `0.179.0` (a project's `.agents/skills`) | All found. Setup question passed. The personal folder was not tried |
| Zip, GitHub Copilot CLI `1.0.129` (a project's `.agents/skills`; and `~/.copilot/skills` in a clean container) | All found in both places by `copilot skill list`. Setup question passed at project scope |
| Zip, GitHub Copilot desktop app (a project's `.agents/skills`; version not recorded) | All found. Setup question passed |
| `npx skills add bgaldino/rlm-base-dev --all -y -g`, clean container with Node 22 and no clone | Ran without prompts. 53 skill folders in `~/.agents/skills` (5 MB), with links to them in `~/.claude/skills`. `copilot skill list` found all 53. `setup-tiers`' script is included and, with nothing else installed, reported `knowledge` yes, `workstation` partly, `build` no |
| `npx skills add bgaldino/rlm-base-dev --all -y` (per project), clean container with Node 22 and no clone; then Claude Code `2.1.353` and Codex CLI `0.179.0` opened in that project on macOS, with no plugin | Ran without prompts. 53 skill folders in the project's `.agents/skills` (5 MB), links to them in `.claude/skills`, a second copy in `agent/skills`, and a `skills-lock.json` file. Both clients found all of them, and both passed the setup question. In the container, `setup-tiers`' script gave the same three answers with nothing else installed and with only the Salesforce CLI added (no org signed in) |
| Microsoft Copilot app (chat) | Cannot open a folder on your computer, so it cannot load a skills folder. It is a different product from GitHub Copilot |
| Cursor, Windows | Not yet verified for the zip, installer and plugin routes |
| Clone | See the [verification coverage](#verification-coverage) table below |

### Since the move to `skills/`

Checked on 2026-12-22 and 2026-12-23, after the move. The library held 53 skills, and 54 (with
`setup`) for the two rows that say "during a session". Those two rows are also the only ones that loaded a
skill in a session, in Claude Code; the others cover installing, updating and listing. From a clone, the Cursor desktop app
selected `toolchain` on 2026-12-23, the Cursor Agent CLI chose `pricing-debug` on 2026-12-27, and the GitHub Copilot CLI
returned text from `decision-tables` on 2027-01-01 ([verification coverage](#verification-coverage)). For a short time after
the move the repository kept a link to `skills/` at the old path, `.cursor/skills`. The two
`npx skills update` results that compare all 53 skills come from the repository without that link; the plugin,
`npx skills add` and `--discover` results come from when it was there, except the two "during a session" rows.

| Route | Result |
|-------|--------|
| Plugin, Claude Code `2.1.353` | A fresh install succeeds and its copy holds the 53 skills under `skills/` [Measured: 2026-12-22]. An install of the last commit before the move, updated with `claude plugin marketplace update rlm-base` and then `claude plugin update revenue-cloud-foundations@rlm-base`, moves to the new commit; a new session lists the 53 skills once each, from the new copy [Measured: 2026-12-23, fresh profile, a local copy of the repository as the source] |
| Plugin, Codex CLI `0.179.0` | A fresh install held all 53 skills under `skills/` [Measured: 2026-12-22, fresh Codex home]. After `codex plugin marketplace upgrade rlm-base` updated an install from before the move, the CLI's app server listed all 53 once each from the new copy [Measured: 2026-12-23, fresh Codex home, a local copy of the repository as the source of the update]. No session was checked after the upgrade |
| `npx skills add bgaldino/rlm-base-dev --all -y` | 53 skill folders in the project's `.agents/skills`, and the same 53 in `.claude/skills` [Measured: 2026-12-22, clean container with Node 22]. No second copy in `agent/skills` with installer `1.12.2` [Measured: 2026-12-23] |
| `npx skills update`, installer `1.12.2`, per project, from an install of the last commit before the move | All 53 end up the same as the repository's; `npx skills list` shows each once, with nothing stale or extra. From an older commit that held 52 skills, the update left 52, and adding `--discover` brought in the missing one [Measured: 2026-12-23, clean containers with Node 22, a local copy of the repository as the source of the first result] |
| `npx skills update`, installer `1.12.2`, per user, from the same commit | All 53 end up the same as the repository's; `npx skills list -g` shows each once [Measured: 2026-12-23, clean container with Node 22, a local copy of the repository as the source] |
| Plugin, installed during a session (from an empty folder) | In both clients the `setup` skill can be read from the installed copy at once, but not started by name. `setup-tiers`' script, run from the empty folder, finds the repository files and writes nothing into the install folder; a script with helper modules leaves only Python's `__pycache__` folders there. In Claude Code `2.1.353`, `/reload-plugins` lists the skills in the same session and `setup` then loads. In Codex CLI `0.179.0`, the same session still does not list them and a new one does [Measured: 2026-12-23, containers, a local copy of the repository as the source, scripted replies in place of a model] |
| `npx skills add`, run during a session (Claude Code `2.1.353`, from an empty folder) | `setup` is unknown in the open session, and loads in a resumed or new one [Measured: 2026-12-23, the same way] |
| Zip | Built with `scripts/ai/build_skills_zip.py`: 53 skill folders, identical to `skills/`, and `LICENSE.txt`, with no symbolic links [Measured: 2026-12-23]. The release workflow has not been run since the move, and this zip was not loaded in a client |
| Clone | See the [verification coverage](#verification-coverage) table below |

## Files outside a skill

A skill runs its own scripts as `python3 "<skill_dir>/scripts/x.py"`. `<skill_dir>` is the absolute path
of the folder that holds its `SKILL.md`, wherever the skill is installed; the agent fills it in. A
path to a file outside the skill is relative to the repository root. Where those files are depends on the route:

- **Plugin:** the repository root is the plugin's install folder, in the client's plugin
  cache. Per Claude Code documentation (read 2026-12-18), `${CLAUDE_PLUGIN_ROOT}` is not in the
  environment of commands run through the Bash tool; it is substituted inline in skill
  bodies when they load, in Claude Code only. A shell command therefore needs the install
  folder's actual path, which the agent can find in the plugin cache.
- **Zip or `npx skills add`:** those files are not present. Read them at
  `https://github.com/bgaldino/rlm-base-dev/tree/main/`.
- **Clone:** the repository root is your clone.

## Running scripts from a plugin install

Scripts write their reports and receipts with one rule (`output_root` in
`scripts/_output_root.py`): under `RLM_OUTPUT_ROOT` if set; else your current folder if it is
outside the repository root; else the repository root. A clone run from its own root or a
folder inside it writes where it always did; run from any other folder, output goes to that
folder. A script that has to write while
you are inside a plugin cache copy, with `RLM_OUTPUT_ROOT` unset, stops with an error and
writes nothing. In Claude Code a plugin cache copy is replaced when the plugin updates. The script
recognises a plugin copy by the shape of its path (`plugins/cache`), which both Claude
Code's and Codex's install folders have: the rule was called from inside each (2026-12-20)
and stopped in both.

So run scripts from your own folder, not from the install folder (the **Needs** line of a skill calls it the
plugin's root):

```sh
# read-back of an org write: the script's full path
python <install folder>/scripts/verify_org_state.py --target-org <sf-alias> --expect <file>
# the transaction data harness: the script's full path too
python <install folder>/skills/txn-data-harness/scripts/txn_harness.py --help
```

Do not build from the plugin's copy or from the client's clone of the marketplace, though both can
look like a clone: Codex keeps a `.git` folder in the first, and both clients in the second
[Measured: 2026-12-24, Codex CLI `0.179.0`; the Claude Code marketplace folder looked at the same day].
To build, use [a clone](#use-a-clone) of your own. `setup-tiers`' script says so when it finds either. It
goes by the path, so do not keep your own clone under folders named `plugins/cache`, `plugins/marketplaces`
or `.tmp/marketplaces`: it would be taken for a copy.

The harness finds its run files only from the folder they were written under, so keep
working from one folder, or set `RLM_OUTPUT_ROOT` to one; a `step` or `unapply` saves back
to the manifest file it was given, wherever it is. Output files (run manifests,
read-back receipts) hold org record data and show up as untracked files if your folder is
a git repository.

## With Salesforce's own plugin installed

Salesforce's `salesforce-development` plugin can be installed beside this library. In Claude Code it then
refuses some raw `sf` commands, before `sf` starts, until one of its own skills for that command has been loaded.
Some skills here give such commands, so your agent can meet a refusal partway through one. These are the commands:

- `sf data create`, `update`, `delete`, `upsert` and `import`
- `sf apex run` (anonymous Apex) and `sf apex run test`
- `sf project retrieve`
- `sf project generate manifest`

What to expect:

- **What to do:** have the agent load the skill the refusal names, then run the same command again. If it stops at
  the refusal, tell it: "Load the skill the refusal named, then run the command again." The rule agents follow is in
  [`troubleshooting`](../../skills/troubleshooting/references/data-and-deploy-errors.md#claude-code-refuses-a-raw-sf-command).
- **Loading a skill of this library does not count**, and one of the plugin's skills covers only its own commands,
  so a second refusal can follow for another command.
- **Not refused:** `sf data query` (it runs, with a line of advice), and `sf` calls that this repository's scripts
  and CumulusCI tasks make themselves.
- **In Codex** these commands run. The plugin adds a line of advice, if you have trusted its hooks.
- **Deploys and deletes have separate checks.** In Claude Code, and in Codex once you have trusted its hooks, the
  plugin also looks at `sf project deploy` and `sf project delete`. It can stop them on a production org, and on any org it cannot reach or identify (an expired
  sign-in, or no target org). Loading a skill does not clear those checks, and the setting below does not change
  them. Your agent should tell you what the message says and wait for your answer.

The plugin's setting for this is **Skills-first enforcement**, or the `SF_PLUGIN_SKILLS_FIRST` environment
variable, which wins over it:

| Value | Effect in Claude Code on the commands listed above |
|---|---|
| `enforce` (the default) | Refused until one of the plugin's skills for that command is loaded |
| `advisory` | They run, with a line of advice |
| `off` | They run, with no advice from this check |

It is a guard of that plugin, so the value is your choice. This library recommends none, and its skills never change it.

What the [`setup`](../../skills/setup/SKILL.md) skill leaves to the plugin when both are installed is in
[its own page](../../skills/setup/references/salesforce-plugin.md).

[Measured: 2026-12-23, plugin 2.11.0, Claude Code `2.1.353` and Codex CLI `0.179.0`, Linux containers with no org signed
in and scripted replies in place of a model. Loading the named skill when asked, then running the same command again, was
also seen once with a live model, for `sf apex run` in Claude Code. From the plugin's own check run alone: that the
variable wins, and the Codex advice for all but one command. Read in its source: the deploy and delete checks.]

## Use a clone

A clone is the route for building orgs and for contributing. Clone the full
repository ([local installation, Step 5](local-installation.md#step-5--clone-the-repository)),
preserve symbolic links, and open the repository root in your agent. A clone carries
everything a skill can point at: the scripts, data, documentation and the
repository-wide rules in [`AGENTS.md`](../../AGENTS.md).

To build orgs from it, install the build toolchain:
[local installation](local-installation.md). Start the [build harness](build-harness.md)
from a clone or registered linked worktree (not yet verified live). Run direct CCI commands in a regular clone.

### A clone for the scripts only

For a client with no plugin, when you want the skills that run scripts and do not plan to build. A shallow
clone holds the latest commit of `main` only, about 220 MB [Measured: 2026-12-23]. Write the folder's full
path, because `~` is not expanded inside the quotes:

```sh
git clone --depth 1 https://github.com/bgaldino/rlm-base-dev "<folder>/rlm-base-dev"
```

`git -C "<folder>/rlm-base-dev" pull` updates it. To build orgs from it later, bring in the history of `main`
with `git -C "<folder>/rlm-base-dev" fetch --unshallow`; for another branch, make a full clone.

## Shared content and discovery paths

In a clone, each client finds the skills through its own project folder:

| Path | Role |
|------|------|
| `skills/<name>/` | Canonical skill content; edit here |
| `.agents/skills/<name>` | Relative directory link to the canonical skill for Codex and compatible clients |
| `.claude/skills/<name>` | Relative directory link to the same skill for Claude Code and compatible clients |

Cursor reads the per-skill links too; it has no folder of its own here. Each per-skill link targets `../../skills/<name>`, so the entry point and its
supporting files stay together. There is one content copy. Read
[`AGENTS.md`](../../AGENTS.md) for repository-wide rules before using a skill.
The cross-repository manifest in `.claude/skill-manifest.yml` is separate from
these native discovery paths.

## Try discovery

Start a new session after installing, cloning or updating. Use the client's
skill picker to find `odt-authoring`, then try this read-only prompt:

```text
Use the odt-authoring skill to explain whether ODT field paths use dots or
colons, and which skill handles .docx templates. Do not change files or an org.
```

In Codex CLI, select the skill with `/skills` or `$odt-authoring`. Codex CLI `0.179.0` lists a
clone's skills under the plugin's name, as `revenue-cloud-foundations:odt-authoring`
[Measured: 2026-12-23]; whether the short `$odt-authoring` still selects it there is unchecked. In Claude
Code, invoke `/odt-authoring`. A successful answer identifies colon-separated
ODT paths and routes template work to `document-generation`.

### Verification coverage

Checked on macOS after the skills moved to `skills/`, when the library held 53, except where a row says otherwise. "Listed once" means
every one of the 53 by name, none missing and none twice. All but the Copilot desktop app were
checked without the former `.cursor/skills` link:

| Client | Result |
|--------|--------|
| Claude Code `2.1.353` | Listed once in a new session's skill list, in a fresh clone and a fresh, signed-out profile [Measured: 2026-12-23]. No skill was loaded |
| Codex CLI `0.179.0` | Listed once by the CLI's app server, in a fresh clone and a fresh, signed-out Codex home [Measured: 2026-12-23]. No skill was loaded |
| Cursor desktop app `3.35.4` (installed under the name Grok Build) | Listed once under Settings > Customize > Skills, in a new window on a fresh clone. The `toolchain` entry opens `.claude/skills/toolchain/SKILL.md` with its content. In a new agent chat, `/toolchain verify` selected the skill, and the agent ran its read-only checks and returned its result table; which path it read the skill from was not observed [Measured: 2026-12-23]. That is one read-only invocation of one skill |
| Cursor Agent CLI `2026.05.01-eea359f` | Asked to list its skills without opening a file, a new signed-in session on a fresh clone named all 57 the library then held once each, from `.claude/skills`, with their descriptions, most cut short. In a second session, asked about a price that stayed stale after a reprice, it read the router and opened `pricing-debug` by itself. Both sessions were read-only [Measured: 2026-12-27] |
| GitHub Copilot CLI `1.0.129` | Listed once by `copilot skill list`, from `.agents/skills`, in a fresh clone [Measured: 2026-12-23]. On a later fresh clone the same command listed all 58 the library then held once each; in a new signed-in session there, asked to load `decision-tables`, it returned the skill's heading and its first Quick Rules item word for word. Whether it used its skill tool or read the file was not observed [Measured: 2027-01-01]. That is one read-only load of one skill |
| GitHub Copilot desktop app (version not recorded) | In a session set to run on the computer, listed once in the `/` command list, in a fresh clone [Measured: 2026-12-23]. In a session set to run in the cloud, that list shows only built-in skills; whether such a session finds the project's skills when it runs is unchecked, and so is loading a skill in either |

These earlier checks were run while the skills were under `.cursor/skills/`. The invocations have
not been rerun since:

| Client | Result |
|--------|--------|
| Codex CLI `0.154.0-alpha.6.2` | Native inventory found all 32 repository skills (the count when tested; the library has since grown) once each; explicit `$odt-authoring` invocation passed |
| Claude Code `2.1.69` | Native inventory found all 32 repository skills (the count when tested) once each; explicit `/odt-authoring` invocation passed |
| Cursor desktop app `3.35.4` (installed under the name Grok Build; the version its agent reported; checked 2026-12-20 with the 53 skills the library held) | Asked to list its skills, the agent named all 53 repository skills once each, beside its own. No invocation was tried |

Together these results cover discovery and, in Codex CLI, Claude Code, the Cursor desktop app and the Cursor Agent CLI, one read-only invocation each, not every workflow
or client version. Keep the catalog fallback below available.

Official references describe the respective discovery locations:
[Codex](https://learn.chatgpt.com/docs/build-skills),
[Claude Code](https://code.claude.com/docs/en/skills),
[Cursor](https://cursor.com/docs/skills), and
[Copilot](https://docs.github.com/en/copilot/concepts/agents/about-agent-skills).
Some clients scan several compatible roots. If a client shows duplicate names,
they may point to the same canonical content; use the catalog path to select
the intended skill. A personal copy (zip, installer or plugin) is how you use the
skills outside a clone. If you also work in a clone, the client may then list each
skill twice, once from each copy, and the two can differ: inside the clone, use the
clone's copy, which matches the checkout.

## Windows, downloads, and missing skills

Git must check out the adapters (`.agents/skills/` and `.claude/skills/`) as symbolic links. Some Windows environments
and archive extraction tools instead produce small text files containing the
link target. Those files do not provide native discovery. Windows symlink
checkout requires OS support/permission as well as Git's `core.symlinks`
setting; changing the setting alone does not repair an existing checkout.
Use a fresh clone in a symlink-capable environment (such as WSL), take the
[zip route](#1-zip-no-prerequisites) once a release carries the zip (it contains no
symbolic links; unzipping it on Windows has not been tried), or use the fallback below. Windows has not been client-tested.

From the repository root, verify the shape of one link:

```sh
ls -ld .agents/skills/odt-authoring .claude/skills/odt-authoring
```

Both should be directory links to `../../skills/odt-authoring`, and
`SKILL.md` should be readable through either path. If the client still omits
the skill, restart its session and check its project-skill settings. In
Claude Code, excluding `project` from `--setting-sources` also excludes these
project skills in the tested version.

### Catalog fallback — works without native discovery

Give any agent with repository-file access this prompt:

```text
Read AGENTS.md and skills/README.md. Select and read the relevant
skills/<name>/SKILL.md and its linked references before answering
my task. Follow the repository's validation and approval requirements.
```

The [skill catalog](../../skills/README.md) and canonical files remain
usable when links are unavailable. Private maintainer artifacts are not
required to browse the public skills; workflows such as the private todo
tracker have their own access requirements.
