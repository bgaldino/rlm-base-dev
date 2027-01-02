# Developer Environment Setup

Canonical reference for setting up a local dev environment to work on
**rlm-base-dev** (and similar Salesforce / CumulusCI projects) on macOS.

This document captures **two layers**:

1. **System layer** — versioned toolchain shared across all projects on the
   workstation (Homebrew, nvm, pyenv, pipx, direnv).
2. **Project layer** — per-project pins via `.envrc`, activated automatically
   when you `cd` into the project directory.

The goal is one inventory you can share with teammates so every workstation
ends up with the same layered structure — not the same exact patch versions.

> **Audience:** people who build orgs with this repository or contribute to it:
> new contributors bootstrapping a workstation, or existing
> contributors replicating the setup on a second machine. This is the advanced
> path: a clone with the build toolchain (`build`). If you only use the skills, or work in an org somebody else
> built, you can start without it: see the [install guide](agent-skill-discovery.md)
> and the [`setup-tiers`](../../skills/setup-tiers/SKILL.md) skill, which says
> what your setup can run. For the very first
> install steps (Homebrew, git, nvm, pyenv), follow the
> [local installation guide](local-installation.md#macos-environment-setup-homebrew--pyenv--nvm)
> (Steps 1–11). This doc describes the **target
> architecture** and **ongoing maintenance** once those are in place.
>
> **AI agents:** read the [toolchain skill](../../skills/toolchain/SKILL.md)
> before auditing or changing a workstation. It covers the read-only audit, the
> safety rules, and cross-workstation verification.
>
> **Pasting commands into an interactive zsh?** Run `setopt interactivecomments`
> first. Without it zsh treats `#` as a command, so a comment line can run or
> swallow the commands after it.

---

## 1. Toolchain inventory

| Tool | Installer | Purpose | Pin strategy |
|------|-----------|---------|--------------|
| **Homebrew** | macOS pkg installer (one-time) | Package manager for everything below | latest |
| **direnv** | `brew install direnv` | Per-project env activation on `cd` | latest |
| **nvm** | `brew install nvm` | Node version manager | latest |
| **Node.js** | `nvm install 26` on a first-time setup only; once nvm has a Node, `scripts/bash/update-toolchain.sh` | JavaScript runtime for `sf` CLI | major line pinned in `.nvmrc` (`26`) |
| **pyenv** | `brew install pyenv` | Python version manager | latest |
| **OpenSSL 3** | `brew install openssl@3` | TLS library the pyenv Python 3.13 builds link against | `openssl@3`; keep installed — see [OpenSSL 4 migration](#cci-breaks-after-brew-upgrade-homebrew-openssl-4-migration) |
| **Python** | `pyenv install $(pyenv latest -k 3.13)` | Runtime for CumulusCI + scripts | major.minor line (`3.13`) |
| **pipx** | `$(pyenv prefix)/bin/python3 -m pip install --user pipx` | Isolated CLI installs (CCI) | latest |
| **CumulusCI** | `pipx install cumulusci --python "$(pyenv prefix)/bin/python3"` | Orchestration engine | latest; ensure `setuptools>=75.4` (snowfakery 4.x requirement) |
| **Salesforce CLI (`sf`)** | `npm install -g @salesforce/cli` | Salesforce metadata + data | latest (`npm install -g @salesforce/cli@latest`; `sf update` refuses npm installs) |
| **SFDMU plugin** | `sf plugins install sfdmu` | Bulk data import/export | v5.6.4+ required (enforced by `cci task run validate_setup`) |
| **Gate interpreter (`.venv`)** | `"$(pyenv prefix "$(pyenv latest 3.13)")/bin/python3" -m venv .venv` + `for n in 1 2; do .venv/bin/python -m pip install $(.venv/bin/python scripts/ai/pr_gate.py --requirements --all --stage $n); done` (main checkout root) | Runs `scripts/ai/pr_gate.py` locally, in the loop Stop hook, and for the `validate_setup` "Gate interpreter" check | Python `3.13` (matches CI); packages from `pr_gate.py`'s `DEPS` (CumulusCI pinned to CI's version) |
| **Chrome for Testing** *(managed workstations only)* | `npx -y @puppeteer/browsers install chrome@<v>` + `chromedriver@<v>` (same version, `--path ~/.cache/cft`) | Browser for the Robot setup tasks where stock Chrome crashes on Setup pages | 157.0.8103.78 measured; browser and driver identical; paths go in `.env.local` ([local-installation.md](local-installation.md#chrome-for-testing-managed-workstations)). Not needed for ChromeDriver 158+ (the Robot resources handle it) |
| **gh, git, GCM** | `brew install gh git; brew install --cask git-credential-manager` | Source control + PR workflow | latest |
| **Doc snapshot tooling** *(optional)* | `pip install -r scripts/doc_snapshot/requirements.txt && python -m playwright install chromium` (in any venv) | Refresh the Salesforce Help / Dev Guide corpus under `docs/salesforce/` (`python -m scripts.doc_snapshot`; see its [README](../../scripts/doc_snapshot/README.md)) | versions in `requirements.txt`; only needed to re-snapshot docs |

**Pin philosophy:**
- **Major line, not minor.** Patch versions move forward automatically. Bumping
  a major line (Python 3.13 → 3.14, Node 26 → 27) is a deliberate, tested
  change: Python's line is `PY_LINE` in `scripts/bash/update-toolchain.sh`, and
  Node's is `.nvmrc`, which the Dockerfile's `NODE_MAJOR`, CI's setup-node and
  `package.json`'s `engines` must match (`tests/toolchain/test_node_line.py` checks it).
  Don't float Node on `lts/*`: it would jump a major the day the next one
  becomes LTS, with no test step.
- **pyenv and nvm are version managers, not version pickers.** Let them
  resolve the latest installed patch: `.envrc` picks the newest installed
  3.13.x and the newest installed patch of `.nvmrc`'s major, the ones
  `pyenv latest 3.13` and a bare `nvm use` would pick, by listing their versions
  dirs (the commands themselves cost most of a second in every repo shell).

---

## 2. System layout

```
~/.zshenv                            All zsh shells (login, interactive, scripts, Claude Code Bash)
~/.zprofile                          Login shells only
~/.zshrc                             Interactive shells only

/opt/homebrew/                       Homebrew prefix (Apple Silicon)
~/.nvm/                              nvm dir; node versions under versions/node/
~/.pyenv/                            pyenv dir; python versions under versions/
~/.local/bin/                        pipx-installed CLIs (cci, etc.)

<project>/.envrc                     direnv config — per-project pyenv + nvm pins
<project>/.venv/                     gate interpreter — Python 3.13 venv with pr_gate.py's requirements
```

`<project>/.venv` lives in the **main checkout** only. A git worktree (including
Claude Code's `.claude/worktrees/*` and the loop's `.loop/wt-*`) resolves to the
main checkout's `.venv`, so one venv serves every worktree. `scripts/ai/pr_gate.py`,
the loop Stop hook (`.claude/hooks/stop_gate.py`) and the `validate_setup` "Gate
interpreter" check all find it through `scripts/ai/gate_python.py`; set
`$RLM_GATE_PYTHON` to point them at a venv kept elsewhere. It is separate from the
pipx venv that runs `cci`: pipx's copy of CumulusCI doesn't count, because the gate
imports `cumulusci` itself. `.envrc` doesn't activate it either. It doesn't need to:
started under any `python`, `pr_gate.py` re-runs itself under the gate interpreter when
that interpreter lacks a selected check's dependency.

### Shell config responsibilities

Each file does one job. No duplication, except a line that re-asserts a setting
something later overrides: Homebrew's `brew shellenv` in `~/.zprofile` (after
macOS `path_helper`), and an export repeated after a tool-managed block that
resets it (see [the `NODE_EXTRA_CA_CERTS` entry](#node-tls-errors-behind-a-corporate-ca-node_extra_ca_certs) in §6).

The templates below show only this toolchain's lines. Your rc files may also hold
**tool-managed blocks**: sections that another tool writes and keeps up to date,
usually between marker comments such as `# >>> tool >>>` … `# <<< tool <<<` or
`# tool-managed-start` … `# tool-managed-end`. Managed workstations commonly add
them for corporate certificates, proxies, PATH entries or telemetry. Leave them
where the tool put them and don't edit inside them: the tool rewrites them on its
next update, and moving one to another file can break what it configures. Add
this toolchain's lines around them instead.

#### `~/.zshenv` — runs in **every** shell
Must be **fast** (~70ms target). No interactive features.

```sh
# Homebrew — detect prefix on Apple Silicon (/opt/homebrew) and Intel (/usr/local).
# Using `brew shellenv` here (rather than just adding bin to PATH) sets MANPATH,
# INFOPATH, and HOMEBREW_* env vars too, so later `brew --prefix nvm` works
# in non-login shells.
if [ -x /opt/homebrew/bin/brew ]; then
  eval "$(/opt/homebrew/bin/brew shellenv)"
elif [ -x /usr/local/bin/brew ]; then
  eval "$(/usr/local/bin/brew shellenv)"
fi

# pipx-installed CLIs
export PATH="$HOME/.local/bin:$PATH"

# NVM — function definitions + default node bin on PATH (no slow `nvm use`).
# nvm.sh is found the way the repo's .envrc finds it: Homebrew's first, via
# `brew --prefix nvm` (/opt/homebrew/opt/nvm on Apple Silicon, /usr/local/opt/nvm
# on Intel), else nvm's own installer's, in $NVM_DIR ($XDG_CONFIG_HOME/nvm when
# that variable was set at install time). An inherited $NVM_DIR is kept.
#
# We skip the full `nvm use default` activation cycle (slow) and just resolve
# `default` to a concrete vX.Y.Z via nvm's public API, then prepend that bin
# dir. `nvm version default` handles any alias chain — the exact version
# `update-toolchain.sh` sets, a major such as `26`, or a glob such as `lts/*` —
# without depending on nvm's internal alias-cache file layout. Never prepend
# the newest installed version instead (`ls "$NVM_DIR/versions/node" | sort -V
# | tail -1`): installing the next major early would then move every shell to it.
#
# That lookup alone costs about 0.4s, in every shell, so its answer is kept in
# ~/.cache/nvm-default-version ($XDG_CACHE_HOME when set) with the NVM_DIR it
# came from. It's looked up again when anything under $NVM_DIR/alias is newer
# than the cache (`nvm alias default`, which update-toolchain.sh runs), when a
# Node is installed or removed, or when NVM_DIR is another dir. The cache is
# stamped with the time its lookup started, so a change made during one still
# counts. To force a lookup: rm ~/.cache/nvm-default-version
#
# When $DIRENV_DIR is set and PATH already holds an nvm Node, move that Node's
# bin dir (the first one that holds a `node`) back to the front instead: this shell was started
# from one that already loaded a project's .envrc (an agent's, IDE task's or
# script's `zsh -c`), and it inherits that PATH, with .envrc's Node
# first, or this block's `default` from the parent for a project that doesn't
# pin Node. The `direnv export` below sees the .envrc already loaded and
# changes nothing, so a Node prepended here would win over the project's
# pinned line. Skipping isn't enough either: the lines above (`brew shellenv`,
# ~/.local/bin) have already moved their dirs ahead of the inherited Node, and
# a `node` there (a Homebrew one, or a tool's shim such as DevBar's
# ~/.local/bin/node on managed workstations) would win. This needs no nvm.sh,
# so it also runs where none is found. Without an nvm Node on PATH there is
# nothing to keep, so `default` goes first as usual. Either way the chosen dir
# moves to the front rather than being added again, so nested shells don't
# accumulate copies of it; the rest of PATH, empty entries included, keeps its
# order. The loops split PATH with parameter expansion, which works in zsh and
# sh alike.
export NVM_DIR="${NVM_DIR:-$HOME/.nvm}"
_NVM_SH=""
_NVM_PREFIX="$(brew --prefix nvm 2>/dev/null || true)"
if [ -n "$_NVM_PREFIX" ] && [ -s "$_NVM_PREFIX/nvm.sh" ]; then
  _NVM_SH="$_NVM_PREFIX/nvm.sh"
elif [ -s "$NVM_DIR/nvm.sh" ]; then
  _NVM_SH="$NVM_DIR/nvm.sh"
elif [ -n "${XDG_CONFIG_HOME:-}" ] && [ -s "$XDG_CONFIG_HOME/nvm/nvm.sh" ]; then
  export NVM_DIR="$XDG_CONFIG_HOME/nvm"
  _NVM_SH="$NVM_DIR/nvm.sh"
fi
[ -n "$_NVM_SH" ] && . "$_NVM_SH" --no-use
_NVM_BIN=""
if [ -n "${DIRENV_DIR:-}" ]; then
  _NVM_LEFT="$PATH:"
  while [ -n "$_NVM_LEFT" ] && [ -z "$_NVM_BIN" ]; do
    _NVM_D="${_NVM_LEFT%%:*}" _NVM_LEFT="${_NVM_LEFT#*:}"
    case "$_NVM_D" in
      "$NVM_DIR"/versions/node/*/bin) [ -x "$_NVM_D/node" ] && _NVM_BIN="$_NVM_D" ;;
    esac
  done
fi
if [ -z "$_NVM_BIN" ] && [ -n "$_NVM_SH" ]; then
  _NVM_CACHE="${XDG_CACHE_HOME:-$HOME/.cache}/nvm-default-version" _NVM_VER=""
  if [ -r "$_NVM_CACHE" ] && [ ! "$NVM_DIR/versions/node" -nt "$_NVM_CACHE" ] && \
     [ -z "$(find "$NVM_DIR/alias" -newer "$_NVM_CACHE" 2>/dev/null)" ]; then
    { read -r _NVM_D && read -r _NVM_VER; } < "$_NVM_CACHE" 2>/dev/null
    [ "$_NVM_D" = "$NVM_DIR" ] || _NVM_VER=""
    case "$_NVM_VER" in N/A|system) ;; */*) _NVM_VER="" ;; v[0-9]*) ;; *) _NVM_VER="" ;; esac
  fi
  if [ -z "$_NVM_VER" ]; then
    _NVM_MARK="$_NVM_CACHE.$$"
    { mkdir -p "${_NVM_CACHE%/*}" && touch "$_NVM_MARK"; } 2>/dev/null || _NVM_MARK=""
    _NVM_VER="$(nvm version default 2>/dev/null)"
    if [ -n "$_NVM_MARK" ]; then
      { [ -n "$_NVM_VER" ] && printf '%s\n%s\n' "$NVM_DIR" "$_NVM_VER" > "$_NVM_MARK.new" \
          && touch -r "$_NVM_MARK" "$_NVM_MARK.new" && mv -f "$_NVM_MARK.new" "$_NVM_CACHE"
        rm -f "$_NVM_MARK" "$_NVM_MARK.new"; } 2>/dev/null
    fi
  fi
  if [ -n "$_NVM_VER" ] && [ "$_NVM_VER" != "N/A" ] && \
     [ -d "$NVM_DIR/versions/node/$_NVM_VER/bin" ]; then
    _NVM_BIN="$NVM_DIR/versions/node/$_NVM_VER/bin"
  fi
fi
if [ -n "$_NVM_BIN" ]; then
  _NVM_REST="" _NVM_LEFT="$PATH:"
  while [ -n "$_NVM_LEFT" ]; do
    _NVM_D="${_NVM_LEFT%%:*}" _NVM_LEFT="${_NVM_LEFT#*:}"
    [ "$_NVM_D" = "$_NVM_BIN" ] || _NVM_REST="$_NVM_REST:$_NVM_D"
  done
  export PATH="$_NVM_BIN$_NVM_REST"
fi
unset _NVM_PREFIX _NVM_SH _NVM_VER _NVM_BIN _NVM_REST _NVM_LEFT _NVM_D _NVM_CACHE _NVM_MARK

# pyenv binary on PATH — but NO global init. Per-project init via direnv.
export PYENV_ROOT="$HOME/.pyenv"
[ -d "$PYENV_ROOT/bin" ] && export PATH="$PYENV_ROOT/bin:$PATH"

# direnv export — activates project .envrc in non-interactive shells too
command -v direnv >/dev/null 2>&1 && eval "$(direnv export zsh 2>/dev/null)"
```

#### `~/.zprofile` — runs in **login** shells only

`.zshenv` already runs for every shell (including login), so it handles
Homebrew, nvm and pyenv setup. `.zprofile` is for login-only extras, plus a
`brew shellenv` block that puts Homebrew first again: on macOS, `/etc/zprofile` runs
`path_helper` after `~/.zshenv`, and in login shells (a new Terminal window)
that moves `/usr/bin` and the other system paths ahead of everything
`~/.zshenv` prepended. On Apple silicon the Homebrew installer suggests this same
line (on Intel, `/usr/local/bin` is already in `/etc/paths`; the block is harmless
there). It puts
Homebrew first, ahead of nvm's Node and pyenv's shims as well: if Homebrew has
its own `node` or `python3` (often installed as another formula's dependency),
login shells resolve those instead. When you `cd` into the repo, `.envrc` puts
the pyenv shims and nvm's Node first again. A login shell that *starts* in the
repo (an IDE terminal opened at the repo root, a restored Terminal tab) keeps the
system order, because direnv already loaded `.envrc` from `~/.zshenv`, before
`path_helper` ran, and has nothing new to apply. Don't fix that with
`direnv reload` or by `cd`-ing out and back in: both restore the PATH direnv
recorded before `/etc/zprofile`, which drops everything `path_helper` added
(every `/etc/paths.d` entry, where managed workstations add their own, and,
depending on how the terminal was launched, `/usr/sbin` and `/sbin`) and anything
`~/.zprofile` or `~/.zshrc` added. Open the terminal outside the repo and `cd`
in, which keeps every entry and only adds the shims and moves nvm's Node first,
or use `python` (which
already resolves to the shim) or `pyenv exec python3`. Don't
keep a Homebrew `node` (see the installation guide's Step 3); for `python3`, see
[`python3` resolves to `/usr/bin/python3`](#python3-resolves-to-usrbinpython3-instead-of-pyenv-shim).

```sh
# Put Homebrew ahead of the system paths again after /etc/zprofile's path_helper.
if [ -x /opt/homebrew/bin/brew ]; then
  eval "$(/opt/homebrew/bin/brew shellenv)"
elif [ -x /usr/local/bin/brew ]; then
  eval "$(/usr/local/bin/brew shellenv)"
fi

# Login-only PATH additions (nvm and pyenv live in .zshenv).
export PATH="$PATH:$HOME/Library/Application Support/JetBrains/Toolbox/scripts"
```

#### `~/.zshrc` — runs in **interactive** shells only

```sh
# direnv hook: auto-reload .envrc on cd between dirs
command -v direnv >/dev/null 2>&1 && eval "$(direnv hook zsh)"

# nvm completions (interactive nicety)
_NVM_PREFIX="$(brew --prefix nvm 2>/dev/null || true)"
[ -n "$_NVM_PREFIX" ] && [ -s "$_NVM_PREFIX/etc/bash_completion.d/nvm" ] && \
  . "$_NVM_PREFIX/etc/bash_completion.d/nvm"
unset _NVM_PREFIX

# Your own interactive-only settings go here; exports that scripts, IDEs and
# Claude Code need belong in ~/.zshenv. Tool-managed blocks (see above) stay
# as the tool wrote them, before or after this.
```

### Why this layout

- **`~/.zshenv` runs for everything** — including Claude Code's Bash tool,
  IDE-spawned shells, and cron. Putting toolchain PATH here means `sf`,
  `node`, `cci`, etc. are available even in non-interactive contexts.
- **No global `pyenv init`** — that's the historical source of stale
  `.pyenv-shim` lock files when multiple shells start concurrently. direnv
  handles pyenv per-project, only where needed.
- **direnv is sourced from both `.zshenv` and `.zshrc`.**
  - `.zshenv` runs `direnv export zsh` — activates `.envrc` on shell startup
    (the only path non-interactive shells get).
  - `.zshrc` adds `direnv hook zsh` — adds a `precmd` for interactive
    auto-reload when you `cd` between projects.

---

## 3. Per-project activation (direnv `.envrc`)

Each project owns its `.envrc`. Commit it to git so teammates get the same
pins. For **rlm-base-dev** it lives at the repo root:

```sh
# .envrc

# Python via pyenv — major.minor line, auto-resolve latest patch: the newest plain
# 3.13.N in pyenv's versions dir (`pyenv latest`/`pyenv root` cost ~0.25s a shell)
if command -v pyenv >/dev/null 2>&1; then
  _PY_LINE=3.13 _PY_ROOT="${PYENV_ROOT:-$HOME/.pyenv}" _PY_RESOLVED="" _PY_BEST=-1
  for _PY_BIN in "$_PY_ROOT"/versions/"$_PY_LINE".*/bin/python3; do
    _PY_N="${_PY_BIN%/bin/python3}" && _PY_N="${_PY_N##*/"$_PY_LINE".}"
    case "$_PY_N" in ''|*[!0-9]*) continue ;; esac
    if [ -x "$_PY_BIN" ] && [ "$_PY_N" -gt "$_PY_BEST" ]; then
      _PY_BEST="$_PY_N" _PY_RESOLVED="$_PY_LINE.$_PY_N"
    fi
  done
  if [ -n "$_PY_RESOLVED" ]; then
    export PYENV_VERSION="$_PY_RESOLVED"
    PATH_add "$_PY_ROOT/shims"
  else
    echo ".envrc: no Python $_PY_LINE.x installed via pyenv. Run scripts/bash/update-toolchain.sh or 'pyenv install \$(pyenv latest -k $_PY_LINE)' to install the latest patch." >&2
  fi
  unset _PY_LINE _PY_ROOT _PY_RESOLVED _PY_BEST _PY_BIN _PY_N
fi

# Python bytecode cache — one ignored folder at the checkout's root, unless a
# PYTHONPYCACHEPREFIX is already set (direnv runs this file from that root)
export PYTHONPYCACHEPREFIX="${PYTHONPYCACHEPREFIX-$PWD/.pycache}"

# Node via nvm — the major line pinned in .nvmrc. Its newest installed patch, the
# one a bare `nvm use` would pick, is found by listing $NVM_DIR/versions/node
# (loading nvm and `nvm use` cost ~0.5s a shell). It goes first on PATH and the
# other nvm Node dirs leave PATH (package bin dirs under a version stay), which is
# stricter than `nvm use`. A .nvmrc that isn't a bare major goes to `nvm use`.
# nvm.sh is found as update-toolchain.sh step 3 finds it: Homebrew's first
# (brew --prefix nvm resolves to /opt/homebrew/opt/nvm on Apple Silicon or
# /usr/local/opt/nvm on Intel), else nvm's own installer's in $NVM_DIR, or
# $XDG_CONFIG_HOME/nvm when that was set at install time.
export NVM_DIR="${NVM_DIR:-$HOME/.nvm}"
_NVM_SH=""
_NVM_PREFIX="$(brew --prefix nvm 2>/dev/null || true)"
if [ -n "$_NVM_PREFIX" ] && [ -s "$_NVM_PREFIX/nvm.sh" ]; then
  _NVM_SH="$_NVM_PREFIX/nvm.sh"
elif [ -s "$NVM_DIR/nvm.sh" ]; then
  _NVM_SH="$NVM_DIR/nvm.sh"
elif [ -n "${XDG_CONFIG_HOME:-}" ] && [ -s "$XDG_CONFIG_HOME/nvm/nvm.sh" ]; then
  export NVM_DIR="$XDG_CONFIG_HOME/nvm"
  _NVM_SH="$NVM_DIR/nvm.sh"
fi
if [ -n "$_NVM_SH" ]; then
  _NODE_RC=""
  [ -r .nvmrc ] && { read -r _NODE_RC < .nvmrc || true; }
  _NODE_LINE="${_NODE_RC%%[[:space:]]*}" && _NODE_LINE="${_NODE_LINE#v}"
  case "$_NODE_LINE" in ''|*[!0-9]*) _NODE_LINE="" ;; esac
  # No fallback to nvm's `default`: that can be an older line, and selecting it silently
  # hides the problem. Say so instead; validate_setup also fails a lower major.
  _NODE_MISSING=".envrc: Node $_NODE_RC (from .nvmrc) isn't installed. Run 'nvm install' here, or scripts/bash/update-toolchain.sh."
  if [ -n "$_NODE_LINE" ]; then
    _NODE_BIN="" _NODE_MI=-1 _NODE_PA=-1
    for _NODE_D in "$NVM_DIR"/versions/node/v"$_NODE_LINE".*/bin; do
      # Only a release's vMAJOR.MINOR.PATCH name counts, not a prerelease's.
      _NODE_V="${_NODE_D%/bin}" && _NODE_V="${_NODE_V##*/v"$_NODE_LINE".}"
      case "$_NODE_V" in [0-9]*.[0-9]*) ;; *) continue ;; esac
      case "$_NODE_V" in *[!0-9.]*|*.*.*) continue ;; esac
      [ -x "$_NODE_D/node" ] || continue
      _NODE_M="${_NODE_V%.*}" _NODE_P="${_NODE_V#*.}"
      if [ "$_NODE_M" -gt "$_NODE_MI" ] || { [ "$_NODE_M" -eq "$_NODE_MI" ] && [ "$_NODE_P" -gt "$_NODE_PA" ]; }; then
        _NODE_BIN="$_NODE_D" _NODE_MI="$_NODE_M" _NODE_PA="$_NODE_P"
      fi
    done
    if [ -n "$_NODE_BIN" ]; then
      # The rest of PATH, empty entries included, keeps its order.
      _NODE_REST="" _NODE_LEFT="$PATH:"
      while [ -n "$_NODE_LEFT" ]; do
        _NODE_D="${_NODE_LEFT%%:*}" _NODE_LEFT="${_NODE_LEFT#*:}"
        case "$_NODE_D" in
          "$NVM_DIR"/versions/node/*/*/bin) _NODE_REST="$_NODE_REST:$_NODE_D" ;;
          "$NVM_DIR"/versions/node/*/bin) ;;
          *) _NODE_REST="$_NODE_REST:$_NODE_D" ;;
        esac
      done
      export PATH="$_NODE_BIN$_NODE_REST" NVM_BIN="$_NODE_BIN" NVM_INC="${_NODE_BIN%/bin}/include/node"
    else
      echo "$_NODE_MISSING" >&2
    fi
  else
    . "$_NVM_SH" --no-use
    nvm use --silent >/dev/null 2>&1 || echo "$_NODE_MISSING" >&2
  fi
  unset _NODE_RC _NODE_LINE _NODE_MISSING _NODE_BIN _NODE_MI _NODE_PA _NODE_D _NODE_V _NODE_M _NODE_P _NODE_REST _NODE_LEFT
else
  echo ".envrc: nvm not found (via 'brew --prefix nvm', in \$NVM_DIR or in \$XDG_CONFIG_HOME/nvm), so .nvmrc's Node line isn't applied. Install it (docs/guides/local-installation.md, Step 3), or put Homebrew on PATH if your nvm comes from Homebrew." >&2
fi
unset _NVM_PREFIX _NVM_SH

# Per-workstation overrides: values only, read as dotenv (see below).
dotenv_if_exists .env.local
```

### First-time activation

```bash
cd path/to/rlm-base-dev
# one-time per workstation per .envrc revision
direnv allow
```

Machine-specific settings (a path that differs per workstation, such as the Chrome for
Testing overrides in [local-installation.md](local-installation.md#chrome-for-testing-managed-workstations))
go in `.env.local`, which git ignores. `.envrc` loads it as dotenv, and `./tui-cci` loads the same file for variables the shell has not already set: `KEY="value"` lines with
`$VAR` expansion, and never runs it as shell. direnv doesn't ask to approve a file loaded that
way, so it holds values only: direnv keeps a `$(cmd)` as literal text and `./tui-cci` skips
that variable, so neither runs it. Quote any value
with spaces, because one unparsable line stops the whole file from loading. `.envrc` itself is
tracked, so git overwrites local edits to it, and `direnv allow` is needed again when it changes.

The bytecode default sends Python's compiled files to `.pycache/` at the checkout's root, which git ignores;
it is a cache, so it can be deleted at any time. One run of the pre-merge gate fills about 29 MB, most of it
reused by later runs (measured 2027-01-01). To put it elsewhere, set `PYTHONPYCACHEPREFIX` in `.env.local`
(an absolute path), or `PYTHONPYCACHEPREFIX=""` there to keep the compiled files beside the source.
It does not cover a process that runs without the variable: a shell that did not load `.envrc`, a child
started with an environment of its own, or `python -E` and `-I` still write `__pycache__` folders beside the
source. The folders that are already there are left where they are.

### Verify

```bash
# → Python 3.13.x  (whatever latest installed patch is)
python --version
# → 3.13.x (set by PYENV_VERSION environment variable)
pyenv version
# → v26.x (the line pinned in .nvmrc)
node --version
# → CumulusCI 4.x
cci --version
# → @salesforce/cli/2.x
sf --version
```

### Adapting to another project

Copy `.envrc`, set `_PY_LINE` (e.g. `3.12` if the project still needs 3.12)
and the project's `.nvmrc`, add `/.pycache/` to its `.gitignore`, `direnv allow`. The system layer doesn't change.

---

## 4. Maintaining the toolchain

### Update routine

```bash
cd rlm-base-dev
scripts/bash/update-toolchain.sh
```

The script handles:

1. `brew update`, then `brew upgrade --formula` once `openssl@3` is installed and
   marked installed on request (see [OpenSSL 4 migration](#cci-breaks-after-brew-upgrade-homebrew-openssl-4-migration)).
   Casks (Git Credential Manager, Docker Desktop, Chrome) aren't upgraded: a `.pkg`
   cask needs sudo, which would stop the run. Upgrade them with `brew upgrade --cask`
2. `pyenv install --skip-existing $(pyenv latest -k 3.13)` — installs newest
   patch in the pinned major.minor line, **only if** there's a newer one —
   then stops, before touching Node, if that Python can't import `ssl`.
   It also moves `pyenv global` (`~/.pyenv/version`: what `pyenv exec`,
   `pyenv prefix` and pyenv's shims resolve to outside a project that pins its
   own; with §2's layout no shims are on PATH outside the repo, so a bare
   `python` there isn't pyenv's at all) along the line, as step 3 moves nvm's
   default Node, but only from an older 3.13 patch, and only when that old
   interpreter holds no packages of its own (`gate_python.py --carry-over` reads
   its site-packages). Packages pip-installed straight into it would disappear
   from `pyenv exec python` and the shims after a switch, so then it leaves the global where
   it is and warns, naming them: reinstall the ones you use under the new patch
   (or with pipx), then `pyenv global <new patch>`. A global set to `system`,
   another line or several versions is left alone. Virtualenvs built on the old
   patch aren't affected either way: they record its path, and break only if that
   patch is uninstalled
3. `nvm install <line> --latest-npm` with `<line>` read from `.nvmrc` (`26`;
   the script stops if `.nvmrc` doesn't hold a bare major). **The script installs
   Node and the repo's own tools (step 4's `sf`); your other npm global packages
   are listed, not moved.** `<old>`, the Node new shells get now, is resolved to an
   exact version before anything is installed: the version nvm's `default` alias
   resolves to, or without one the newest Node nvm has installed; never `system`.
   The script doesn't rely on nvm's Node being first on PATH: nvm swaps its own
   PATH entry where it stands, so a `node` ahead of it (such as a system-managed
   tool's `node` in `~/.local/bin`, which the script puts on PATH first) would
   otherwise keep running, and npm, which uses the global prefix of the Node that
   runs it, would install under that Node. So it puts `<old>`'s bin dir first
   before `nvm install`, then the new version's for the rest of the run (`sf`,
   `validate_setup`), and checks that `node` is the new version. If it isn't, or
   `nvm install` fails or leaves no Node, the run stops there, so no later step
   runs npm under it. It works the same from a repo shell and from a plain shell
   where only a system-managed `node` is on PATH; it changes no shell's PATH but
   its own. nvm comes from Homebrew (`brew --prefix nvm`) or, failing that, nvm's
   own installer (`$NVM_DIR/nvm.sh`, or `$XDG_CONFIG_HOME/nvm/nvm.sh`); `.envrc`
   finds it the same way
4. If `<old>` had the npm `sf` (`@salesforce/cli` among its globals) and the new
   Node has none, `npm install -g @salesforce/cli@latest` under the new Node, even
   when another `sf` (standalone, Homebrew) is also on PATH. Otherwise it updates
   the `sf` that runs (the first on PATH): `npm install -g @salesforce/cli@latest`
   when that is nvm's npm global (or there is none), since `sf update` refuses
   npm-based installs, or `sf update` for an installer-based `sf`. It then names
   any other `sf` on PATH, which no update reaches (see Troubleshooting → More
   than one `sf` install).
   Then nvm's `default` alias. It is kept on one **exact** version (`v26.15.1`), and
   only this script moves it. Before `nvm install` (step 3), the script pins it to
   `<old>`'s exact version (nothing changes when it already names it): a floating,
   missing or uninstalled one would resolve to the new Node the moment it exists.
   Once `sf --version` works with the new Node first on PATH (the new Node's own
   `sf` when `<old>` had the npm one; otherwise the first `sf` on PATH), `default`
   moves to the new exact version; until then it stays on `<old>`, the step fails
   saying so, and new shells keep the Node they had (on a first install, with no
   `<old>`, it stays as nvm set it). An exact `default` already on the new
   version is left as written. A floating one (`26`, `node`, `lts/*`, such as the
   `26` nvm sets on its first install) is named in the run's notices and replaced
   by the exact version; without one, the exact version is set. A `default` that
   resolves to `system`, directly or through another alias, is never written and is
   named: it means the system Node first outside nvm. It is read from the alias
   itself, so it holds even with no system Node on PATH (where `nvm version default`
   says `N/A`).
   Last, when `<old>` isn't the new version, a notice names `<old>` and lists its
   npm globals that the new one has none of by name (npm and corepack, which come
   with Node, aren't listed). No other installed version is compared. Registry packages are named
   with the `npm install -g <name>` that installs one under the new Node; linked
   ones (`npm link`) with the directory each points at and the `npm link` to run
   there under the new Node (a link to something `cd` can't enter is given its own
   path), never a registry install of a linked name; dangling links (whose target
   is gone) with the exact `rm` of that one symlink. Nothing
   is installed for you, and the listing never fails the run
5. `pipx reinstall cumulusci --python <new patch>` (if Python patch bumped, or
   CCI's venv isn't running that patch) **or** `pipx upgrade cumulusci` —
   required because patch upgrades break the venv's python symlink. (Step 6 says
   when the upgrade is skipped.) The script
   then checks the venv really runs the new patch. First, it stops pipx recording
   the repo's packages (setuptools, PyYAML and `robot/requirements.txt`) as injections
   (`pipx uninject`), which an older pipx recorded and which pipx 1.21+ can't
   upgrade or reinstall around
   ([pipx can't upgrade, reinstall or inject into CumulusCI](#pipx-cant-upgrade-reinstall-or-inject-into-cumulusci)).
   If the venv's Python is already gone while any of them are recorded, which
   neither an uninject nor a reinstall survives, it copies pipx's record of the venv
   privately to `~/pipx-backup-cumulusci-metadata-<time>.json`, removes the venv and
   installs CumulusCI afresh, naming any packages of your own that were injected into
   it. If the Python is there but won't start, or it is gone and CumulusCI came from
   another source than PyPI's `cumulusci` or with pip arguments (a fork, a private
   index), it stops and leaves the venv for you to repair or reinstall. It passes `--assume-no-preinstalls` to the reinstall when pipx offers it. A
   reinstall installs the spec pipx recorded, which keeps an install pinned to one
   version (`cumulusci==4.10.1`) on it, so the script then runs `pipx upgrade
   cumulusci`; if that fails, CumulusCI keeps working on the new patch at its old
   version and the run reports it. It also rewrites pipx's own
   scripts in `~/.local/bin` (pipx, userpath, argcomplete) for the new patch, and
   names any other pipx app still on an older 3.13 patch without changing it. It
   also names [pipx's shared venv](#pipxs-shared-venv-is-on-another-python) when
   that is on another Python, which no pipx command moves. Before
   `pyenv uninstall` of an old patch, run the toolchain audit's two checks for it
   (`skills/toolchain/references/workstation-audit.md` §2):
   `python3 scripts/ai/toolchain_audit.py --check older-patch-users --check pipx-shared-venv`
6. `pipx runpip cumulusci install "setuptools>=75.4" -r robot/requirements.txt`,
   with the venv's own pip rather than `pipx inject`: pipx 1.21+ refuses an inject
   that breaks CCI's requirements, and pins every injection it has recorded while
   it upgrades, so the script records none. The script skips `pipx upgrade`
   only when all three hold: pip reports CumulusCI as current; pipx recorded CCI's install as a
   plain `cumulusci` spec with no pip arguments; and nothing was uninjected in this run (on a
   pipx older than 1.21 an uninject removes PyYAML, which only the upgrade restores). That
   upgrade re-resolves CCI's own pins and downgrades the Robot packages even as a no-op. A run
   that skips it finds the Robot packages already at the repo's versions and prints no pip
   `ERROR` [Measured: 2026-12-24, macOS workstation, no-op run]. pip compares versions only, so
   for an install from a Git branch, a fork or an index named on the install command the script
   always runs `pipx upgrade` (an index set in pip's own configuration is not in pipx's record).
   At an unchanged version that upgrade exits 0 and keeps the installed code [Measured:
   2026-12-24, a throwaway package installed from a Git source], so take new commits from such
   a source with `pipx reinstall cumulusci`, which installs again from the recorded spec. The up-to-date check queries the index once for every package
   in CCI's venv. When pip does have
   to install them it prints `ERROR: pip's dependency resolver … incompatible` for the
   two Robot pins below, which the script replaces with one "expected" note when every conflict line in the block is
   one of those two pins; if it holds any other conflict line or a changed bound, the original ERROR block is printed unchanged. pip exits 0.
   `setuptools>=75.4`: snowfakery 4.x
   requires modern setuptools. The historical `<71` pin (older docs)
   is **incompatible**; see the [local installation guide](local-installation.md#step-7--install-cumulusci), *Note on setuptools*. Note CI
   (`.github/workflows/prepare-rlm-org.yml`) installs the same
   `setuptools>=75.4` with no upper bound, now that it pins CCI 4.11.0.
   `robot/requirements.txt`: CCI 4.11.0
   declares `selenium<4` and `robotframework-seleniumlibrary<6`, so
   `pipx upgrade cumulusci` downgrades the Robot packages, and this puts the
   repo's pins back. `validate_setup` checks a version floor for selenium only,
   so it wouldn't catch an old SeleniumLibrary.
   CCI's pin covers only its own Salesforce Robot library, which this repo
   doesn't use; the repo's suites need selenium 4, and CI's build runs CCI
   4.11.0 with these pins. So `pipx runpip cumulusci check` reporting
   `cumulusci 4.11.0 has requirement selenium<4` and
   `… robotframework-seleniumlibrary<6` is expected: leave it.
7. `sf plugins update`
8. Gate interpreter — if `<main checkout>/.venv` exists, rebuilds it with
   `python -m venv --clear` when its Python isn't the current 3.13 patch (a
   patch bump breaks its python symlink the same way as the pipx venv), or isn't
   pyenv's: its `pyvenv.cfg` `home` names another base, such as Homebrew's
   `python@3.13`, which passes a patch check only while the versions match. Before
   clearing, `gate_python.py --carry-over` lists the venv's top-level packages (the
   doc snapshot tooling, Robot requirements, editable installs, …), reading
   site-packages directly so it works when the venv's Python is already gone. They
   are reinstalled afterwards, one at a time if the batch fails, and a pin that
   won't install on the new Python is retried unpinned. Anything that still can't
   come back is named, the list is kept, and the script exits nonzero. If the
   packages can't be listed while the old Python still runs, the venv is left as it
   is (old patch or old base) rather than cleared (rerun once the cause is fixed); it
   is rebuilt anyway only when that Python is already gone. Both of those also end
   the run nonzero, as does a rebuilt venv whose `home` still isn't pyenv's. Then it
   reinstalls the gate's requirements (the full set, one `--stage` at a time: CumulusCI, then the Robot packages; stage 1 downgrades the Robot packages on an existing venv and stage 2 restores them, so a failed stage 2 is reported by number and fixed by rerunning).
   A `$RLM_GATE_PYTHON` override is probed but not managed. If the install fails,
   or `gate_python.py` still finds the gate interpreter unusable, the script exits
   nonzero after `validate_setup` (which only warns about it)
9. Build-harness TUI and browser setup venvs — `./tui-cci` creates
   `.harness/tui-venv`; this step, or `validate_setup -o auto_fix_ui true`, creates
   `.venv-ui`. `./tui-cci` and `validate_setup` don't move a working one to a new Python patch;
   this step does. In every checkout of the repository (main and each worktree) the script
   gives an existing one the gate venv's treatment: rebuilt on pyenv's current patch, its packages carried over.
   `./tui-cci` reinstalls its own requirements on its next run if any are missing.
   A venv (TUI, browser setup or gate) that is a link, or a TUI venv under a linked `.harness`,
   is named and left alone, so nothing is cleared through the link. For the default gate venv
   (no `$RLM_GATE_PYTHON`) the run then ends nonzero.
   A venv (TUI, browser setup or gate) that a process is running from, such as a `./tui-cci`
   session open in another worktree or a gate run, isn't changed at all, neither
   rebuilt nor (for the gate venv) given its `pr_gate.py` requirements. It's named,
   and the run ends nonzero: rerun once that process has exited.
   When the main checkout has no `.venv-ui`, the script creates it there, with Playwright
   and its browser, whichever checkout you start it from (389 MB, 213 MB of it the
   browser [Measured: 2026-12-30, one macOS install]). It creates none in another worktree or clone;
   a clone that keeps its Git data in a separate folder counts as its own main checkout. A checkout uses the interpreter that `RLM_SETUP_UI_PYTHON` names
   (with that set, the script creates none), then its own `.venv-ui`, then, in a linked
   worktree, the main checkout's. A fresh clone therefore needs
   `cci task run validate_setup -o auto_fix_ui true`, or the variable
   ([details](local-installation.md#playwright-for-the-browser-setup-steps)).
   The browser is inside `.venv-ui`, not in Playwright's per-user cache, so a rebuild onto a
   new Python patch loses it. The script then installs it again, with the package that the
   checkout pins, in each `.venv-ui` that it rebuilt (not when `CHROME_BINARY` is set: that
   browser is used). When that fails, the script warns, and names that environment and the
   command that tries again (it can't repair a worktree at a revision without
   `scripts/setup_ui/requirements.txt`). Step 10 then decides: the run ends nonzero when the environment that this
   checkout uses doesn't work, and not for another worktree's. "This checkout" is the one the
   script is in, wherever you start it from.
   When the main checkout has no `.venv-ui` but a `.venv-ui.old`, left by a repair that was
   stopped, the script creates nothing and names both: rename it back, or remove it. Setup requires
   `.venv-ui`, so an install that fails (a blocked download, for example), or a new
   environment whose browser doesn't start, makes the run end nonzero, with the command to
   run. An environment that is installed but doesn't
   work stays there, and the message also says how to remove it: when its browser is not
   installed, the Document Builder step warns and runs its Robot suite, and the Revenue
   Insights step warns and changes nothing; when its browser doesn't start, both stop and say
   how to repair it. If Git doesn't say which checkout
   is the main one, the script creates none and warns; step 10 fails if this checkout has none to use
10. `cci task run validate_setup` — verifies every check still passes,
   including the "Gate interpreter" warning check. It runs in the checkout the script is in,
   and [CumulusCI does not run from a linked worktree](local-installation.md#playwright-for-the-browser-setup-steps),
   so run the script from a clone

A step that fails without stopping the run (the sf update, nvm's `default` left
on the old Node because `sf` doesn't run under the new one, the Robot reinstall, `sf plugins update`, the gate interpreter, the TUI
and browser setup venvs and their carried-over packages, a venv left because it's in use,
`validate_setup` itself) is listed again at the end, and
the script exits nonzero instead of printing `Done`. That holds even when
`validate_setup` passed: it can't see every missing update. A few step-3
failures stop the run instead: `default` can't be pinned before installing,
`nvm install` fails or leaves no Node, or the selected Node fails its check. The
run ends there the same way, with the notices and failures so far, so nothing
later runs npm under a Node that wasn't verified.

A `pyenv global` left on an older patch (step 2) isn't a failure, and neither is a
pipx app or pipx's shared venv on another Python (step 5), but their warnings are
repeated just before `Done` so they aren't lost above the run's output.

**After changing step 5, or to vouch for it on a workstation,** run
`bash tests/test-update-toolchain-recovery.sh` (macOS, pyenv with a 3.13 patch, PyPI
access, about 10 minutes). It runs the script's own step 5 against real pipx in a
throwaway `PIPX_HOME` and `HOME`, leaving your CumulusCI and Pythons alone, and checks
six cases: a venv an older pipx built with the Robot packages recorded as injections, a
missing shared venv, a venv Python that won't start, and one that is gone when its record
can't be copied, when it can, and when CumulusCI was installed with pip arguments. It prints `PASS` or `FAIL` for each
and exits 1 on any failure, keeping the logs.
It ignores a `uv` on `PATH`, so every case runs on pip-backed venvs.
`tests/toolchain/test_update_toolchain_cci.py` covers the same logic offline with a stub pipx, and runs in the gate.
Steps 3 and 4 together have the same kind of offline suite, `tests/toolchain/test_update_toolchain_node.py`
(a fake nvm and stub `node`, `npm` and `sf`, with a `node` shim ahead of nvm's on PATH), also run
by the gate. So do the creation of `.venv-ui` in step 9 and the browser of a rebuilt one: `tests/toolchain/test_update_toolchain_setup_ui.py`
(the real installer in a throwaway repository, without Playwright or a browser).

**When `DEPS` in `scripts/ai/pr_gate.py` changes** (a check gains a new
package, or the CumulusCI pin moves), the gate interpreter needs the new
requirements. Rerun the script, or just the install step:

```bash
for n in 1 2; do .venv/bin/python -m pip install $(.venv/bin/python scripts/ai/pr_gate.py --requirements --all --stage $n); done
# prints the interpreter; exit 1 names what's missing
python3 scripts/ai/gate_python.py
```

### Bumping a major line

When Python 3.14 stabilizes for CCI, or the next Node major becomes LTS:

1. Python: edit `PY_LINE` at the top of `scripts/bash/update-toolchain.sh`.
   Node: edit `.nvmrc`, and in the same change the Dockerfile's `NODE_MAJOR`,
   CI's `node-version` in `prepare-rlm-org.yml`, `engines.node` in
   `package.json`, and the lines that tell people which Node to install (both
   setup guides, the toolchain and troubleshooting skills, the `validate_setup`
   hint). `tests/toolchain/test_node_line.py` fails the gate until they all agree
2. Python: edit `_PY_LINE` in `.envrc` (Node needs no `.envrc` change: it
   reads the major from `.nvmrc`)
3. Run the script. It installs the new line, reinstalls CCI under the new
   Python, rebuilds the gate interpreter `.venv` and the TUI venvs on it, and
   verifies via `validate_setup`. It doesn't move `pyenv global` to a new line:
   that's yours to change.
4. Commit the line change (`.envrc` and the script for Python; `.nvmrc` and its
   three companions for Node). A Python `.envrc` edit means every workstation
   runs `direnv allow` once.
5. Optionally `pyenv uninstall <old.line>.x` and `nvm uninstall <old-node>`.
   Before uninstalling a Python, check nothing still uses it: `pyenv global`
   must not name it ([the troubleshooting entry](#pyenv-version-313x-is-not-installed-set-by-pyenvversion)),
   and anything you pip-installed into it goes with it
   (`python3 scripts/ai/gate_python.py --carry-over "$(pyenv root)/versions/<old>"`
   lists those). Check pipx's shared venv too
   (`sed -n 's/^home *= *//p' "$(pipx environment --value PIPX_SHARED_LIBS)/pyvenv.cfg"`).
   It stays on the Python that first ran pipx, and the script's CCI reinstall
   doesn't move it. If it's on the old line, uninstalling that Python leaves every
   pipx venv without pip, so move it first, by the *Another line* route in
   [pipx's shared venv is on another Python](#pipxs-shared-venv-is-on-another-python).

---

## 5. Replicating on a new workstation

For a clean macOS workstation, in order:

1. **System bootstrap** — follow the [local installation guide](local-installation.md#macos-environment-setup-homebrew--pyenv--nvm), *macOS Environment Setup*,
   Steps 1–11. That installs Homebrew, git, gh, GCM, nvm + Node 26 (the line pinned in `.nvmrc`),
   pyenv + Python 3.13.x, the gate interpreter `.venv` (Step 6), pipx,
   CumulusCI, sf CLI, and SFDMU.
2. **Add direnv** — `brew install direnv`.
3. **Restructure shell configs** — merge the templates in §2 into `~/.zshenv`,
   `~/.zprofile` and `~/.zshrc`. Don't replace the files wholesale.
   1. Save backups first (`cp ~/.zshenv ~/.zshenv.bak.$(date +%Y%m%d)` etc.;
      skip a file that doesn't exist yet — `~/.zprofile` often doesn't on Intel).
   2. Remove what an earlier Step 3 and an earlier Step 4 of the installation
      guide appended (the current Steps 3 and 4 copy the §2 blocks instead; keep
      those); the §2 templates replace all of it:
      - in both `~/.zshenv` and `~/.zshrc`, the `NVM_DIR` and `PYENV_ROOT` exports, the pyenv `PATH`
        line and `eval "$(pyenv init -)"` (the plain `export NVM_DIR="$HOME/.nvm"`,
        not the NVM block's `${NVM_DIR:-$HOME/.nvm}` one, and the
        `[[ -d $PYENV_ROOT/bin ]] && …` line, not the pyenv block's
        `[ -d "$PYENV_ROOT/bin" ] && …` one; keep that block's own
        `PYENV_ROOT` export, under its `# pyenv binary on PATH` comment);
      - in `~/.zshrc`, the one-line `nvm.sh` source, and the nvm
        `bash_completion` line (or keep that in place of the template's
        equivalent);
      - in `~/.zshenv`, the whole `# Bootstrap Homebrew in non-interactive
        shells` section: the `if ! command -v brew …` block and the
        `if command -v brew …` block after it that sets `NVM_PREFIX` and
        sources `nvm.sh`, through its closing `fi`.

      The ``# Created by `pipx` on <date>`` comment and the PATH line after it,
      which `pipx ensurepath` (Step 7) appends to `~/.zshrc` and/or `~/.zprofile`,
      are redundant with the `~/.zshenv` template; remove them or leave them. If you
      added the `brew shellenv` line the Homebrew installer suggests to
      `~/.zprofile`, keep it in place of the §2 `~/.zprofile` template's
      `brew shellenv` block (same effect; the template explains why it's
      needed). Without one, sub-step 3 adds the template block. Neither is a
      tool-managed block.
   3. Add the §2 template lines, and keep everything else, especially any
      **tool-managed block** (see §2), unchanged. Keep the template's order:
      in `~/.zshenv`, no directory that can hold a `node` (Homebrew's bin,
      `~/.local/bin`) is prepended after the NVM block, or that `node` wins
      over nvm's. The current Steps 3 and 4 already
      added the `~/.zshenv` Homebrew, NVM and pyenv blocks and the `~/.zshrc` nvm
      completion lines; don't add a second copy, put the pipx line between
      the Homebrew and NVM blocks, and the direnv line after the pyenv block.
   4. Check with `diff ~/.zshrc ~/.zshrc.bak.<date>` (and the other two): only
      toolchain lines should differ (a file you just created has no backup to
      diff against).
4. **Clone and activate** —
   ```bash
   gh repo clone bgaldino/rlm-base-dev
   cd rlm-base-dev
   direnv allow
   # Gate interpreter (skip if you already created it in Step 6 of the installation guide)
   "$(pyenv prefix "$(pyenv latest 3.13)")/bin/python3" -m venv .venv
   for n in 1 2; do .venv/bin/python -m pip install $(.venv/bin/python scripts/ai/pr_gate.py --requirements --all --stage $n); done
   cci task run validate_setup -o auto_fix_ui true  # also creates .venv-ui (Playwright), which it requires
   ```
5. **Restart your terminal app** (and Claude Code, IDEs) so they regenerate
   any cached shell snapshot from the new configs. Open the new window outside
   the repo, then `cd` in: a restored tab that reopens in the repo starts with
   the system PATH order (see §2, `~/.zprofile`).
6. **Chrome for Testing (managed workstations only).** If stock Chrome
   crashes on Salesforce Setup pages on this machine, install Chrome for Testing 157.0.8103.78 and
   put `CHROME_BINARY` and `CHROMEDRIVER_PATH` in `.env.local` at the repo root
   (gitignored; `.envrc` and `./tui-cci` both load it), per
   [local-installation.md](local-installation.md#chrome-for-testing-managed-workstations).
   Don't put them in `.envrc` or your shell profile: `.envrc` is tracked, and
   `.env.local` keeps per-machine paths with the checkout they belong to. Open
   a new terminal outside the repo and `cd` in (direnv exports `.env.local` on
   entering the repo), then rerun `cci task run validate_setup`; it reports the
   overrides as
   `(from CHROME_BINARY)` and `(from CHROMEDRIVER_PATH)`.

---

## 6. Troubleshooting

### `pyenv: cannot rehash: couldn't acquire lock`
Stale shim lock from a previous interrupted rehash. Usually caused by
duplicated `eval "$(pyenv init -)"` in shell configs.

```bash
pkill -9 -f pyenv-rehash
rm -f ~/.pyenv/shims/.pyenv-shim
```

Prevented by the layout above (no global `pyenv init`).

### `cci` not found in Claude Code Bash tool
Claude Code captures a shell snapshot at startup. If it was launched from
Spotlight/Dock (minimal PATH), the snapshot misses your shell config. Fix:
launch Claude Code from a terminal, **or** restart Claude Code after
fixing `~/.zshenv`.

### `pyenv: version '3.13.x' is not installed (set by ~/.pyenv/version)`
Outside a project that pins its own, `pyenv exec`, `pyenv prefix` (as in the
installation guide's Step 7) and any pyenv shim fail like this when `pyenv global`
names a patch that was uninstalled. With §2's layout a bare `python` outside the
repo isn't pyenv's, so it doesn't show this error; a shell that still runs a
global `pyenv init` does. `update-toolchain.sh` repairs it on
its next run (it moves a global naming a missing 3.13 patch to the current one);
by hand:

```bash
pyenv global "$(pyenv latest 3.13)"
```

To avoid it, check `pyenv global` before `pyenv uninstall`. The script moves the
global along the 3.13 line on its own only when the old interpreter holds no
packages of its own, and otherwise warns and names them
([§4, update routine step 2](#update-routine)).

### `This project requires CumulusCI version 4.10.1 or later`, and upgrading doesn't help
CumulusCI 4.10.0 and later declare `Requires-Python: >=3.11,<3.14`. 4.11.0, the newest
release, still does. The cap shipped with 4.10.0
([CumulusCI PR 3966](https://github.com/SFDO-Tooling/CumulusCI/pull/3966)); the reason is in
[PR 3934](https://github.com/SFDO-Tooling/CumulusCI/pull/3934), closed after its change was
folded into that release: CumulusCI uses Pydantic's v1 layer, which doesn't support Python
3.14. On Python 3.14 or
later, pip skips those releases and installs **CumulusCI 4.9.0**, the last one without the
cap, so the install itself succeeds. In this repo every `cci` command then stops on
`minimum_cumulusci_version` in `cumulusci.yml` with the message above. The upgrade it
suggests (`pipx upgrade cumulusci` for a pipx install, `pip install --upgrade cumulusci`
otherwise) stays on 4.9.0, and
`validate_setup` can't run either: CumulusCI checks the project's minimum before it loads a
task.

Check which Python CumulusCI's venv runs. Run it from outside the repo, because inside it
`cci version` stops on the same check:

```bash
(cd ~ && cci version)
```

If the `Python version` line names 3.14 or later, rebuild CumulusCI on the 3.13 line as in
[`pipx` venv broken after Python patch bump](#pipx-venv-broken-after-python-patch-bump). A
venv lands on 3.14 or later when pipx builds it on its own default Python (the one running
pipx, such as Homebrew's, or `PIPX_DEFAULT_PYTHON`) instead of `--python "$(pyenv
prefix)/bin/python3"`. The repo moves off the 3.13 line only once a CumulusCI release lifts
the cap.

### `pipx` venv broken after Python patch bump
The CCI venv's python is a symlink to a specific pyenv patch dir
(`~/.pyenv/versions/<old-patch>/bin/python3`). Installing a newer patch
doesn't replace the old one, but if you uninstall the old patch the venv
dies. A venv rebuilt in place (its `pyvenv.cfg` names the new patch while
`bin/python3.13` still links to the old one) fails instead with
`ImportError: dlopen(…/lib-dynload/….so …): symbol not found in flat namespace`.
That's what `pipx install --force --python` leaves on pipx 1.17, which ignores
`--python` when `--force` is passed. The update script handles this; manually:

```bash
# Refresh pipx under the new patch (in case pipx's own shebang was tied
# to the old patch), then reinstall CCI under it.
"$(pyenv prefix "$(pyenv latest 3.13)")/bin/python3" -m pip install --user --upgrade pipx
pipx reinstall cumulusci --python "$(pyenv prefix "$(pyenv latest 3.13)")/bin/python3"
# A reinstall keeps a pinned spec (cumulusci==4.10.1); the upgrade moves it
pipx upgrade cumulusci
pipx runpip cumulusci install "setuptools>=75.4" -r robot/requirements.txt
# The Python version line must name the new patch
cci version
```

If the reinstall stops with `this record has no preinstall history` or
`ResolutionImpossible`, see
[pipx can't upgrade, reinstall or inject into CumulusCI](#pipx-cant-upgrade-reinstall-or-inject-into-cumulusci).

### pipx can't upgrade, reinstall or inject into CumulusCI
On pipx 1.21 or later (`pipx --version`), any of:

- `pipx upgrade cumulusci` walks back through old releases
  (`Downloading cumulusci-4.7.0…`, `3.93.0`, …) and fails, often building an old
  PyYAML from source (`AttributeError: 'build_ext' object has no attribute 'cython_sources'`);
- `pipx inject cumulusci …` fails with `Cannot restore cumulusci: it requires
  robotframework-seleniumlibrary<6, but robotframework-seleniumlibrary has version 6.9.0`
  (or `selenium<4`);
- `pipx reinstall cumulusci` fails with `ResolutionImpossible`, or with
  `this record has no preinstall history`.

CumulusCI 4.11.0 declares `selenium<4` and `robotframework-seleniumlibrary<6`, and the
repo's suites need selenium 4 and SeleniumLibrary 6 (`robot/requirements.txt`). Older
pipx let `pipx inject` install those and recorded them as injections. pipx 1.21 pins
every recorded injection while it upgrades or reinstalls, and refuses an inject while
an installed package breaks CumulusCI's requirements, so nothing resolves. A failed
reinstall is rolled back to the venv as it was: `cci` keeps working (unless its Python
is gone, below), but can't be upgraded or moved.

The fix is to install the repo's packages (setuptools and the Robot pins) with the
venv's own pip, which pipx doesn't record. `scripts/bash/update-toolchain.sh` does this on its next run. By hand, from the
main checkout:

```bash
# Uninject only the names listed under cumulusci's "injected_packages" in
# `pipx list --json`: pipx exits 1 for a name it didn't record. It keeps
# installed the ones CumulusCI itself requires. Add PyYAML if it's listed:
# older gate scripts here said to inject it.
pipx uninject cumulusci robotframework robotframework-seleniumlibrary selenium setuptools urllib3 webdriver-manager
pipx upgrade cumulusci
# pip warns that cumulusci requires selenium<4 and SeleniumLibrary<6: expected
pipx runpip cumulusci install "setuptools>=75.4" -r robot/requirements.txt
cci version
```

If you came here from a failed `pipx reinstall` (a Python patch bump), run that
reinstall again now, then `pipx upgrade cumulusci` and the `runpip` line, and check that
`cci version` names the new patch.

If `pipx uninject` fails, check whether the venv's Python still runs:
`"$(pipx environment --value PIPX_LOCAL_VENVS)/cumulusci/bin/python" -c pass`. pipx's
`cannot trust the Python interpreter` covers both a missing interpreter and one whose
path has the wrong owner or mode (`It belongs to user ID …`); fix the ownership in the
second case. If it fails any other way, the interpreter is there but won't start
(`dyld: Library not loaded`, for one): repair it rather than removing the venv, and the
update script stops here too. For a pyenv build, `readlink -f` on that path names the
patch, and `pyenv install --force <patch>` rebuilds it. When that command reports that
there is no such file or directory, the venv's Python is gone (its patch was
uninstalled), and a reinstall fails too, because it replays the recorded Robot pins.
Note anything of your own the venv's record lists under `injected_packages` (the script
names these too), and keep a copy of the record: the uninstall below deletes it, with
the versions, extras and sources of what you injected. Read the record itself: `pipx
list` leaves out a venv whose Python is gone.

```bash
rec="$(pipx environment --value PIPX_LOCAL_VENVS)/cumulusci/pipx_metadata.json"
python3 -c 'import json,sys; print(*json.load(open(sys.argv[1]))["injected_packages"])' "$rec"
# Private: its pip arguments can name a package index with credentials.
(umask 077 && cp "$rec" ~/pipx-backup-cumulusci-metadata.json)
```

Then install afresh:

```bash
pipx uninstall cumulusci
pipx install cumulusci --python "$(pyenv prefix "$(pyenv latest 3.13)")/bin/python3"
pipx runpip cumulusci install "setuptools>=75.4" -r robot/requirements.txt
cci version
```

That installs CumulusCI from PyPI. If the copied record's `main_package` names another
source or pip arguments (a fork, a private index), install from those instead: put its
`package_or_url` in place of `cumulusci`, and pass its `pip_args` with `--pip-args`.
The update script stops at this point for such an install rather than replace it.

Add a package of your own to CumulusCI's venv with `pipx runpip cumulusci install
<package>` too: once the Robot pins are installed, pipx 1.21 refuses every `pipx inject`
into it. pipx doesn't record what `runpip` installs, so a reinstall (which the update
script runs after every Python patch bump) drops it: install it again afterwards. The
script puts back only the repo's own packages. `runpip` doesn't put a package's commands
on your PATH, as `pipx inject --include-apps` did: link each one you use, for example
`ln -s "$(pipx environment --value PIPX_LOCAL_VENVS)/cumulusci/bin/playwright"
"$(pipx environment --value PIPX_BIN_DIR)/"`. The record lists them under that
package's `apps` where `include_apps` is true, and under `app_paths_of_dependencies`, keyed
by dependency: all of them where `include_dependencies` is true, or the ones
`include_resources_from` names.

`no preinstall history` means an older pipx made the venv. If you never installed
CumulusCI with `--preinstall` (no guide here does), add `--assume-no-preinstalls` to
`pipx reinstall`; pipx then records the history, so later reinstalls don't need it.
A reinstall installs the spec pipx recorded: if CumulusCI was installed pinned to one
version (`cumulusci==…`), run `pipx upgrade cumulusci` afterwards to move it.

### A pipx app or a script in `~/.local/bin` is on an older 3.13 patch
The toolchain audit's `older-patch-users` check
(`python3 scripts/ai/toolchain_audit.py --check older-patch-users`) lists each pipx
app and each script in `~/.local/bin` that runs on a 3.13 patch older than the
latest installed one. Each keeps working until that patch is uninstalled, then
breaks. `update-toolchain.sh` moves CCI and rewrites pipx's own scripts (pipx,
userpath, argcomplete); any other pipx app it names without changing it. Move each
one listed before you uninstall the old patch, then re-run the check: it must print
nothing.

```bash
cur="$(pyenv latest 3.13)"
# A pipx app: rebuild its venv on the current patch (pipx keeps injected packages).
# For cumulusci, use "pipx venv broken after Python patch bump" above instead.
# On pipx 1.21+, add --assume-no-preinstalls if it says "no preinstall history".
pipx reinstall <app> --python "$(pyenv prefix "$cur")/bin/python3"
# Any other script in ~/.local/bin: reinstall the package that owns it with the
# current patch's pip, which rewrites its shebang. --no-deps leaves its dependencies alone.
"$(pyenv prefix "$cur")/bin/python3" -m pip install --user --force-reinstall --no-deps <package>
```

### pipx's shared venv is on another Python
pipx's shared venv (`pipx environment --value PIPX_SHARED_LIBS`, usually
`~/.local/pipx/shared`) holds the pip that every pipx venv, CCI's included, uses for
installs, injects and upgrades. Each venv reaches it through a `pipx_shared.pth` file
that names the shared venv's `lib/pythonX.Y/site-packages`. pipx builds the shared
venv on whichever Python first ran pipx, and rebuilds it only once that Python is
gone. A patch bump, `pipx reinstall`, `update-toolchain.sh` and `pipx upgrade-shared`
(which only upgrades pip in place and has no `--python`) all leave it where it is. So
it can still be on a patch or a line you are about to uninstall, even when every venv
already runs the current patch. `update-toolchain.sh` names it at the end of a run,
and so does the toolchain audit's `pipx-shared-venv` check
(`python3 scripts/ai/toolchain_audit.py --check pipx-shared-venv`). To look by hand:

```bash
s="$(pipx environment --value PIPX_SHARED_LIBS)"
sed -n 's/^home *= *//p' "$s/pyvenv.cfg"; ls "$s/lib"
grep -H '' "$(pipx environment --value PIPX_LOCAL_VENVS)"/*/lib/python*/site-packages/pipx_shared.pth
```

The first line is the shared venv's Python, the second its `pythonX.Y`, and the rest
says where each app's pip comes from. An app on 3.13 whose `.pth` names another
`lib` still works, because pip is pure Python, but it loses pip once the shared venv
is rebuilt. A `.pth` naming a directory that's gone means `pipx inject` and
`pipx upgrade` already fail for that app. An app you keep on another line on purpose
always loads pip from another `lib`; that's expected.

pipx rebuilds the shared venv on `PIPX_DEFAULT_PYTHON` when that is set, and on the
Python running pipx otherwise, so the commands below unset it. (`printenv
PIPX_DEFAULT_PYTHON` shows whether it is set; `pipx environment` always prints an
interpreter for it, the fallback when it isn't.) Pick the route by where the shared venv is:

- **An older 3.13 patch under pyenv** (`lib` is `python3.13`) that nothing else needs
  (§4, [Bumping a major line](#bumping-a-major-line), step 5): uninstall that patch,
  then run `env -u PIPX_DEFAULT_PYTHON "$(pyenv prefix "$(pyenv latest 3.13)")/bin/python3" -m pipx upgrade-shared`.
  pipx treats a shared venv whose Python is missing as invalid, prints `creating shared
  libraries...` and rebuilds it on the interpreter running pipx. The `.pth` files stay
  valid, because the path still ends in `python3.13`.
- **Already on the current patch, with some `.pth` naming a directory that's gone**
  (it was rebuilt after its old line was uninstalled): reinstall just those apps,
  `pipx reinstall <app> --python "$(pyenv prefix "$(pyenv latest 3.13)")/bin/python3"`
  (on pipx 1.21+, with `--assume-no-preinstalls` if it says `no preinstall history`).
  For `cumulusci`, re-run the `runpip` line in the block below afterwards, and on pipx 1.21+ see [pipx can't upgrade, reinstall or inject into CumulusCI](#pipx-cant-upgrade-reinstall-or-inject-into-cumulusci) if the reinstall fails.
- **Another line** (`lib` isn't `python3.13`), a Python outside pyenv (a pipx first run
  from Homebrew's Python), or an old Python that must stay: a rebuild alone would leave
  every venv's `.pth` on the old `lib/pythonX.Y`, so they'd lose pip. Reinstall every
  pipx venv instead. Note first which apps you keep on another Python
  (`pipx list` names the Python each one was installed with): `reinstall-all` moves them
  all to 3.13. On pipx 1.21+, do two things first, because the block can't simply be
  rerun once it has moved the shared venv aside. If cumulusci's `injected_packages` lists
  setuptools, PyYAML or any `robot/requirements.txt` name, run the fix in
  [pipx can't upgrade, reinstall or inject into CumulusCI](#pipx-cant-upgrade-reinstall-or-inject-into-cumulusci).
  Read them from its `pipx_metadata.json` with the one-liner there: `pipx list --json`
  leaves out a venv whose Python is gone.
  And if any app was installed by an older pipx and never with `--preinstall`, add
  `--assume-no-preinstalls` to the `reinstall-all` line, or it stops on
  `no preinstall history`. From the main checkout:

  ```bash
  PY="$(pyenv prefix "$(pyenv latest 3.13)")/bin/python3"
  ph="$(pipx environment --value PIPX_HOME)"; s="$(pipx environment --value PIPX_SHARED_LIBS)"
  bk="$HOME/pipx-backup-$(date +%Y%m%d-%H%M%S)"
  for v in "$ph"/venvs/*/; do "$v/bin/python" -c 'import importlib.metadata as m; print("\n".join(sorted(f"{d.name}=={d.version}" for d in m.distributions())))' > "$bk-$(basename "$v").before"; done
  [ ! -e "$bk" ] && cp -a "$ph" "$bk" && mv "$s" "$bk-shared-old" && env -u PIPX_DEFAULT_PYTHON "$PY" -m pipx reinstall-all --python "$PY"
  "$PY" -m pipx runpip cumulusci install "setuptools>=75.4" -r robot/requirements.txt
  ```

  The backup, the move and the reinstall are chained, so a failed copy stops before
  anything changes. Moving `shared` aside makes pipx recreate it on `$PY`. Then rerun
  the checks above, and diff each venv's package list against its `$bk-<app>.before`
  file. `reinstall-all` re-resolves unpinned packages, so expect a few patch bumps, not
  missing packages. `cci version` must name the current patch. Put an app you keep on
  another Python back with `pipx reinstall <app> --python <its Python>`. If it can't be
  installed on 3.13, `reinstall-all` reports it failed. pipx 1.21+ restores it as it
  was (`Reinstall failed; restored <app>`): it still runs, but with the shared venv moved
  aside it has no pip, so `pipx upgrade`, `inject` and `runpip` fail for it until you
  reinstall it on its own Python. On older pipx it
  is no longer installed (a reinstall uninstalls first): `pipx install <package> --python <its Python>`, then
  `pipx inject` the packages listed under `injected_packages` in
  `"$bk"/venvs/<app>/pipx_metadata.json` (for `cumulusci`, the Robot packages go back
  with `pipx runpip cumulusci install -r robot/requirements.txt` instead). To roll everything back,
  `rm -rf "$ph"`, then `mv "$bk" "$ph"`, and `rm -rf "$s" && mv "$bk-shared-old" "$s"` if
  the shared venv lives outside `$ph`.

Don't delete the shared venv outright: the first two routes need no deletion, and the
third keeps it and a full backup. `pipx run` caches can sit on an old Python too. They
live in `pipx environment --value PIPX_VENV_CACHEDIR`, and some setups use
`~/.local/pipx/.cache` instead. They are disposable, and pipx expires them itself;
pipx has no command to clear them.

### `cci` breaks after `brew upgrade` (Homebrew OpenSSL 4 migration)
Symptom — after `brew upgrade` (or `scripts/bash/update-toolchain.sh`, which
runs it), every `cci` command dies at startup:

```
ImportError: dlopen(.../lib-dynload/_ssl.cpython-313-darwin.so, 0x0002):
Library not loaded: /opt/homebrew/opt/openssl@3/lib/libssl.3.dylib
```

Cause — Homebrew is migrating formulae to OpenSSL 4
([Homebrew/homebrew-core#278366](https://github.com/Homebrew/homebrew-core/issues/278366)).
`openssl@4` is now the default `openssl`, `openssl@3` is keg-only, and the
`pyenv` formula depends on `openssl@4`. A pyenv Python 3.13 built earlier
still links `/opt/homebrew/opt/openssl@3`, but Homebrew doesn't know that,
so once nothing it tracks needs `openssl@3`, `brew upgrade`'s automatic
cleanup/autoremove deletes it. CumulusCI imports `ssl` at startup, so `cci`
breaks before any task runs. (`validate_setup` can't detect it for the
same reason.)

Fix — reinstall it explicitly:

```bash
brew install openssl@3
brew tab --installed-on-request openssl@3
```

The second line marks `openssl@3` *installed on request* even when it was
already present as a dependency, so autoremove keeps it from then on.
`scripts/bash/update-toolchain.sh` runs both before `brew upgrade`. If the
target Python still can't import `ssl` after that, the script stops with
Python's own error and a `pyenv install --force <version>` hint: with
`openssl@3` present, that Python was built against another OpenSSL or its
install is broken. Confirm with
`brew info openssl@3` (shows `Installed (on request)`) and `cci version`.

Why not rebuild on OpenSSL 4 — the toolchain can't move yet. CumulusCI 4.11.0
requires Python `<3.14`, and CPython 3.13 does not support OpenSSL 4 (support
landed in 3.14.6+ and 3.15). Keep `openssl@3` installed until the Python line
moves past 3.13 (see [Bumping a major line](#bumping-a-major-line)). The
Docker image (`python:3.13-slim-bookworm`) uses Debian's OpenSSL and is
unaffected.

### `pr_gate.py` reports `MISSING-DEP`, or `validate_setup` warns "Gate interpreter"
The gate interpreter (`<main checkout>/.venv`, see §2) is missing, is on the
wrong Python, or lacks a package that `pr_gate.py`'s `DEPS` now lists. A common
case: the venv predates a new dependency (CumulusCI was added for the
`doc_build_steps` check, so any `.md` change hits it). `gate_python.py` names
the problem:

```bash
python3 scripts/ai/gate_python.py
```

From the main checkout root, install what's missing, or rebuild the venv if its
Python is wrong or its symlink is broken:

```bash
for n in 1 2; do .venv/bin/python -m pip install $(.venv/bin/python scripts/ai/pr_gate.py --requirements --all --stage $n); done
```

```bash
# works with its python broken
python3 scripts/ai/gate_python.py --carry-over .venv > /tmp/gate-venv-packages.txt
"$(pyenv prefix "$(pyenv latest 3.13)")/bin/python3" -m venv --clear .venv
.venv/bin/python -m pip install -r /tmp/gate-venv-packages.txt
```

`--clear` empties the whole venv, so the `--carry-over` list (its top-level
packages, pinned, plus editable and VCS installs) is how anything else you
installed there comes back. After a rebuild, run the install command again.
`scripts/bash/update-toolchain.sh` does all of this, and installs package by
package when the list won't install in one go.

### `python3` resolves to `/usr/bin/python3` instead of pyenv shim
Cause — outside the repo this is by design: there's no global `pyenv init`, so
no pyenv shim is on PATH. Inside the repo it happens in a login shell that
*started* there: direnv added the shims from `~/.zshenv`, then macOS
`path_helper` (run from `/etc/zprofile`) moved `/usr/bin` ahead of them, and the
`brew shellenv` block in `~/.zprofile` put Homebrew first, so a Homebrew
`python3` (`/opt/homebrew/bin/python3`) can win the same way (see §2,
`~/.zprofile`). So can the python.org installer's, in two ways: a
`/Library/Frameworks/Python.framework/Versions/3.x/bin` PATH line in
`~/.zprofile`, outside any tool-managed block, and a `/usr/local/bin/python3`
symlink, which `path_helper` also puts ahead of the shims. Remove the PATH line if
nothing else needs that Python. python.org ships no uninstaller, and deleting the
framework leaves the symlinks dangling (still ahead of the shims): run
`ls -l /usr/local/bin/python3*` and delete only the links that point into
`/Library/Frameworks/Python.framework` (on Intel Macs `/usr/local/bin` is also
Homebrew's). Open a terminal outside the repo and `cd` in instead; don't use
`direnv reload` or `cd` out and back in here, for the reason in §2 (`~/.zprofile`): it drops system and
managed PATH entries. Cosmetic — `python` (no `3`) resolves correctly because the system doesn't
ship one. CCI invokes `python`, so this won't break anything. If you need
the pyenv `python3` specifically, use `pyenv exec python3`.

### Node TLS errors behind a corporate CA (`NODE_EXTRA_CA_CERTS`)
Symptom: `npm` or `sf` fail with `UNABLE_TO_GET_ISSUER_CERT_LOCALLY` or
`SELF_SIGNED_CERT_IN_CHAIN`, or Node prints `Warning: Ignoring extra certs from
… load failed`.

`NODE_EXTRA_CA_CERTS` applies only to Node.js processes. `nvm install`
downloads Node, and the version index it resolves versions from, with `curl`
(or `wget` if `curl` is missing), and neither reads it. nvm fetches that index
silently, so a certificate problem shows only as a version that isn't found:
``Version '26' not found - try `nvm ls-remote` …`` for an explicit version
such as `26` (what `update-toolchain.sh` installs, from `.nvmrc`; nvm prints the
version as you typed it), or
``Version '' (with LTS filter) not found - try `nvm ls-remote --lts` …`` for
`lts/*`.
To see the real error, run `curl -sSI https://nodejs.org/dist/index.tab`.

For nvm's downloads, fix the trust for `curl` (`CURL_CA_BUNDLE`; nvm runs curl with `-q`,
so `~/.curlrc` is ignored) or `wget` (`ca_certificate` in `~/.wgetrc`), not
`NODE_EXTRA_CA_CERTS`. Unlike `NODE_EXTRA_CA_CERTS`, those two *replace* the
default trust rather than adding to it, so point them at a full bundle (for
example a copy of `/etc/ssl/cert.pem` with your corporate CAs appended), not at
the Node extras file below. The npm steps that run under the new Node afterwards
(`--latest-npm`, and the `npm install -g @salesforce/cli@latest` that installs
or updates `sf`) do use
`NODE_EXTRA_CA_CERTS`.

`NODE_EXTRA_CA_CERTS` takes **one** PEM file. A colon-separated list of files is
treated as a single path that doesn't exist: Node warns (only once it opens its
first TLS connection) and loads none of them. If your workstation provides more
than one bundle, combine them into a single file and point the variable at that:

```bash
mkdir -p ~/.config/certs
# awk 1 ends every file with a newline; a plain cat can join two certificates on
# one line, and OpenSSL then skips the second without an error.
awk 1 /path/to/first-bundle.pem /path/to/second-bundle.pem > ~/.config/certs/node-extra-ca.pem
```

Put `export NODE_EXTRA_CA_CERTS="$HOME/.config/certs/node-extra-ca.pem"` in
`~/.zshenv`, so non-interactive shells (Claude Code, IDEs, tools that launch `sf`)
get it too. If a tool-managed block (see §2) in any of the three files sets the
variable after your export, it overrides it: in every shell for a block in
`~/.zshenv`, in login shells (every new Terminal window) for one in
`~/.zprofile`, and in interactive shells for one in `~/.zshrc`. Repeat the
export after that block. Rebuild the combined file whenever a source bundle
changes, and check both kinds of shell from a clean environment (without
`env -i`, the check inherits the value your current terminal already exported):

```bash
# non-interactive (Claude Code, IDE tasks)
env -i HOME="$HOME" zsh -c   'echo $NODE_EXTRA_CA_CERTS'
# login + interactive (a Terminal window)
env -i HOME="$HOME" zsh -lic 'echo $NODE_EXTRA_CA_CERTS'
```

`python3 scripts/ai/check_node_ca.py` checks the result: it fails when a bundle
any startup file assigns isn't in the file both shells export. Then verify from a
new terminal (an open one still has the old value). Use npm,
because it connects the way `npm` and `sf` installs do, through npm's own proxy
settings:

```bash
# Redact any user:password@ or token@ in URLs before they reach the terminal.
redact() { sed -E 's#(://)[^/@]+@#\1<redacted>@#g'; }
# expect: ca=null, cafile=null, strict-ssl=true, registry=https://…
npm config get ca cafile strict-ssl registry 2>&1 | redact
# one attempt, no retries
npm ping --fetch-retries=0 --loglevel=notice 2>&1 | redact
```

If npm answers "The registry option is protected", the registry URL contains a
password. Read the other keys one at a time, and take the registry's scheme
(`https://` or `http://`) from `npm ping`'s `PING <url>` line.

First, read the config. Each of these makes `PONG` prove less than it seems:

- **`strict-ssl=false`:** npm skips certificate checking, so `PONG` proves nothing
  about the CA.
- **`NODE_TLS_REJECT_UNAUTHORIZED=0`:** npm still verifies (its `strict-ssl` takes
  precedence), but `sf` and other Node processes don't. A `PONG` doesn't vouch for
  them. Node warns when it's `0`.
- **An `http://` registry:** there's no TLS to test.
- **`ca` or `cafile` set:** npm uses only that trust store. `PONG` then proves npm's
  trust, not `NODE_EXTRA_CA_CERTS`, which `sf` and other Node processes use. Verify
  the variable with the direct probe below, where it applies.

Then read the ping result:

- `PONG`, or an HTTP-level code such as `E404` or `E403`, means the TLS handshake
  succeeded and npm trusts the certificate this network path presented. It
  exercises the corporate CA only if the path runs through the inspecting proxy, so
  run it on the managed network (VPN on, if that's how the proxy is reached). The
  check uses the configured registry, which may be an internal mirror.
- `npm error code <CODE>` with a certificate code means the CA setup is wrong.
  Examples are `UNABLE_TO_GET_ISSUER_CERT_LOCALLY`,
  `UNABLE_TO_VERIFY_LEAF_SIGNATURE` (common behind a TLS-inspecting proxy),
  `SELF_SIGNED_CERT_IN_CHAIN` and `DEPTH_ZERO_SELF_SIGNED_CERT`: the file lacks
  the right certificate, or the variable isn't set in that shell (or, if set,
  npm's `ca`/`cafile` lacks it).
- Adding a CA won't fix two kinds of certificate error. `CERT_HAS_EXPIRED` and
  `CERT_NOT_YET_VALID` point at a stale bundle or the system clock, and
  `ERR_TLS_CERT_ALTNAME_INVALID` is a hostname mismatch.
- Any other code (`ECONNREFUSED`, `ECONNRESET`, `ENETUNREACH`, `ENOTFOUND`,
  `ETIMEDOUT`, …) is a network or proxy problem and says nothing about the CA.
- `Warning: Ignoring extra certs from … load failed` means the file path is wrong,
  it isn't a single PEM file, or two bundles were joined without a newline between
  them (`bad end line`; Node keeps only the certificates before the join). Node
  prints it when it first sets up TLS, so on a connection that fails before then
  there's no warning either way.

A connection that's refused fails at once. One that's silently dropped can take
over a minute even without retries.

On a workstation with no explicit proxy, a direct Node probe tests
`NODE_EXTRA_CA_CERTS` itself. "No explicit proxy" means none of `HTTPS_PROXY`,
`https_proxy`, `HTTP_PROXY` or `http_proxy` is set (npm uses the `HTTP_*` ones for
HTTPS too), and `npm config get proxy` and `npm config get https-proxy` (piped
through `redact` as above) each print `null`. An "is protected" error from either
means a proxy with a password is set. The probe targets `registry.npmjs.org`, not npm's configured registry:

```bash
node -e 'setTimeout(() => { console.log("timeout"); process.exit(2) }, 15000); require("https").get("https://registry.npmjs.org/", r => { console.log(r.statusCode); process.exit(0) }).on("error", e => { console.log(e.code || e.message); process.exit(1) })'
```

It prints an HTTP status (exit 0), an error code (exit 1) or `timeout` (exit 2),
read the same way as the npm codes above. The timer is a plain `setTimeout`, so
it bounds every stage, a stalled DNS lookup or TCP connect included. The
`process.exit` calls matter too: the pending timer and the connection the unread
response holds open would otherwise keep Node running, so even a successful
request would wait 15 seconds and then print `timeout`. The probe connects
directly, so behind an explicit proxy use `npm ping` instead.

### `direnv` doesn't activate when cd'ing in
- Did you `direnv allow` in the project? (Run from inside the dir.)
- Is the `direnv hook zsh` line in `~/.zshrc`?
- Is your shell interactive? Non-interactive shells activate via the
  `direnv export zsh` line in `~/.zshenv` at startup, not on cd.

### More than one `sf` install
This guide installs `sf` with npm, but a Homebrew package, the standalone installer or a
managed-workstation tool can put a second one on PATH. `sf` runs the first one. An update
(`npm install -g @salesforce/cli` for an npm install, `brew upgrade sf` for Homebrew, `<its path> update` for
the standalone installer) reaches only the install it targets, so the two can drift apart in
version. Plugins are shared between them (see below). A standalone install also bundles its own
Node, so `sf --version` can report a Node that isn't the one `.nvmrc` pins. To see them:

```bash
which -a sf sfdx
sf --version
```

One second install is supported: the npm `sf` under nvm's Node runs in the repo shell, where
`.envrc` puts nvm's Node first, and one standalone or Homebrew `sf` runs in the shells that start
with it first, such as a login shell outside the repo (a managed workstation's own install, for
example, that other tools expect). A non-login shell outside the repo (an agent, an IDE task)
still gets nvm's `default` Node first from `~/.zshenv`, so it runs the npm `sf`. To see which one
a shell runs, `which -a sf` and `sf --version` there.
`cci task run validate_setup` names the `sf` that runs, with its path and install method, and for
this arrangement passes and names the other copy while both report the same version. It WARNs
when the versions differ or the other one can't report its version, when a second npm copy is on
PATH, when more than one other install is, when an install's method can't be told, or when the
repo shell runs a non-npm `sf` ahead of the npm one. That last one means `.envrc` isn't loaded
(`direnv allow`), or the shell is a login shell that started in the repo, which keeps the system
and Homebrew paths ahead of nvm's Node: open the terminal outside the repo and `cd` in
([why](#zprofile--runs-in-login-shells-only)).

`scripts/bash/update-toolchain.sh` updates only the `sf` that runs, which in a shell where nvm's
Node comes first is the npm one, and names the others it left alone. A Homebrew copy, whether it
runs or not, is upgraded by step 1's `brew upgrade --formula` unless the formula is pinned (the sf
step doesn't run `sf update` on it, which a Homebrew install refuses), though its bottle can trail
npm's `latest` by days, which `validate_setup` reports as a version difference until it catches up. Update a standalone copy by
its full path (`/path/to/that/sf update`): a bare `sf update` reaches whichever `sf` runs first in
that shell, which can be the npm one. A managed-workstation install may also update itself.

To keep one instead: to keep the npm install, uninstall the other with the tool that installed it
(`brew uninstall sf`, or the standalone installer's uninstaller). To keep the other one, run
`npm uninstall -g @salesforce/cli`. `sfdx` can resolve to a different install than `sf`, since
some installs link only `sf`; after the removal it may disappear from PATH. Plugins (SFDMU and
others) live in the shared `~/.local/share/sf`, so they survive the removal.

### `INVALID_AUTH_HEADER` / "Expired session" on `cci org info` or scratch creation
Symptom — a freshly created scratch org immediately fails, with a URL that
ends in a redacted placeholder, e.g.:

```
Error: Expired session for https://...my.salesforce.com/services/data/v68.0/
sobjects/Organization/[REDACTED] Use 'sf org auth show-access-token' to view.
[{'message': 'INVALID_AUTH_HEADER', 'errorCode': 'INVALID_AUTH_HEADER'}]
```

Cause — the May 2026 Salesforce CLI security change
([forcedotcom/cli#3560](https://github.com/forcedotcom/cli/issues/3560))
redacts access tokens from the `--json` output of `org create scratch`,
`org display`, `org list`, and the `org login *` commands. CumulusCI 4.10.0
and earlier parse those outputs for the token, so it grabs the literal
`[REDACTED] Use 'sf org auth show-access-token' to view.` string and sends it
as the auth header. It is **not** a real expired session or an org problem.

Fix — upgrade CumulusCI to 4.10.1 or later, which falls back to
`sf org auth show-access-token` when the token is redacted:

```bash
# expect 4.10.1+
pipx upgrade cumulusci && cci version
# CCI's own pins downgrade selenium; put the repo's Robot pins back
pipx runpip cumulusci install -r robot/requirements.txt
```

If `pipx upgrade` walks back through old CumulusCI releases and fails, or a reinstall
stops on `no preinstall history`, see
[pipx can't upgrade, reinstall or inject into CumulusCI](#pipx-cant-upgrade-reinstall-or-inject-into-cumulusci).

If your pipx CumulusCI was built on Python 3.10, `pipx upgrade` can't install 4.10.1
(it needs Python 3.11–3.13); rebuild it on a supported interpreter with
`pipx reinstall cumulusci --python "$(pyenv prefix)/bin/python3"`, then
`pipx upgrade cumulusci` (a reinstall keeps the version spec CCI was installed with, such as `cumulusci==4.10.0`) and the same
Robot reinstall, or `scripts/bash/update-toolchain.sh`.

CI (`.github/workflows/prepare-rlm-org.yml`) pins 4.11.0. The repo no longer
exports the old `SF_TEMP_SHOW_SECRETS=true` shim for CumulusCI (a few scripts
still set it on their own `sf` calls). With an older `sf` the flag printed
access tokens in plain text; `sf` announced October 28, 2026 as its last day.
If you added it for yourself, remove it: delete the
`export SF_TEMP_SHOW_SECRETS=true` line from `~/.zshenv`, and if you also set it
for apps started from the macOS Dock with a LaunchAgent, unload that too (use the
name you gave the file):

```bash
launchctl unload -w ~/Library/LaunchAgents/<your-label>.plist
rm ~/Library/LaunchAgents/<your-label>.plist
launchctl unsetenv SF_TEMP_SHOW_SECRETS
```

A new script that needs a token takes it from `scripts/sf_token.py`
(`org_auth(alias)`) instead of reading `sf org display`.

---

## 7. Reference

- Before editing shell configs, always save a dated backup:
  `cp ~/.zshenv ~/.zshenv.bak.$(date +%Y%m%d)` (repeat for `~/.zshrc`, `~/.zprofile`)
- Update script: `scripts/bash/update-toolchain.sh`
- Project .envrc: `.envrc` at repo root
- Validation: `cci task run validate_setup` (no org required)
- direnv docs: https://direnv.net/
- pyenv docs: https://github.com/pyenv/pyenv
- nvm docs: https://github.com/nvm-sh/nvm
