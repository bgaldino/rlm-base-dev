# Local Installation

[Home](../../README.md) · [Documentation](../index.md) · [Org operations](org-operations.md)

This is the advanced path: installing the build toolchain (`build`) on your own machine.
You need it if you build orgs with this repository (CumulusCI, SFDMU, the build harness)
or contribute changes to it.

> **Only using the skills, or working in an org somebody else built?** You can start
> without any of this. Install the skills with the [install guide](agent-skill-discovery.md), sign
> in with [Connect an org you were given](org-operations.md#connect-an-org-you-were-given),
> and ask your agent to use the [`setup-tiers`](../../skills/setup-tiers/SKILL.md)
> skill; each skill's Needs line says what its steps ask for.

Before cloning, run the bootstrap commands from your chosen workspace directory.
After cloning, run commands from the repository root unless a step says otherwise.
For a containerized toolchain, use the [Docker guide](../../docker/README.md). An agent can
walk you through the install and audit the result: point it at the
[`toolchain`](../../skills/toolchain/SKILL.md) skill.

> **Pasting commands into an interactive zsh?** Run `setopt interactivecomments`
> first. Without it zsh treats `#` as a command, so a comment line can run or
> swallow the commands after it.

- [macOS bootstrap](#macos-environment-setup-homebrew--pyenv--nvm)
- [Required software and Salesforce access](#prerequisites)
- [Installation and headless browser setup](#installation)

## macOS Environment Setup (Homebrew + pyenv + nvm)

> **Cursor users:** Open this guide in [Cursor](https://www.cursor.com/), press `Cmd+L` to open the AI chat, and paste: *"Walk me through the macOS Environment Setup section of this guide, running each command in the terminal."* The agent can execute each step interactively. Run the steps in order — each one builds on the previous.

> **For the layered/canonical view** (shell config architecture, per-project
> `.envrc` activation via direnv, major-line pin strategy, and the
> `scripts/bash/update-toolchain.sh` maintenance routine), see
> [`docs/guides/dev-environment-setup.md`](dev-environment-setup.md).
> Steps 1–11 below are the first-time bootstrap; the guide describes the
> target architecture and ongoing maintenance you'll move to after that.

This section walks through a full, clean environment setup on macOS using [Homebrew](https://brew.sh/) for package management, [pyenv](https://github.com/pyenv/pyenv) for Python version management, and [nvm](https://github.com/nvm-sh/nvm) for Node.js version management. Using version managers (pyenv + nvm) keeps your tool installations isolated from the macOS system Python and Node, avoiding conflicts when multiple projects need different versions. Skip any step for tools you already have installed.

### Step 1 — Install Homebrew

If you don't have Homebrew installed, run:

```bash
/bin/bash -c "$(curl -fsSL https://raw.githubusercontent.com/Homebrew/install/HEAD/install.sh)"
```

Follow the post-install instructions to add Homebrew to your `PATH` (shown at the end of the installer output). Then verify:

```bash
brew --version
```

### Step 2 — Install core tools (git, gh, GCM)

```bash
# Install git (version control)
brew install git

# Install GitHub CLI (gh) — used for PR workflows, cloning private repos, etc.
brew install gh

# Install Git Credential Manager (recommended) — secure credential storage for HTTPS git operations
brew install --cask git-credential-manager
```

Verify and authenticate:

```bash
git --version
gh --version

# Authenticate with GitHub (if you haven't already)
gh auth login
```

### Step 3 — Install Node.js via nvm

[nvm](https://github.com/nvm-sh/nvm) (Node Version Manager) lets you install and switch between Node.js versions without touching the system Node. This is the recommended approach if you manage multiple projects — it prevents conflicts between the sf CLI's Node dependency and any other Node-based tools on your system.

> **Why nvm over `brew install node`?** Homebrew installs a single Node version system-wide. nvm lets you pin projects to specific Node versions and keeps global npm packages (like `@salesforce/cli`) tied to the version they were installed with.
>
> **Node.js 26, the line pinned in `.nvmrc`:** the repo's `.envrc` puts its newest installed patch, the one a bare `nvm use` would pick, first on PATH (with Homebrew's nvm, or one from nvm's own installer in `$NVM_DIR` or `$XDG_CONFIG_HOME/nvm`), `package.json` declares `engines.node: >=26`, and the Docker image and the build workflow use Node 26 too. The line moves only by a deliberate change to `.nvmrc` (see [Bumping a major line](dev-environment-setup.md#bumping-a-major-line)).

```bash
# Install nvm via Homebrew, and create the directory nvm keeps Node versions in
brew install nvm
mkdir -p ~/.nvm
```

nvm is a shell function, so a startup file has to load it in every shell, including the
non-interactive ones that IDE tasks, scripts and Claude Code's Bash tool start. Don't
`echo` lines of your own into `~/.zshenv` or `~/.zshrc`: copy them from the templates in
[dev-environment-setup.md §2](dev-environment-setup.md#shell-config-responsibilities).
Their `~/.zshenv` NVM block loads nvm without switching Node (`--no-use`), puts nvm's
`default` Node first, and in a shell started from the repo keeps the repo's Node instead.

1. Back up the two files (one that doesn't exist yet is skipped):

   ```bash
   for f in ~/.zshenv ~/.zshrc; do [ -f "$f" ] && cp "$f" "$f.bak.$(date +%Y%m%d)"; done
   ```

2. In `~/.zshenv`, add two blocks from the
   [`~/.zshenv` template](dev-environment-setup.md#zshenv--runs-in-every-shell), in this
   order: the Homebrew block at its top (`if [ -x /opt/homebrew/bin/brew ]` through its
   `fi`; skip it if `~/.zshenv` already runs `brew shellenv`), then the NVM block
   (`# NVM —` through the `unset _NVM_PREFIX …` line). The NVM block finds Homebrew's nvm
   through `brew`, so the Homebrew block has to come first. Lines you merge later go where
   the template has them: the pipx `~/.local/bin` line goes between these two blocks,
   because the NVM block keeps nvm's Node ahead of anything prepended before it, not after.
3. In `~/.zshrc`, add the nvm completion lines from the
   [`~/.zshrc` template](dev-environment-setup.md#zshrc--runs-in-interactive-shells-only)
   (`# nvm completions` through `unset _NVM_PREFIX`). `~/.zshrc` needs nothing else for
   nvm: `~/.zshenv` already runs for interactive shells.

Copy the lines exactly, and add them around any tool-managed block rather than inside it.
The rest of the templates gets merged after the bootstrap, in
[dev-environment-setup.md §5](dev-environment-setup.md#5-replicating-on-a-new-workstation),
step 3.

> **Set up from an earlier version of this step?** It appended its own nvm lines to both
> files: in `~/.zshrc` an `NVM_DIR` export, an `nvm.sh` source line and a completion line,
> and in `~/.zshenv` an `NVM_DIR` export and a `# Bootstrap Homebrew in non-interactive
> shells` section. Those load nvm with its auto-use, which slows every shell, and an
> interactive shell loads it twice, putting nvm's Node on PATH twice. Remove them (the
> nvm items in [§5, step 3](dev-environment-setup.md#5-replicating-on-a-new-workstation)'s
> list; leave the pyenv lines until that merge), then add the blocks above.

```bash
# Load the new ~/.zshenv into this shell
source ~/.zshenv

# FIRST-TIME SETUP ONLY (nvm has no Node yet): install the repo's Node line (the
# major in .nvmrc), the newest 26.x. nvm also makes it the default for new shells.
# On a machine where nvm already has a Node, don't run this: run
# scripts/bash/update-toolchain.sh instead (Ongoing toolchain maintenance), which
# installs Node and the repo's sf under it, then points nvm's default at that exact
# version. A standalone install there can move a floating default to a Node that
# has no sf yet. Your other npm globals stay where they are: the script lists the
# ones the new Node lacks, with the command for each. Don't set nvm's default by
# hand either.
nvm install 26

# Verify
# Should show v26.x
node --version
npm --version
```

> **After setup, restart your terminal** (or any IDE/tool that spawns shells) so the updated PATH takes effect in all contexts.

If you already have `brew install node` and want to migrate to nvm, remove the Homebrew version after installing nvm — it is no longer needed:
```bash
# safe after nvm is installed and default is set
brew uninstall node
```

### Step 4 — Install pyenv and Python

[pyenv](https://github.com/pyenv/pyenv) lets you install and switch between Python versions without touching the system Python.

**Python 3.13 is the line this repository pins** (CI, the Docker image and `update-toolchain.sh` use it; 3.12 also works with CCI 4.x). CumulusCI 4.11.0 requires `<3.14`, so avoid Python 3.14 for CCI.

```bash
# Install pyenv, plus OpenSSL 3 for the Python 3.13 build (see the note below)
brew install pyenv openssl@3
```

Homebrew's pyenv is already on PATH, so it can install Python without any shell setup.
What pyenv adds to a shell is its shims, which make `python` resolve to a pyenv version,
and those come per project: the repo's `.envrc` puts them on PATH through
[direnv](dev-environment-setup.md#3-per-project-activation-direnv-envrc), set up in
[dev-environment-setup.md §5](dev-environment-setup.md#5-replicating-on-a-new-workstation).
Don't `echo` pyenv lines of your own into `~/.zshenv` or `~/.zshrc`, and don't add
`eval "$(pyenv init -)"` to either: a global `pyenv init` is the historical cause of stale
`.pyenv-shim` locks when several shells start at once
([pyenv rehash lock errors](dev-environment-setup.md#pyenv-cannot-rehash-couldnt-acquire-lock)),
and in both files it runs twice in every interactive shell.

In `~/.zshenv` (Step 3 backed it up), add the pyenv block from the
[`~/.zshenv` template](dev-environment-setup.md#zshenv--runs-in-every-shell)
(`# pyenv binary on PATH` through the `[ -d "$PYENV_ROOT/bin" ] …` line) after the NVM
block, where the template has it. It sets `PYENV_ROOT` and puts only pyenv's own `bin` on
PATH, for a pyenv installed from git rather than Homebrew; it has no `pyenv init`. Copy the
lines exactly, and add them around any tool-managed block rather than inside it.
`~/.zshrc` needs nothing for pyenv.

> **Set up from an earlier version of this step?** It appended three lines to both
> `~/.zshrc` and `~/.zshenv`: an `export PYENV_ROOT="$HOME/.pyenv"`, a
> `[[ -d $PYENV_ROOT/bin ]] && export PATH=…` line and `eval "$(pyenv init -)"`, so every
> interactive shell ran `pyenv init` twice. Remove all six (the pyenv items in
> [§5, step 3](dev-environment-setup.md#5-replicating-on-a-new-workstation)'s list), then
> add the block above. `python` then resolves to pyenv's only in the repo, once direnv is set
> up; outside it, that's by design (see
> [`python3` resolves to `/usr/bin/python3`](dev-environment-setup.md#python3-resolves-to-usrbinpython3-instead-of-pyenv-shim)).

```bash
# Load the new ~/.zshenv into this shell
source ~/.zshenv

# Install the latest 3.13.x patch automatically
PYTHON_VERSION=$(pyenv install --list | grep -E "^[[:space:]]*3\.13\.[0-9]+$" | tail -1 | tr -d '[:space:]')
pyenv install "$PYTHON_VERSION"
pyenv global "$PYTHON_VERSION"

# Verify
# Should show the latest 3.13.x patch. With no global pyenv init, `pyenv exec` runs the
# Python pyenv selects; a bare `python` resolves to it only in the repo, through .envrc.
pyenv exec python --version
```

> **`pyenv global` is the Python pyenv selects outside a project that pins its own:** what `pyenv exec` and `pyenv prefix` resolve to there, and what Step 7 builds pipx and CumulusCI on. `scripts/bash/update-toolchain.sh` moves it to each new 3.13 patch, but only when the old one holds no packages you pip-installed straight into it; otherwise it warns and leaves it. Prefer pipx or a virtualenv for tools, so that move stays automatic ([dev-environment-setup.md §4](dev-environment-setup.md#update-routine)).

> **Keep `openssl@3` installed.** Python 3.13 needs OpenSSL 3, but Homebrew is migrating to OpenSSL 4: plain `openssl` is now OpenSSL 4 and `pyenv` depends on it. Install `openssl@3` before `pyenv install` (the 3.13 build definition prefers it and otherwise falls back to Homebrew's default `openssl`), and leave it installed. Installing it by name marks it *installed on request*, so `brew upgrade` won't remove it later — if it does go missing, `cci` fails at startup with `Library not loaded: /opt/homebrew/opt/openssl@3/lib/libssl.3.dylib`. See [the troubleshooting entry](dev-environment-setup.md#cci-breaks-after-brew-upgrade-homebrew-openssl-4-migration) for the cause and why the toolchain can't move to OpenSSL 4 yet.

> **Using multiple Python versions?** You can install additional versions alongside (for example, another 3.12.x or 3.13.x patch) and switch per-project with a `.python-version` file. Keep whichever version you use for CCI consistent with what you pass to `pipx install cumulusci --python`.

### Step 5 — Clone the repository

Builds and the pre-merge gate need a git checkout, not a zip download or a plugin
install. The [build harness](build-harness.md) and the gate also support registered
linked worktrees (a harness build there is not yet verified live). Use a regular clone for direct CCI commands so CCI can
find the correct project root.

```bash
git clone <repository-url>
cd <repository-directory>
```

> Replace `<repository-url>` with the **Code → Clone** URL of the repository page you are reading this from (or use `gh repo clone <org>/<repo>` if you used `gh auth login` above). To contribute changes back, fork it first, as [CONTRIBUTING.md](../../CONTRIBUTING.md) describes.

### Step 6 — Create and activate a virtual environment (venv)

From the repository cloned in Step 5, create a project-specific virtual environment. This isolates the project's Python dependencies from your system and other projects.

This `.venv` is also the **gate interpreter**: the Python that runs the pre-merge gate (`scripts/ai/pr_gate.py`). The loop Stop hook (`.claude/hooks/stop_gate.py`) and the `validate_setup` "Gate interpreter" check look for it at `<main checkout>/.venv/bin/python`, and a git worktree resolves to the main checkout's `.venv`. (`$RLM_GATE_PYTHON` overrides this path if you keep the venv somewhere else.) Create it with Python 3.13, which is what CI uses, and install the gate's requirements into it:

```bash
# From the repo root. Named explicitly, so the venv is on 3.13 even if pyenv's global
# (or a .python-version) selects another version; `python` alone would use that one.
"$(pyenv prefix "$(pyenv latest 3.13)")/bin/python3" -m venv .venv

# Install everything pr_gate.py needs to run all of its checks (including cumulusci), one
# stage at a time: CumulusCI first, then the Robot packages, which CumulusCI 4.11.0's declared
# caps on seleniumlibrary and selenium contradict. pip's closing conflict warning is expected
# (prepare-rlm-org.yml and the Docker image install the same way). On an existing venv, stage 1
# downgrades the Robot packages and stage 2 restores them; if stage 2 fails, rerun it.
for n in 1 2; do .venv/bin/python -m pip install $(.venv/bin/python scripts/ai/pr_gate.py --requirements --all --stage $n); done

# Activate the venv
source .venv/bin/activate

# Your prompt should now show (.venv) prefix
# Verify
# Python 3.13.x
python --version
pip --version
# prints the interpreter path; names anything missing
python scripts/ai/gate_python.py
```

Building an org with the [build harness](build-harness.md#before-the-first-build) needs a Python that has PyYAML, and this venv does: run the harness with `.venv/bin/python`. A bare `cci flow run` does not need the venv when CumulusCI is installed with pipx (Step 7). The venv also matters if you contribute changes, because it is the interpreter for the pre-merge gate. You don't need to activate it to run the gate. `.envrc` selects the pyenv Python and doesn't activate `.venv`, so `python scripts/ai/pr_gate.py --base origin/main` starts under the pyenv Python (until direnv is set up, per [dev-environment-setup.md §5](dev-environment-setup.md#5-replicating-on-a-new-workstation), `pyenv exec python scripts/ai/pr_gate.py --base origin/main` does the same). When that interpreter lacks a selected check's dependency, the gate re-runs itself under this `.venv` (also from a git worktree) and prints a `note:` line saying so. If the venv is missing or incomplete, the note names the problem and the affected checks report `MISSING-DEP`.

> **Install the gate requirements even if you install CumulusCI via pipx (recommended, Step 7).** pipx keeps CCI in its own isolated environment, so the CCI you run day to day doesn't come from this venv. The gate does: without `cumulusci` and the other requirements here, `pr_gate.py` reports `MISSING-DEP` for a check whose dependency is absent, and a change to any `.md` file fails the gate for a setup reason. When `DEPS` in `scripts/ai/pr_gate.py` changes, rerun the install command above (`scripts/bash/update-toolchain.sh` does this for you).

To deactivate the venv when you're done:

```bash
deactivate
```

> **Tip:** Add `.venv/` to your `.gitignore` if it isn't already (this project's `.gitignore` covers it).

### Step 7 — Install CumulusCI

**Recommended: use pipx** — pipx installs CumulusCI in its own isolated Python environment, keeping it separate from your project venv and system Python.

```bash
# Install pipx via pyenv's Python — keeps all Python tooling under pyenv, not Homebrew
# Uses the pyenv global set in Step 4 ($(pyenv prefix) resolves to that version)
$(pyenv prefix)/bin/python3 -m pip install --user pipx

# Persist the pipx executable path for future shells, then update this shell too
$(pyenv prefix)/bin/python3 -m pipx ensurepath
export PATH="$HOME/.local/bin:$PATH"

# Install CumulusCI using the same Python version
pipx install cumulusci --python "$(pyenv prefix)/bin/python3"

# Verify
# Should show CumulusCI 4.x running on Python 3.13.x
cci version
```

> **Note on setuptools:** Earlier versions of this guide instructed `pipx inject cumulusci "setuptools<71"` to work around a `pkg_resources` issue in `pyfilesystem2`. This pin is **no longer needed or valid** — modern CumulusCI (4.8+) with snowfakery 4.x requires `setuptools>=75.4`, making the `<71` pin incompatible. If you have an older CCI install with the pin, run `scripts/bash/update-toolchain.sh`: it stops pipx recording the pin, upgrades CCI (after a Python patch bump it reinstalls it first) and installs `setuptools>=75.4` with `pipx runpip`. Don't `pipx inject` it: pipx 1.21+ holds a recorded injection at its installed version while it upgrades, and refuses an inject once the Robot pins are installed (see [pipx can't upgrade, reinstall or inject into CumulusCI](dev-environment-setup.md#pipx-cant-upgrade-reinstall-or-inject-into-cumulusci)).

If you prefer to use the project venv instead (activate it first per Step 6, then):

```bash
pip install cumulusci
cci version
```

### Step 8 — Install Salesforce CLI (`sf`)

Install `@salesforce/cli` via npm using the nvm-managed Node from Step 3. This is the Salesforce-recommended installation method.

```bash
# Install sf CLI globally via npm (nvm-managed Node must be active)
npm install -g @salesforce/cli

# Verify (must be 2.x or later)
# Check CLI >=2 and Node 26 (the line pinned in .nvmrc); platform/architecture and patch versions vary
sf --version
```

> **Why npm instead of Homebrew?** The Homebrew `sf` formula and `--cask sf` cask bundle their own copy of Node.js independently of nvm. This creates redundant Node installations and potential version conflicts. Installing via npm ties sf to your nvm-managed Node version, giving you a single Node installation to manage.

> **After switching from Homebrew sf to npm:** If you previously had `brew install --cask sf` or `brew install sf`, remove it first: `brew uninstall sf`.

> **npm globals and nvm versions:** npm global packages (like `@salesforce/cli`) are installed per nvm Node version. If you switch Node versions with `nvm use`, run `npm install -g @salesforce/cli` again in the new version, and install any other global you still want there the same way, one at a time (`npm install -g <name>`). Don't copy them all at once: a bulk copy also takes along any `npm link` whose project directory is gone, and npm lists that link by bare name, so the copy asks the registry for whatever package now has that name. A package you linked yourself (`npm link`) isn't a registry package: run `npm link` again from its project directory under the new version, never `npm install -g` with its name, which would fetch an unrelated package that happens to have it.

### Step 9 — Install SFDMU plugin (v5.6.4+)

SFDMU is a Salesforce CLI plugin for bulk data loading. **Version 5.6.4 or later is required** (5.6.4 fixed upsert matching for relationship-traversal externalIds; older 5.x releases duplicate records on rerun).

```bash
sf plugins install sfdmu

# Verify (should show 5.6.4 or later)
sf plugins list
```

### Step 10 — Authenticate with Salesforce

Salesforce CLI and CumulusCI keep separate org registries. An SF CLI login does
not create a CCI alias. For an existing org, authenticate to the same target org
in both tools; use `<sf-alias>` with `sf` and `<cci-alias>` with `cci`.

```bash
# Register an existing org with Salesforce CLI
sf org login web --alias <sf-alias>
# For a sandbox, add --instance-url https://test.salesforce.com

# Register that existing org with CCI (once per new CCI alias)
cci org connect <cci-alias>
# For a sandbox, add --sandbox to the connect command
cci org default <cci-alias>
```

For scratch-org creation, authenticate the Dev Hub separately in Salesforce CLI:

```bash
sf org login web --alias devhub --set-default-dev-hub --instance-url https://login.salesforce.com
```

Once Step 11 passes, create and build the target scratch org using the [org-operations quick start](org-operations.md#create-a-scratch-org); the build harness it uses creates the org and registers its CCI alias.

### Step 11 — Verify the full setup

The validator checks Python, CumulusCI, Salesforce CLI, SFDMU, Node.js,
Robot/browser dependencies, Playwright, and the gate interpreter (the `.venv` from
[Step 6](#step-6--create-and-activate-a-virtual-environment-venv)) without
connecting to an org. A missing or incomplete gate interpreter is a warning,
not a failure. Install Chrome or
Chromium yourself before running it: `brew install --cask google-chrome` on
macOS, or your distribution's Chromium package on Linux.

**CCI installed with pipx:** Robot dependency auto-fix targets the pipx CumulusCI
environment via `pipx runpip cumulusci install -r robot/requirements.txt`.
With the default `auto_fix_robot=true`, it runs when Robot Framework,
SeleniumLibrary or webdriver-manager is missing, or selenium is missing or below
4.10 (only selenium has a version check). `auto_fix_ui` also creates the
[Playwright environment](#playwright-for-the-browser-setup-steps) when this
checkout has none (about 390 MB); without it the validator fails:

```bash
cci task run validate_setup -o auto_fix_ui true
```

**CCI installed in a project venv:** activate that venv and install the Robot
requirements there first. The validator's Robot and urllib3 auto-fixes use pipx,
so disable them to avoid modifying a separate environment:

```bash
source .venv/bin/activate
python -m pip install --upgrade -r robot/requirements.txt
cci task run validate_setup -o auto_fix_ui true -o auto_fix_robot false -o auto_fix_urllib3 false
```

A passing result requires the Robot packages in the environment running CCI,
Playwright and its browser in `.venv-ui`, Chrome/Chromium, and either webdriver-manager or a compatible ChromeDriver on
PATH. SFDMU updates are controlled by `auto_fix` (default true). The independent
`auto_fix_urllib3` option defaults to false and also targets pipx when enabled;
`robot/requirements.txt` includes the required urllib3 version for either setup.
The validator does not install Salesforce CLI, Node.js, Python, or Chrome.

### Using Claude Code with this project

[Claude Code](https://claude.com/claude-code) spawns **non-interactive shells**, so don't rely on `~/.zshrc` for anything it needs: depending on how it was launched it may not see that file, or may see a snapshot taken when it started. Without `~/.zshenv`, Claude Code's Bash tool cannot find nvm-managed Node (`sf`, `node`), pipx's `cci` or pyenv. Steps 3 and 4 above copy the Homebrew, NVM and pyenv blocks of the [§2 `~/.zshenv` template](dev-environment-setup.md#zshenv--runs-in-every-shell) into `~/.zshenv`, and [dev-environment-setup.md §5](dev-environment-setup.md#5-replicating-on-a-new-workstation) merges the rest, including the `~/.local/bin` line for `cci` and the direnv line that puts pyenv's `python` on PATH in the repo. If you skipped those blocks, add them now. The template deliberately has no `pyenv init`; don't add one.

**Verify Claude Code can see your tools** by asking it to run:

```bash
node --version && sf --version && cci version && pyenv exec python --version
```

If any command returns "not found", check that `~/.zshenv` contains the blocks from the §2 `~/.zshenv` template (Steps 3 and 4 copy the Homebrew, NVM and pyenv ones), then **restart Claude Code** so it picks up the updated PATH. A bare `python --version` reports pyenv's Python only inside the repo, once direnv is set up ([dev-environment-setup.md §5](dev-environment-setup.md#5-replicating-on-a-new-workstation)); before that, or outside the repo, it reports macOS's `/usr/bin/python3` or nothing. That's by design (there's no global `pyenv init`), so don't add one to fix it.

**After any PATH change** (new nvm version, new pyenv version, new pipx install), restart Claude Code — it inherits the PATH from the shell that launched it and does not reload `~/.zshenv` mid-session.

### Ongoing toolchain maintenance

Once the bootstrap above is complete, ongoing updates (new Python patches,
Node 26 refreshes, sf/CCI/SFDMU upgrades) are handled by a single script:

```bash
scripts/bash/update-toolchain.sh
```

It walks `brew update` → keep `openssl@3` installed on request → `brew upgrade --formula` (casks are yours to upgrade) → latest patch in your pinned Python line (stopping if it can't import `ssl`) → the newest patch of the Node line in `.nvmrc` → the `sf` that runs, via `npm install -g` for an npm install or `sf update` for an installer-based one (other copies on PATH are named, not updated), then nvm's default moved to the new exact Node once `sf` runs under it, and your other npm globals listed, not moved → CCI reinstall/upgrade → Robot pins reinstalled (`pipx runpip`) → `sf plugins update` → gate interpreter `.venv` refresh (if it exists) → `cci task run validate_setup`. Major-line pins: Python's (3.13) is at the top of the script, Node's (26) is `.nvmrc`.

For the full architecture — shell config responsibilities, the per-project `.envrc` pattern via [direnv](https://direnv.net/), troubleshooting, and instructions for replicating on a new workstation — see [`docs/guides/dev-environment-setup.md`](dev-environment-setup.md).

**Validating the full setup from an agent:** Follow [Step 11](#step-11--verify-the-full-setup) using the command for your CCI installation method. The Robot and urllib3 auto-fixes target pipx, not a project venv. No org connection is needed.

---

## Prerequisites

> **macOS users:** See [macOS Environment Setup (Homebrew + pyenv + nvm)](#macos-environment-setup-homebrew--pyenv--nvm) for a step-by-step guide using Homebrew, pyenv (Python), nvm (Node.js), and pipx — including git, gh, GCM, and Cursor integration.

### Required Software

1. **git**
   - Installation (macOS): `brew install git` — or use the Xcode Command Line Tools (`xcode-select --install`)
   - Verify: `git --version`

2. **GitHub CLI** (`gh`) — recommended
   - Used for cloning, PR workflows, and authentication
   - Installation: `brew install gh` (macOS) — see https://cli.github.com/
   - Verify: `gh --version`
   - Authenticate: `gh auth login`

3. **Git Credential Manager** (GCM) — recommended
   - Provides secure, cross-platform credential storage for HTTPS git operations
   - Installation: `brew install --cask git-credential-manager` (macOS) — see https://github.com/git-ecosystem/git-credential-manager
   - Configured automatically after installation

4. **Salesforce CLI** (`sf` CLI)
   - Version 2.x or later; use Node.js 26, the line pinned in `.nvmrc`, to meet this repository's npm engine requirement (`engines.node: >=26`)
   - Installation (macOS): `npm install -g @salesforce/cli` — see https://developer.salesforce.com/tools/salesforcecli
   - Verify: `sf --version`

5. **CumulusCI** (CCI)
   - Minimum version: 4.10.1 (as specified in `cumulusci.yml`; older versions fail with `INVALID_AUTH_HEADER` against current `sf`)
   - Installation: **prefer** `pipx install cumulusci --python "$(pyenv prefix)/bin/python3"` (ensure your pyenv global is set to a supported version — 3.12 or 3.13). If you don't use pipx: create a virtual environment and run `pip install cumulusci` inside it.
   - Verify: `cci version`

6. **SFDMU (Salesforce Data Move Utility)**
   - **Version 5.6.4 or later required** (v4.x is no longer supported; pre-5.6.4 5.x breaks Upsert matching on relationship externalIds)
   - Required for data loading tasks
   - Installation: `sf plugins install sfdmu`
   - Verify: `sf plugins list` (should show sfdmu 5.6.4 or later)
   - The `validate_setup` task checks and auto-updates the SFDMU version
   - Documentation: https://help.sfdmu.com/

7. **Node.js** — required by the `sf` CLI and SFDMU plugin
   - Use **Node 26**, the line pinned in `.nvmrc` (`package.json` declares `engines.node: >=26`; the Docker image and the build workflow use 26)
   - Installation (macOS): `brew install nvm` then `nvm install 26` (recommended) on a first-time setup; once nvm has a Node, run `scripts/bash/update-toolchain.sh` instead — see Step 3 in the macOS setup guide
   - Verify: `node --version`

8. **Python** (for custom tasks and the repo's AI/schema-diff scripts)
   - Python 3.11 to 3.13 (CumulusCI 4.11.0 requires `>=3.11,<3.14`); **3.13 recommended** (what the CI workflow, the Docker image, `update-toolchain.sh` and the dev-environment-setup guide use; 3.12 also works; 3.14 is outside CumulusCI's supported range). (The standalone schema-diff and skill-manifest scripts need only 3.10.)
   - macOS: use [pyenv](https://github.com/pyenv/pyenv) — `brew install pyenv` — to manage versions
   - Required packages are included with CumulusCI; use a venv for local script development
   - The repo's `.venv` is also the gate interpreter for `scripts/ai/pr_gate.py`: create it with Python 3.13 and install the gate requirements into it (see [Step 6](#step-6--create-and-activate-a-virtual-environment-venv))

### Required Salesforce Access

- Salesforce org with Revenue Cloud licenses
- Appropriate permissions for metadata deployment
- For scratch orgs: Dev Hub enabled

## Installation

1. **Clone the repository** as in [Step 5](#step-5--clone-the-repository), and run the
   rest from its root.

2. **Install CumulusCI:**
   ```bash
   pipx install cumulusci
   ```
   Prefer **pipx** so CumulusCI runs in an isolated environment and does not install into your global Python. If you don't use pipx, create a [virtual environment](https://docs.python.org/3/library/venv.html) first, then run `pip install cumulusci` inside it.

   #### Setup for headless robot runs

   Required if you use Robot-backed setup tasks such as `enable_clm_context_service`, `enable_constraints_settings`, `configure_revenue_settings`, `configure_core_pricing_setup`, `enable_timeline`, or `reorder_app_launcher`, `configure_product_discovery_settings` with a toggle, or the on-demand `prepare_promotions`, `prepare_promotions_default`, their setup tasks and `remove_promotion_execution_step`. `enable_document_builder_toggle` (in `prepare_docgen`) needs it too, as its fallback, unless [Playwright](#playwright-for-the-browser-setup-steps) is installed:

   1. **Python packages** — Robot Framework, selenium (4.10+), SeleniumLibrary, webdriver-manager, urllib3. Keep them in the **same environment as CumulusCI** so CCI tasks can run the `robot` command. A full dependency set is in **`robot/requirements.txt`**. If you use **pipx** for CumulusCI (recommended):
     ```bash
     pipx runpip cumulusci install -r robot/requirements.txt
     ```
     If you use a project virtual environment: `python -m pip install --upgrade -r robot/requirements.txt` inside the venv. Use the [venv validation command](#step-11--verify-the-full-setup) with pipx auto-fixes disabled. If you previously installed these globally, uninstall first: `python3 -m pip uninstall -y robotframework-seleniumlibrary robotframework selenium webdriver-manager`.

     > **selenium 4.10+ required:** The `executable_path` argument was removed from the Chrome WebDriver in selenium 4.10. `robot/requirements.txt` sets a newer selenium minimum than that (see the file for the current pin). If selenium is older than that pin, update the requirements in the environment running CCI. Validator auto-upgrade targets pipx only; venv users should run `python -m pip install --upgrade -r robot/requirements.txt` inside the venv.

   2. **Chrome or Chromium** — Robot tasks run headless by default and require Chrome or Chromium. (Use `BROWSER=firefox` to run with Firefox instead.)
     - **macOS:** Install [Google Chrome](https://www.google.com/chrome/) or `brew install chromium`
     - **Linux:** `apt install chromium` (Debian/Ubuntu) or `dnf install chromium` (Fedora)
     - **CI:** Set `CHROME_BIN` to the browser path (e.g. `/usr/bin/chromium`)
     - **Alternate browser:** Set `CHROME_BINARY` to launch a specific Chrome executable instead of the stock install. It takes precedence over `CHROME_BIN`. Pair it with `CHROMEDRIVER_PATH` (step 3) so the driver matches. See [Chrome for Testing](#chrome-for-testing-managed-workstations).

   3. **ChromeDriver** — webdriver-manager downloads it automatically at runtime. If webdriver-manager is not installed, ChromeDriver must be on `PATH` or at `/usr/bin/chromedriver` (e.g. `apt install chromium-driver` on Debian/Ubuntu). Set `CHROMEDRIVER_PATH` to force a specific driver; it wins over every other lookup, and is ignored with a warning if it is not an executable file.

   4. **Salesforce CLI** — The task uses `sf org open --url-only` to authenticate the browser; ensure `sf` is installed and the org is logged in.

   5. **Verify** — Use the [validation command for your CCI environment](#step-11--verify-the-full-setup) (no org required) to check dependencies, including Chrome/Chromium and ChromeDriver. It reports the overrides above when set, and flags a Chrome/ChromeDriver major-version mismatch: it fails when the browser comes from an override, and warns when the browser path was found by search. It also warns when a browser override is set but no ChromeDriver is (webdriver-manager would size its driver for stock Chrome, not the override), and fails when an override exists but does not run cleanly (e.g. a build for the wrong architecture, or one that exits with an error such as a missing shared library).

   #### Playwright for the browser setup steps

   Playwright is a required part of setup: `validate_setup` fails without it, and says what to do (usually the command to run). (`-o require_ui false` makes that a warning.) A build still completes without it, for now: it only warns, `enable_document_builder_toggle` (step 2 of `prepare_docgen`) then uses the Robot setup above, and `enable_revenue_insights` changes nothing. Playwright gives a clearer failure and needs no ChromeDriver. `scripts/bash/update-toolchain.sh` creates its environment, `.venv-ui`, in the main checkout; if it can't (a blocked download, for example), the script ends in failure with the command to run. To create it yourself, in a fresh clone for example, and again when the pin in `scripts/setup_ui/requirements.txt` changes, run:

   ```bash
   cci task run validate_setup -o auto_fix_ui true
   ```

   `enable_revenue_insights` (step 4 of `prepare_revenue_settings`, which switches on Revenue Insights) runs only with Playwright. Without it, that step warns, names the command that sets it up and where to run it (usually this one, here) and changes nothing; a set-up but broken environment (a browser that crashes on start, or a check that does not finish in 2 minutes) fails the step.

   The command creates `.venv-ui` at the repository root and downloads a small headless Chromium into it, about 390 MB together [Measured: 2026-12-30, macOS], in each checkout that has its own. Nothing goes to Playwright's own cache in your home folder, and a browser that is only there is not used: when `validate_setup` says that the browser is not installed inside `.venv-ui`, the same command puts it there. To keep the browser in another folder, set `PLAYWRIGHT_BROWSERS_PATH` to it, for this command and for each run. The command changes nothing in CumulusCI's environment. When `CHROME_BINARY` is set, Playwright uses that browser and downloads none. To remove it, delete `.venv-ui`.

   A checkout uses the first of these. Nothing is looked for in your home folder or anywhere else outside a checkout:

   1. The interpreter that `RLM_SETUP_UI_PYTHON` names.
   2. Its own `.venv-ui`.
   3. In a linked git worktree with none of its own: the main checkout's `.venv-ui`, when it can be run from there. (Not when the main checkout keeps its Git data in a separate folder.) `auto_fix_ui` leaves that one alone and names it; run the command in the main checkout to repair it. CumulusCI does not run in a linked worktree, so to give a worktree its own (when its branch pins another version, for example), run `python3 -m tasks.setup_ui_utils` at its root, with `RLM_SETUP_UI_PYTHON` unset. A `.venv-ui` that is a link to the main checkout's counts as the main checkout's: remove the link first.

   A separate clone has no link to your main checkout, so it needs its own environment, or the variable (in that clone's `.env.local`, for example):

   ```bash
   export RLM_SETUP_UI_PYTHON=<main checkout>/.venv-ui/bin/python
   ```

   A borrowed environment must have the version that this checkout pins; `validate_setup` fails when it doesn't.

   #### Chrome for Testing (managed workstations)

   Needed only on some managed workstations, where stock headless Chrome crashes on Salesforce Setup pages (the root cause is not confirmed; it has only been seen on managed machines): a Robot step (e.g. `enable_document_builder_toggle` in `prepare_docgen`, when it runs its Robot suite) fails with `Unable to receive message from renderer`, even though Chrome loads other sites. [Chrome for Testing](https://googlechromelabs.github.io/chrome-for-testing/) is a separate Chrome build that does not touch your regular install, and it loads those pages. Install a browser and a driver of the **same version** (`npx` ships with Node.js):

   ```bash
   # keep browser and driver identical (157.0.8103.78 is the version measured on managed workstations)
   CFT_VERSION=157.0.8103.78
   npx -y @puppeteer/browsers install "chrome@$CFT_VERSION" --path ~/.cache/cft
   npx -y @puppeteer/browsers install "chromedriver@$CFT_VERSION" --path ~/.cache/cft
   ```

   Each command prints the installed executable's path. Export both before running CCI (macOS Apple silicon paths for 157.0.8103.78 shown; substitute your version, since `CFT_VERSION` is not kept once the shell exits), then rerun `validate_setup`:

   ```bash
   export CHROME_BINARY="$HOME/.cache/cft/chrome/mac_arm-157.0.8103.78/chrome-mac-arm64/Google Chrome for Testing.app/Contents/MacOS/Google Chrome for Testing"
   export CHROMEDRIVER_PATH="$HOME/.cache/cft/chromedriver/mac_arm-157.0.8103.78/chromedriver-mac-arm64/chromedriver"
   ```

   **ChromeDriver 158+ and Lightning pages (2026-11).** ChromeDriver 158 (verified through 159) treats every element inside an LWC synthetic shadow tree as detached: it checks reachability against its own copy of `window.ShadowRoot`, saved before Lightning replaces it, so a WebDriver XPath lookup that matches such an element (text XPaths, `//button` on Setup pages) raises `StaleElementReferenceException`. The browser version does not matter (Chrome 158 with chromedriver 157 passes), and no 158 or 159 driver fixes it (158.0.8127.88, the exact CfT pair, and 159.0.8154.33 were measured). The Robot resources handle it: right after `Create Webdriver` they call `Allow Synthetic Shadow Element References` (`robot/rlm-base/resources/ChromeOptionsHelper.py`), which makes ChromeDriver read the page's own `window.ShadowRoot` again. Stock Chrome with its own driver needs no pin. If you added the Chrome for Testing 157 lines to `.env.local` only for this, you can delete them.

   Build-harness runs started from a direnv-loaded shell or `./tui-cci` pick up `.env.local`; `harness.py` also loads it. `validate_setup` shows `(from CHROME_BINARY)` when an override is active.

   Both variables are unset by default, and nothing changes when they are unset. On machines that need them, put them in `.env.local` at the repo root as `KEY="value"` lines without `export` (`$HOME` expands; quote the value, since the Chrome path has spaces and one unparsable line stops the file from loading). On other platforms use the paths `npx` prints. It's gitignored. The tracked `.envrc` loads it as dotenv, and `./tui-cci` loads the same file for any variable the shell has not already set. Don't add them to `.envrc` itself: it's tracked, so git overwrites local edits to it.

3. **Install SFDMU (v5.6.4+):**
   ```bash
   sf plugins install sfdmu
   ```

4. **Verify installations:**
   ```bash
   sf --version
   cci version
   # Should show sfdmu 5.6.4 or later
   sf plugins list
   ```
   **Headless robot env — no org or flow required:** With pipx, run the command below. For project-venv CCI, use the [venv validation command](#step-11--verify-the-full-setup) after installing its requirements:
   ```bash
   cci task run validate_setup
   ```
   Or manually: `~/.local/pipx/venvs/cumulusci/bin/robot --version` and `~/.local/pipx/venvs/cumulusci/bin/python -c "import SeleniumLibrary; print('SeleniumLibrary OK')"` (pipx path; on Windows use `...\Scripts\robot.bat`). If all checks pass, your env is ready for headless robot tasks when the org is configured.

5. **Authenticate an existing org with Salesforce CLI:**
   ```bash
   sf org login web --alias <sf-alias>
   # For a sandbox, add --instance-url https://test.salesforce.com
   ```
   For scratch orgs, follow [Step 10](#step-10--authenticate-with-salesforce) for Dev Hub authentication and scratch-org creation instead.

6. **Register the same existing org with CumulusCI:**
   SF CLI and CCI aliases belong to separate registries. Connect once per new CCI alias, then select it as the default:
   ```bash
   cci org connect <cci-alias>
   # For a sandbox, add --sandbox to the connect command
   cci org default <cci-alias>
   ```
