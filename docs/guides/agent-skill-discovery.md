# Use the skills in your coding agent

You can use the skills without cloning the repository. Pick an install route, then
check what your setup can do with the four doors below. A clone stays the route
for anyone who builds orgs or edits this repository.

## Which route

There are four ways to get the skills: the zip, the installer, the plugin and a clone.
Three avoid a clone.

- **Claude Code:** the plugin. It is the only route tried so far, and the one that brings
  the scripts.
- **You need the scripts on another client:** clone.
- **Skills only, any client:** the zip (about 1.6 MB) or the installer.

## Install routes

Each of the four reads the one copy of the skills in `.cursor/skills/`. Nothing is
duplicated.

| Route | Needs | What you get |
|-------|-------|--------------|
| **Zip** | Nothing installed. Download, unzip | A folder per skill |
| **`npx skills add`** | Node 22.20 or later | The same skills, installed per project or per user |
| **Plugin** (Claude Code; Codex manifest ships) | The client's plugin command | The skills, plus this repository's scripts and data in the plugin cache (large; [size](#3-plugin)) |
| **Clone** | Git, symlink support | Everything, including the build toolchain |

### 1. Zip (no prerequisites)

The zip, `rlm-base-skills-<version>.zip`, is attached to releases tagged
`skills-v<version>` on the repository's
[Releases page](https://github.com/bgaldino/rlm-base-dev/releases). If no such
release is listed there yet, use another route. Unzip it so each skill folder sits
directly inside your client's skills folder (the folders below are the ones the
installer's and Copilot's documentation name, read 2026-12-18; placing the zip there
has not been tried in any client):

| Client | Personal skills folder (all your projects) | Project skills folder (inside the repository) |
|--------|-----------------------------------------------|-------------------------------------------------|
| Claude Code | `~/.claude/skills` | `.claude/skills` |
| Codex, Cursor | `~/.agents/skills` | `.agents/skills` |
| GitHub Copilot | `~/.copilot/skills` or `~/.agents/skills` | `.agents/skills` (the installer's folder for Copilot) |

The personal and project folders are not interchangeable: do not derive one from the
other by adding or dropping `~/`. `~/.copilot/skills` is listed as a personal folder only;
`.copilot/skills` is not listed as a project folder because no source for it was found. Other project folders a client may
read (a reviewer reports `.github/skills` for Copilot) have not been checked here, so
none is listed.

The zip holds one folder per skill and, at its root beside them, the repository's `LICENSE.txt`
(Apache-2.0, which requires passing a copy to recipients), and `NOTICE` if the repository has one.
Those are files, not skill folders: copy only the skill folders into the skills folder (keep
`LICENSE.txt` with your copy of the skills). The zip contains no symbolic links (the build refuses them). Unzipping it on
Windows has not been tried yet. It holds the skills only: files a skill points at elsewhere in the
repository are not in it (see [Files outside a skill](#files-outside-a-skill)).

### 2. `npx skills add` (Node 22.20 or later)

```sh
npx skills add bgaldino/rlm-base-dev
```

Per the installer's own documentation (read 2026-12-18; not tried here), it puts
skills in `.claude/skills` for Claude Code and in `.agents/skills` for Codex,
Cursor and Copilot, per project or per user.

### 3. Plugin

Claude Code:

```sh
claude plugin marketplace add bgaldino/rlm-base-dev
claude plugin install revenue-cloud-foundations@rlm-base
```

Both commands were tried with a local folder as the marketplace source; installing
from the GitHub source has not been tried yet. A plugin install copies the whole repository into the client's plugin cache
(about 155 MB when installed from a local folder; from GitHub it has not been measured), so skills can run this repository's scripts and read
its data.

**Updating.** The plugin manifests set no `version`, so the commit is the version and each
new commit is an update. Per Claude Code documentation (read 2026-12-18), auto-update is off
by default for third-party marketplaces: run `claude plugin update revenue-cloud-foundations@rlm-base`
to get the latest skills. Each version gets a new cache folder and old ones are removed after
14 days, so files a script wrote into the install folder are not carried over: see
[Running scripts from a plugin install](#running-scripts-from-a-plugin-install). The Codex manifest (`.codex-plugin/plugin.json`) ships in the
repository; Codex installation has not been verified and no command is given
here. No GitHub Copilot plugin manifest ships: per GitHub's documentation (read
2026-12-18; not tried here), Copilot's plugin format fixes skills at `skills/`,
and ours are in `.cursor/skills/`. Copilot users take the zip, the installer or a
clone.

### 4. Clone

Follow [Use a clone](#use-a-clone) below.

## Four doors: what each setup can do

Every skill states what it needs in a "Needs" line under its title, and the
[skill catalog](../../.cursor/skills/README.md) repeats it in a Needs column.

| Door | You have | You can |
|------|----------|---------|
| `knowledge` | The skill files only | Read and plan. No org access |
| `mcp` | A Salesforce MCP Server connector on a prepared org ([how](../../.cursor/skills/mcp-integration/salesforce-mcp-server.md)) | Read and act on that org through the connector |
| `workstation` | The `sf` CLI, Python and this repository's files (plugin or clone) | Run the repository's read and verify scripts against an org |
| `build` | A full clone with the build toolchain (the [`toolchain`](../../.cursor/skills/toolchain/SKILL.md) skill) | Build orgs and load data |

`build` includes `workstation`. Neither implies `mcp`.

## What was verified

Only this has been run. Anything not listed is not yet verified, and the guide
makes no claim about it. Not tried: installing from the GitHub source, the zip, the
installer, Codex, Copilot, Cursor, Windows, and the release workflow on GitHub.

| Route and client | Status |
|------------------|--------|
| Plugin, Claude Code `2.1.353`, 2026-12-18 (installed at project scope, with a local folder as the marketplace source) | `claude plugin validate .` passes with warnings. The install succeeds and its version is the commit. A new session lists 52 skills under the plugin's name, none twice, and picks `odt-authoring` for a data-mapper question. The installed copy is about 155 MB. From your own folder the documented commands (`python <install folder>/scripts/verify_org_state.py --help` and `PYTHONPATH=<install folder> python -m scripts.txn_data_harness.cli --help`) run; run from inside the install folder, a script stops with one line telling you to run it from your own folder |
| Plugin, Codex | Manifest ships; whether Codex honours a hidden-folder skills path is not yet verified |
| Zip, any client | Not yet verified in any client |
| `npx skills add`, any client | Not yet verified in any client |
| GitHub Copilot, Cursor, Windows | Not yet verified for the zip, installer and plugin routes |
| Clone | See the [verification coverage](#verification-coverage) table below |

## Files outside a skill

Skills cite paths relative to the repository root. Where those files are
depends on the route:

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
writes nothing. A plugin cache copy is replaced when the plugin updates. The script
recognises a plugin copy by the shape of its path (`plugins/cache`), which was checked for
Claude Code only. Codex's install layout has not been checked, so from a Codex plugin install
run scripts from your own folder or set `RLM_OUTPUT_ROOT`.

So run scripts from your own folder, not from the install folder:

```sh
# read-back of an org write: the script's full path
python <install folder>/scripts/verify_org_state.py --target-org <sf-alias> --expect <file>
# the transaction data harness: the install folder on PYTHONPATH
PYTHONPATH=<install folder> python -m scripts.txn_data_harness.cli --help
```

The harness finds its run files only from the folder they were written under, so keep
working from one folder, or set `RLM_OUTPUT_ROOT` to one; a `step` or `unapply` saves back
to the manifest file it was given, wherever it is. Output files (run manifests,
read-back receipts) hold org record data and show up as untracked files if your folder is
a git repository.

## Use a clone

Clone the **full repository**, preserve symbolic links, and open the repository
root in your agent. Skills use the scripts, data, documentation, and safety
rules shipped alongside them; copying an individual skill folder is not a
standalone installation.

## Shared content and discovery paths

| Path | Role |
|------|------|
| `.cursor/skills/<name>/` | Canonical skill content; edit here |
| `.agents/skills/<name>` | Relative directory link to the canonical skill for Codex and compatible clients |
| `.claude/skills/<name>` | Relative directory link to the same skill for Claude Code and compatible clients |

Each link targets `../../.cursor/skills/<name>`, so the entry point and its
supporting files stay together. There is one content copy. Read
[`AGENTS.md`](../../AGENTS.md) for repository-wide rules before using a skill.
The cross-repository manifest in `.claude/skill-manifest.yml` is separate from
these native discovery paths.

## Try discovery

Start a new session after cloning or updating the repository. Use the client's
skill picker to find `odt-authoring`, then try this read-only prompt:

```text
Use the odt-authoring skill to explain whether ODT field paths use dots or
colons, and which skill handles .docx templates. Do not change files or an org.
```

In Codex CLI, select the skill with `$odt-authoring` or `/skills`. In Claude
Code, invoke `/odt-authoring`. A successful answer identifies colon-separated
ODT paths and routes template work to `document-generation`.

### Verification coverage

The following checks were run on macOS for this adapter change:

| Client | Result |
|--------|--------|
| Codex CLI `0.154.0-alpha.6.2` | Native inventory found all 32 repository skills (the count when tested; the library has since grown) once each; explicit `$odt-authoring` invocation passed |
| Claude Code `2.1.69` | Native inventory found all 32 repository skills (the count when tested) once each; explicit `/odt-authoring` invocation passed |
| Cursor Agent CLI `2026.05.01-eea359f` | Invocation could not run without authentication; discovery and duplicate handling remain unverified |
| GitHub Copilot | No local client test; native discovery and duplicate handling remain unverified |

These results cover discovery and one read-only invocation, not every workflow
or client version. Keep the catalog fallback below available.

Official references describe the respective discovery locations:
[Codex](https://learn.chatgpt.com/docs/build-skills),
[Claude Code](https://code.claude.com/docs/en/skills),
[Cursor](https://cursor.com/docs/skills), and
[Copilot](https://docs.github.com/en/copilot/concepts/agents/about-agent-skills).
Some clients scan several compatible roots. If a client shows duplicate names,
they may point to the same canonical content; use the catalog path to select
the intended skill. Avoid installing another personal copy of this library
unless you deliberately want it available across repositories.

## Windows, downloads, and missing skills

Git must check out the adapters as symbolic links. Some Windows environments
and archive extraction tools instead produce small text files containing the
link target. Those files do not provide native discovery. Windows symlink
checkout requires OS support/permission as well as Git's `core.symlinks`
setting; changing the setting alone does not repair an existing checkout.
Use a fresh clone in a symlink-capable environment (such as WSL), or use the
fallback below. Windows and archive extraction have not been client-tested.

From the repository root, verify the shape of one link:

```sh
ls -ld .agents/skills/odt-authoring .claude/skills/odt-authoring
```

Both should be directory links to `../../.cursor/skills/odt-authoring`, and
`SKILL.md` should be readable through either path. If the client still omits
the skill, restart its session and check its project-skill settings. In
Claude Code, excluding `project` from `--setting-sources` also excludes these
project skills in the tested version.

### Catalog fallback — works without native discovery

Give any agent with repository-file access this prompt:

```text
Read AGENTS.md and .cursor/skills/README.md. Select and read the relevant
.cursor/skills/<name>/SKILL.md and its linked references before answering
my task. Follow the repository's validation and approval requirements.
```

The [skill catalog](../../.cursor/skills/README.md) and canonical files remain
usable when links are unavailable. Private maintainer artifacts are not
required to browse the public skills; workflows such as the private todo
tracker have their own access requirements.
