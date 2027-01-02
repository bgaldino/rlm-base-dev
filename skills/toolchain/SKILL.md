---
name: toolchain
description: >-
  Set up, audit, update and verify a local rlm-base-dev developer toolchain (Homebrew,
  pyenv Python 3.13, nvm Node on the .nvmrc line, pipx CumulusCI, sf CLI and SFDMU,
  direnv, the gate interpreter .venv, Chrome for Testing) without breaking the
  workstation. Use when setting up or replicating a workstation, running or
  debugging update-toolchain.sh, checking shell config or PATH order, handling a
  managed workstation's corporate CA or tool-managed shell blocks, or verifying a
  setup on several workstations. For a failing build step rather than the
  toolchain itself, use troubleshooting.
metadata:
  area: builds
  title: "Toolchain"
  router: "Set up, audit, update or verify the local dev toolchain (incl. managed workstations)"
  index_note: "containerized: `docker/README.md`"
  min_door: "knowledge"
  full_doors: "build"
---

# Toolchain — Set Up, Audit, Update and Verify a Workstation

<!-- BEGIN GENERATED: needs -->
**Needs:** To read and plan: these skill files. To run every step: a full clone; this skill sets up the build toolchain. Other paths: from the plugin's or clone's root, else <https://github.com/bgaldino/rlm-base-dev/tree/main/>.
<!-- END GENERATED: needs -->

This skill is for someone who builds orgs or contributes. Someone who only wants to use the
skills on an org they were given does not start here: the [`setup`](../setup/SKILL.md) skill
connects the org and installs only what is missing, and
[`setup-tiers`](../setup-tiers/SKILL.md) says what their setup can already run and what the
rest would take.

The setup guides describe the toolchain:
[local-installation.md](../../docs/guides/local-installation.md) installs it step
by step, and [dev-environment-setup.md](../../docs/guides/dev-environment-setup.md)
is the canonical layout, update routine and troubleshooting. This skill is how an
agent works on a real workstation: audit it read-only, change only what was asked,
and prove the result with checks that can't pass by accident. It is plain markdown
for any agent.

## Quick Rules

1. **Audit before you change anything.** Run the read-only audit with
   `python3 scripts/ai/toolchain_audit.py --section N` (or `--all`), read each
   result against its row in [`workstation-audit.md`](references/workstation-audit.md), and
   report what it found. The user decides what gets fixed.
2. **The guides are the source of truth.** Point to the guide section that covers a
   fix instead of improvising one; if the guide is wrong, fix the guide in the same
   change.
3. **Shell files are merged, never replaced or hand-edited by you.** Running the
   installation guide's documented steps at the user's request is fine. Anything
   else in an rc file is a proposal for the user to apply. Leave tool-managed blocks
   alone ([`managed-workstations.md`](references/managed-workstations.md)).
4. **Check what a fresh shell gets, not what you inherited.** Use
   `env -i HOME="$HOME" zsh -c …` (non-interactive) and `… zsh -lic …` (a Terminal
   window). A plain `zsh -c` inherits your current exports and can pass falsely.
5. **Open terminals outside the repo, then `cd` in.** A login shell that starts in
   the repo has the system PATH order.
6. **Machine-specific values go in `.env.local`**, which is gitignored and loaded by
   `.envrc` and `./tui-cci`. Never in the tracked `.envrc`.
7. **Audit runs of `validate_setup` turn off its auto-fixes:**
   `cci task run validate_setup -o auto_fix false -o auto_fix_robot false`. By
   default it can install or update the SFDMU plugin and the Robot packages.

## DO NOT

- **DO NOT** run anything copied out of `references/workstation-audit.md`'s tables. Their
  columns are the check's id, what to expect and where the fix is documented; every
  audit command is in `scripts/ai/toolchain_audit.py`
  (`--show <id>` prints one without running it).
- **DO NOT** print, `cat` or paste rc files (`~/.zshrc`, `~/.zshenv`, `~/.zprofile`),
  `.env.local`, or `env` output. They often hold tokens, and proxy or registry URLs
  can hold a username and password. Search for the specific
  names you need (`grep -n 'NODE_EXTRA_CA_CERTS' ~/.zshrc`) and redact values. If a
  secret is exposed anyway, say so and recommend rotating it.
- **DO NOT** run `scripts/bash/update-toolchain.sh`, `brew upgrade`, `pyenv install`,
  or `validate_setup` with its auto-fixes on, unless the user asked. They change the
  machine.
- **DO NOT** replace the user's rc files with the guide's templates
  ([dev-environment-setup.md §5](../../docs/guides/dev-environment-setup.md#5-replicating-on-a-new-workstation)
  merges them).
- **DO NOT** suggest `direnv reload`, or `cd` out and back in, for a login shell that
  started in the repo. Both drop system and managed PATH entries
  ([why](../../docs/guides/dev-environment-setup.md#zprofile--runs-in-login-shells-only)).
- **DO NOT** set `NODE_EXTRA_CA_CERTS` to a colon-separated list, or blame it for an
  `nvm install` TLS failure (nvm downloads with curl/wget). See
  [the CA entry](../../docs/guides/dev-environment-setup.md#node-tls-errors-behind-a-corporate-ca-node_extra_ca_certs).
- **DO NOT** let `openssl@3` go: the pyenv 3.13 builds link it
  ([OpenSSL 4 migration](../../docs/guides/dev-environment-setup.md#cci-breaks-after-brew-upgrade-homebrew-openssl-4-migration)).
- **DO NOT** read `cci version` succeeding as "on the current Python patch". The
  installed patch must equal `pyenv latest -k 3.13`, and CCI's and `.venv`'s Python
  must equal the installed patch.
- **DO NOT** add machine paths (Chrome for Testing, certificates) to `.envrc`.

## Entry Conditions

| Task | Read |
|------|------|
| Set up a new workstation, or replicate one | This skill, then [local-installation.md Steps 1–11](../../docs/guides/local-installation.md#macos-environment-setup-homebrew--pyenv--nvm) and [dev-environment-setup.md §5](../../docs/guides/dev-environment-setup.md#5-replicating-on-a-new-workstation) |
| "Is my setup OK?", or before changing anything | [`workstation-audit.md`](references/workstation-audit.md) |
| Update the toolchain, or something broke after an update | [dev-environment-setup.md §4](../../docs/guides/dev-environment-setup.md#4-maintaining-the-toolchain) and [§6](../../docs/guides/dev-environment-setup.md#6-troubleshooting); the audit to confirm |
| Corporate CA, proxy, IT-managed shell blocks, `/etc/paths.d` | [`managed-workstations.md`](references/managed-workstations.md) |
| Verify the setup on several workstations, or hand the check to someone | [`verification-handoff.md`](references/verification-handoff.md) |
| A CCI flow, deploy or data load fails | `troubleshooting` skill instead (it covers toolchain causes such as the CCI token issue) |
| An agent in the Claude Code sandbox must run `sf`, deploy metadata or drive a browser on a scratch org | [`sandboxed-agents.md`](references/sandboxed-agents.md) |
| Containerized toolchain instead of a local one | `docker/README.md` |
| Build harness or `./tui-cci` | `build-harness` skill |

## Sub-files

- [`workstation-audit.md`](references/workstation-audit.md) — read this before changing or
  vouching for a workstation: every check, the expected result and where the fix
  is documented. The commands run from `scripts/ai/toolchain_audit.py`, one section
  or check at a time.
- [`managed-workstations.md`](references/managed-workstations.md) — read this on a machine with
  IT-managed configuration: what to look for, what not to touch, and which guide
  section covers each case.
- [`sandboxed-agents.md`](references/sandboxed-agents.md) — read this when Bash runs in the Claude Code
  sandbox: the `sf` environment and domains, the deploy EPERM and its `DeployRequest`
  readback, and why a browser needs an unsandboxed call.
- [`verification-handoff.md`](references/verification-handoff.md) — read this to verify the
  setup across workstations: the procedure, rolling out a Node major-line change,
  the report format, and how to brief another person or agent.

## How the pieces fit

| Layer | Where | Notes |
|-------|-------|-------|
| Shell init | `~/.zshenv` (every shell), `~/.zprofile` (login), `~/.zshrc` (interactive) | Layout in [dev-environment-setup.md §2](../../docs/guides/dev-environment-setup.md#2-system-layout) |
| Per-project activation | `.envrc` (tracked) + `.env.local` (gitignored, dotenv) | direnv; `./tui-cci` also loads `.env.local` |
| Python | pyenv, latest 3.13 patch; `openssl@3` kept | pipx CumulusCI venv, `.venv`, `.venv-ui` and each `.harness/tui-venv` pin one patch; `pyenv global` follows the line only from an old patch with no packages of its own |
| Audit | `scripts/ai/toolchain_audit.py` | Read-only; runs each check of `references/workstation-audit.md` and prints the evidence, judging nothing |
| Gate interpreter | `<main checkout>/.venv` | Found by `scripts/ai/gate_python.py`; `pr_gate.py` re-runs under it when its own interpreter lacks a selected check's dependency |
| Node / sf / SFDMU | nvm, the major line pinned in `.nvmrc` (26); `sf` under it; `sfdmu` plugin ≥ 5.6.4 | Moving to a new major is a deliberate PR: `.nvmrc`, the Dockerfile's `NODE_MAJOR`, CI and `engines` together. nvm's `default` alias names one exact version, and only the update script moves it, once the npm globals are verified under the new one (it pins `default` to the old exact version before installing; a `default` resolving to `system` is the owner's choice and is never written) ([update routine](../../docs/guides/dev-environment-setup.md#update-routine), step 3); a `node` ahead of nvm's on PATH doesn't change which Node the script uses |
| Browser setup scripts (Playwright) | The first of: the interpreter `RLM_SETUP_UI_PYTHON` names; this checkout's `.venv-ui`; in a linked worktree, the main checkout's `.venv-ui` | Required: `validate_setup` fails without it; a build only warns. The update script creates the main checkout's. A separate clone needs `cci task run validate_setup -o auto_fix_ui true`, or the variable set to `<main checkout>/.venv-ui/bin/python`. The browser is inside `.venv-ui` (about 390 MB in all), not in Playwright's per-user cache. In a sandbox: [`sandboxed-agents.md`](references/sandboxed-agents.md) |
| Robot browser | stock Chrome, or Chrome for Testing via `.env.local` | Where stock Chrome fails on Setup pages |
| Updates | `scripts/bash/update-toolchain.sh` | Changes the whole machine; ask first |

**Optional extra check for `sf`.** If Salesforce's `salesforce-development` plugin is installed, its scan
(`salesforce-development:platform-environment-validate`) also warns when the CLI has noticed a newer release; no
warning is not proof that `sf` is the latest.
`validate_setup` stays the authority for builds: the scan does not check SFDMU, CumulusCI, Python or the gate
interpreter. Two cautions: it contacts the default org if one is set, and it writes files into `.sf/` in the current
folder. Ask before running it, and check for a default org first
([how](../setup/references/salesforce-plugin.md)). Use it here to look only, and decline its offers to install or update: on a
build workstation `scripts/bash/update-toolchain.sh` updates `sf` and Node, when the user asks.
[Measured: 2026-12-23, plugin 2.11.0, no org signed in; the newer-release warning, its
offers, and what it does with a default org were read in its source.]

## Examples

**"Check my setup."** Run `python3 scripts/ai/toolchain_audit.py --section 1`, then
sections 2–6, and read the output against [`workstation-audit.md`](references/workstation-audit.md).
Report a table of check, result and evidence, and list fixes as proposals with the
guide section for each. Change nothing.

**"`cci` dies with `Library not loaded: …openssl@3…` after brew upgrade."** That is
[*OpenSSL 4 migration*](../../docs/guides/dev-environment-setup.md#cci-breaks-after-brew-upgrade-homebrew-openssl-4-migration). Propose
`brew install openssl@3 && brew tab --installed-on-request openssl@3`, then confirm
with `cci version`.

**"npm fails with `SELF_SIGNED_CERT_IN_CHAIN` on my work laptop."** Run
`python3 scripts/ai/toolchain_audit.py --section 6` and read it against
[audit §6](references/workstation-audit.md#6-corporate-ca-managed-workstations).
Look for a colon-joined value, an export only in `~/.zshrc`, or a later block
overriding it, and propose the fix from the guide's CA entry. Re-run audit §6 to
confirm.

**"Verify this on the other machines."** Use
[`verification-handoff.md`](references/verification-handoff.md): brief each workstation with
the procedure and collect one report per machine.

## Validation Checks

- `cci task run validate_setup -o auto_fix false -o auto_fix_robot false` reports no
  `Failed` line, and any `Warnings` are reported as findings (no org needed).
- `python3 scripts/ai/gate_python.py` prints the gate interpreter and exits 0.
- `python tests/toolchain/test_toolchain_audit.py` passes after any change to the audit doc or
  `scripts/ai/toolchain_audit.py`: every row names a check the script has, no table
  cell holds a command, and the script runs nothing that changes the machine. It also
  runs the §3 Node checks against a scratch HOME, with the guide's `~/.zshenv` NVM
  block, so a template edit that lets a nested shell change Node fails it (skipped
  without zsh and direnv).
- `python tests/toolchain/test_update_toolchain_node.py` passes after any change to the update
  script's Node or sf step (steps 3-4). It runs both against a fake nvm and stub
  `node`, `npm` and `sf`, offline: a `node` shim ahead of nvm's on PATH, only Node
  installed and no global moved, a failed pin, a failed `nvm install` and a Node
  failing its check each ending the run before step 4 (repeating earlier steps'
  failures), `default` pinned to the old Node before `nvm install` (an interrupted
  run leaves it there), `default` moved only once `sf` runs under the new Node
  (the old Node's npm `sf` reinstalled there even with another `sf` on PATH),
  the listing of other globals (registry, linked and dangling apart, each printed
  command run as printed; only the old default's version; never a failure), and
  every `default` alias case (exact, floating, none, `system` directly or through
  an alias, with or without a system Node on PATH, already current).
- `python tests/toolchain/test_update_toolchain_setup_ui.py` passes after any change to the update script's
  step 8 or to `tasks/setup_ui_utils.py`: `.venv-ui` is created in the main checkout only, not when
  `RLM_SETUP_UI_PYTHON` is set or Git names no main checkout. When that install or its final
  check fails, the script names the command to run, goes on, and fails after step 9. An environment
  that fails the final check stays there. Each one that the script rebuilds gets its browser again;
  when that fails, the script only warns, and step 9 (`validate_setup`) decides, by the environment
  that the checkout the script is in uses. CumulusCI does not run from a linked worktree, so run
  the script from a clone.
  `python tests/setup_ui/test_setup_ui.py` covers which environment a checkout uses.
- For any change to this skill or the guides, all of these pass:
  - `python scripts/ai/analyze_agent_tooling.py check`;
  - `python scripts/ai/skill_manifest.py --check` (when the manifest changed);
  - `python scripts/ai/pr_gate.py --base origin/main`.

  The guide sections the skill links must still exist.
