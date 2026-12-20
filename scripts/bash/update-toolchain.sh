#!/usr/bin/env bash
# update-toolchain.sh — refresh the local dev toolchain for rlm-base-dev.
#
# Updates, in order:
#   1. Homebrew formulae (direnv, nvm, pyenv, pipx, etc.), keeping openssl@3
#      installed on request first. Casks (Git Credential Manager, Docker
#      Desktop, Chrome) aren't upgraded: a .pkg cask needs sudo, which would
#      stop the run. Upgrade them yourself with `brew upgrade --cask`
#   2. Python — latest patch in the 3.13 line (via pyenv); stops if it can't
#      import ssl. pyenv's global follows it from an older 3.13 patch that holds
#      no packages of its own; anything else is left alone, with a warning when
#      it's an older patch that does
#   3. Node — latest patch of the major line pinned in .nvmrc (via nvm:
#      Homebrew's, or nvm's own installer's), first on PATH for the rest of the
#      run whatever `node` was ahead of it, carrying npm globals forward; nvm's
#      `default` alias then moves to that exact version, only once the globals
#      are verified there (if they aren't, it is pinned to the old Node's exact
#      version, and a rerun carries them again; `system` is never changed)
#   4. sf CLI — the one that runs: npm install -g for an npm global, nothing
#      for Homebrew's (step 1's brew upgrade covers it unless pinned), else `sf update`. Other
#      copies on PATH are named; this step updates none of them
#   5. CCI — pipx (reinstall is required after any Python patch bump), then
#      setuptools>=75.4 and robot/requirements.txt installed with `pipx runpip`
#      (CCI's own pins downgrade selenium; pipx 1.21+ won't inject packages that
#      break them, and pins every injection it has recorded while it upgrades).
#      pipx's own scripts are rewritten for the new patch, and other pipx apps
#      still on an older 3.13 patch are named, not changed. So is pipx's shared
#      venv on another Python, and an app whose pip comes from another Python
#   6. sf plugins (SFDMU, etc.)
#   7. Gate interpreter — <main checkout>/.venv, if it exists (rebuilt after a
#      Python patch bump, or when it isn't built on pyenv's Python, with its
#      other packages carried over, then
#      pr_gate.py's requirements reinstalled); a $RLM_GATE_PYTHON override is
#      probed only. A gate interpreter left unusable fails the script after step 9
#   8. Build-harness TUI venvs — <checkout>/.harness/tui-venv in every worktree,
#      rebuilt the same way, so an old Python patch can be uninstalled
#   9. cci task run validate_setup
#
# A step that fails without stopping the run is listed again at the end, and
# the script exits nonzero rather than printing "Done".
#
# Designed to be idempotent. Re-run after any tool emits a "new version" notice.
# Major-line pins: PY_LINE lives in this script; the Node line lives in .nvmrc.

set -euo pipefail

PY_LINE="3.13"
REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
# The Node major line, from .nvmrc: the single source shared with .envrc, the
# Dockerfile's NODE_MAJOR, CI's setup-node and package.json's engines. A bare
# major only: `lts/*` would jump a major the day the next one becomes LTS.
NODE_LINE="$(tr -d '[:space:]' < "$REPO_ROOT/.nvmrc" 2>/dev/null || true)"
case "$NODE_LINE" in
  ''|*[!0-9]*) printf '\n\033[1;31m[fail]\033[0m  .nvmrc must hold a bare Node major (e.g. 26), found "%s"\n' "$NODE_LINE" >&2; exit 1 ;;
esac

# Ensure pipx-managed bins (cci, snowfakery, etc.) are findable. pipx
# ensurepath only updates shell rc files for future shells; we need PATH in
# *this* shell so the final `cci task run validate_setup` works from a
# minimal env. (Note: sf CLI lives under nvm's node bin, not here, and the
# sfdmu plugin lives inside sf's plugin tree — neither passes through pipx.)
export PATH="$HOME/.local/bin:$PATH"

log()  { printf '\n\033[1;34m[update]\033[0m %s\n' "$*"; }
warn() { printf '\n\033[1;33m[warn]\033[0m  %s\n' "$*" >&2; }
die()  { printf '\n\033[1;31m[fail]\033[0m  %s\n' "$*" >&2; exit 1; }
# A step that didn't do its job, but needn't stop the steps after it. The script
# still fails at the end, after validate_setup: validate_setup can pass with an
# update missing, so "Done" would claim more than happened.
STEP_FAILED=()
fail_later() { warn "$*"; STEP_FAILED+=("$*"); }
# Something the owner should act on that isn't a failure (the run still ends in
# "Done"). Repeated at the end too, so it isn't lost above a long run's output.
NOTICES=()
notice_later() { warn "$*"; NOTICES+=("$*"); }
# End the run: repeat the notices and failures so far, then exit nonzero if any
# step failed. Called at the end, and by a step that must stop the run.
finish_run() {
  # Count first: expanding an empty array trips `set -u` on bash 3.2 (macOS /bin/bash).
  if [ "${#NOTICES[@]}" -gt 0 ]; then
    for msg in "${NOTICES[@]}"; do warn "$msg"; done
  fi
  if [ "${#STEP_FAILED[@]}" -gt 0 ]; then
    for msg in "${STEP_FAILED[@]}"; do warn "$msg"; done
    die "${#STEP_FAILED[@]} step(s) failed (listed above)"
  fi
  log "Done."
}

# ── 1. Homebrew ─────────────────────────────────────────────────────────────
command -v brew >/dev/null || die "brew not found — install Homebrew from https://brew.sh first"
log "Homebrew: update + upgrade"
brew update
# Keep openssl@3 before upgrading. The pyenv Python 3.13 builds link it, but
# Homebrew now defaults to openssl@4 and pyenv depends on that, so once nothing
# Homebrew tracks needs openssl@3, upgrade's autoremove deletes it and every
# `cci` dies at startup (docs/guides/dev-environment-setup.md, "OpenSSL 4
# migration"). Marking it installed on request is what keeps it; a machine set
# up before that step was documented has it as a dependency only.
brew list --versions openssl@3 >/dev/null 2>&1 || brew install openssl@3
brew tab --installed-on-request openssl@3 >/dev/null \
  || die "couldn't mark openssl@3 installed on request (brew tab), so brew upgrade could remove it"
# Formulae only. A cask (Docker Desktop, say) can need sudo, which a run with no
# terminal can't answer; brew then exits nonzero and set -e would end the whole
# update in this step, before anything the toolchain needs. A formula that fails
# is recorded and the run carries on.
brew upgrade --formula || fail_later "brew upgrade --formula failed (output above) — rerun it by hand"

# ── 2. Python (pyenv) ───────────────────────────────────────────────────────
command -v pyenv >/dev/null || die "pyenv not found"

LATEST_KNOWN="$(pyenv latest -k "$PY_LINE" 2>/dev/null || true)"
LATEST_INSTALLED="$(pyenv latest "$PY_LINE" 2>/dev/null || true)"
[ -n "$LATEST_KNOWN" ] || die "pyenv can't resolve latest Python $PY_LINE — run 'brew upgrade pyenv' to refresh python-build definitions"

log "Python: latest known $PY_LINE = $LATEST_KNOWN ; installed = ${LATEST_INSTALLED:-none}"
if [ "$LATEST_KNOWN" != "$LATEST_INSTALLED" ]; then
  log "Installing Python $LATEST_KNOWN"
  pyenv install --skip-existing "$LATEST_KNOWN"
  PY_UPGRADED=1
else
  log "Python $LATEST_INSTALLED already latest"
  PY_UPGRADED=0
fi
PY_TARGET="$(pyenv latest "$PY_LINE")"
export PYENV_VERSION="$PY_TARGET"
PY_TARGET_BIN="$(pyenv prefix "$PY_TARGET")/bin/python3"
[ -x "$PY_TARGET_BIN" ] || die "Target Python not found: $PY_TARGET_BIN"
# CumulusCI imports ssl at startup, so a Python that can't would only fail
# later, after the Node and sf steps, inside pipx and validate_setup. Stop
# here, before any of them, with Python's own error.
# openssl@3 is in place by now (step 1), so a failure means this Python was
# built against another OpenSSL, or its install is broken: rebuild it.
"$PY_TARGET_BIN" -c 'import ssl' \
  || die "Python $PY_TARGET can't import ssl (error above) — rebuild it with 'pyenv install --force $PY_TARGET' while openssl@3 is installed; see docs/guides/dev-environment-setup.md (OpenSSL 4 migration)"

# scripts/ai/gate_python.py: resolves and probes the gate interpreter (step 7),
# and --carry-over lists the packages a Python environment holds of its own,
# reading site-packages directly, so it works when that environment's Python is
# gone. Steps 2, 7 and 8 all use it.
gate_python() { (cd "$REPO_ROOT" && "$PY_TARGET_BIN" scripts/ai/gate_python.py "$@"); }

# pyenv's global version (~/.pyenv/version) is what `pyenv exec`, `pyenv prefix`
# and pyenv's shims resolve to outside a project that pins its own. (With the
# guide's layout no shims are on PATH outside the repo, so a bare `python` there
# isn't pyenv's.) It moves with the line, as step 3 moves nvm's default Node, but
# only from an older patch of $PY_LINE, and only when that interpreter holds no
# packages of its own: anything pip-installed straight into it would disappear
# from `pyenv exec python` and the shims after the switch.
# Virtualenvs built on it are unaffected either way (they record its path), so
# none of them needs rebuilding for this. A global set to `system`, another
# line or several versions is a deliberate choice and is left alone.
PY_GLOBAL="$(pyenv global 2>/dev/null | paste -sd ' ' - || true)"
PY_LINE_RE="^${PY_LINE//./\\.}\\.[0-9]+$"
if [ "$PY_GLOBAL" = "$PY_TARGET" ]; then
  log "Python: pyenv global is $PY_TARGET"
elif [[ "$PY_GLOBAL" =~ $PY_LINE_RE ]] \
    && [ "$(printf '%s\n%s\n' "$PY_GLOBAL" "$PY_TARGET" | sort -V | head -1)" = "$PY_GLOBAL" ]; then
  if [ ! -d "$(pyenv root)/versions/$PY_GLOBAL" ]; then
    # Already uninstalled: `pyenv exec`/`pyenv prefix` outside a pinned project
    # get "version not installed", so moving it on is a repair with nothing to lose.
    pyenv global "$PY_TARGET"
    log "Python: pyenv global $PY_GLOBAL -> $PY_TARGET ($PY_GLOBAL isn't installed)"
  elif ! PY_GLOBAL_PKGS="$(gate_python --carry-over "$(pyenv root)/versions/$PY_GLOBAL")"; then
    notice_later "Python: pyenv global stays $PY_GLOBAL — couldn't list the packages installed into it, so switching could hide some. Check, then run 'pyenv global $PY_TARGET' yourself"
  elif [ -z "$PY_GLOBAL_PKGS" ]; then
    pyenv global "$PY_TARGET"
    log "Python: pyenv global $PY_GLOBAL -> $PY_TARGET (it held no packages of its own)"
  else
    notice_later "Python: pyenv global stays $PY_GLOBAL — it holds packages installed into it directly: $(printf '%s\n' "$PY_GLOBAL_PKGS" | paste -sd ',' - | sed 's/,/, /g'). Reinstall the ones you still use under $PY_TARGET (or with pipx), then run 'pyenv global $PY_TARGET'. Don't uninstall $PY_GLOBAL before that"
  fi
else
  log "Python: pyenv global is ${PY_GLOBAL:-unset} — not an older $PY_LINE patch, so left alone"
fi

# ── 3. Node (nvm) ───────────────────────────────────────────────────────────
export NVM_DIR="${NVM_DIR:-$HOME/.nvm}"
# Homebrew's nvm first; else nvm's own installer, which puts nvm.sh in $NVM_DIR
# ($XDG_CONFIG_HOME/nvm when that variable was set at install time).
NVM_SH=""
NVM_PREFIX="$(brew --prefix nvm 2>/dev/null || true)"
if [ -n "$NVM_PREFIX" ] && [ -s "$NVM_PREFIX/nvm.sh" ]; then
  NVM_SH="$NVM_PREFIX/nvm.sh"
elif [ -s "$NVM_DIR/nvm.sh" ]; then
  NVM_SH="$NVM_DIR/nvm.sh"
elif [ -n "${XDG_CONFIG_HOME:-}" ] && [ -s "$XDG_CONFIG_HOME/nvm/nvm.sh" ]; then
  NVM_DIR="$XDG_CONFIG_HOME/nvm"
  NVM_SH="$NVM_DIR/nvm.sh"
fi
[ -n "$NVM_SH" ] || die "nvm.sh not found via 'brew --prefix nvm', in $NVM_DIR or under \$XDG_CONFIG_HOME/nvm — is nvm installed?"
# shellcheck disable=SC1090
. "$NVM_SH"

# nvm changes PATH by swapping its own entry where it stands (`nvm use`, which
# `nvm install` and `nvm reinstall-packages` run), and prepends one only when PATH
# has none. So a `node` ahead of that entry, such as a system-managed tool's shim
# in ~/.local/bin (put first above), stays the one that runs: `nvm current` says
# "system", and npm, which takes its global prefix from the Node running it, reads
# and installs globals (`--latest-npm`'s npm too) under that other Node. Nor is
# nvm's Node on PATH at all in a plain shell where only a system-managed `node` is.
# So this step doesn't rely on PATH: node_first puts one installed nvm Node's bin
# dir first and takes every other nvm Node bin dir off PATH, as .envrc does (a
# package's bin dir under a version stays), for the rest of the run. Given no
# version, it only takes them off, so nvm's next change prepends.
node_first() {
  local rest="" left="$PATH:" d
  while [ -n "$left" ]; do
    d="${left%%:*}" left="${left#*:}"
    case "$d" in
      "$NVM_DIR"/versions/node/*/*/bin) rest="$rest:$d" ;;
      "$NVM_DIR"/versions/node/*/bin) ;;
      *) rest="$rest:$d" ;;
    esac
  done
  if [ -n "${1-}" ]; then
    PATH="$NVM_DIR/versions/node/$1/bin$rest"
    export NVM_BIN="$NVM_DIR/versions/node/$1/bin" NVM_INC="$NVM_DIR/versions/node/$1/include/node"
  else
    PATH="${rest#:}"
    unset NVM_BIN NVM_INC   # they'd name a Node no longer on PATH
  fi
  export PATH
  hash -r
}
# One shell word, single-quoted, that a pasted command reads back as exactly $1.
node_quote() { local q="'\''"; printf "'%s'" "${1//\'/$q}"; }
node_key() { [[ "$1" =~ ^v([0-9]+)\.([0-9]+)\.([0-9]+)$ ]] && echo $(( BASH_REMATCH[1] * 1000000 + BASH_REMATCH[2] * 1000 + BASH_REMATCH[3] )); }
node_installed() { case "$1" in v[0-9]*) [ -x "$NVM_DIR/versions/node/$1/bin/node" ] ;; *) false ;; esac; }
# A version's npm globals, one per line, read from its node_modules rather than
# through npm (which lists the globals of whichever Node runs it). npm and
# corepack come with Node, and nvm carries neither. By kind: `installed` (from
# the registry), `linked` (npm link, to a directory that exists) or `dangling`
# (npm link, to one that is gone: npm lists it as a bare `name@`, which nvm
# would install from the registry, so it stops the carry-over).
node_globals() {
  local root="$NVM_DIR/versions/node/$1/lib/node_modules" p n
  for p in "$root"/* "$root"/@*/*; do
    [ -e "$p" ] || [ -L "$p" ] || continue
    n="${p#"$root"/}"
    case "$n" in npm|corepack) continue ;; @*/*) ;; @*) continue ;; esac
    case "$2" in
      installed) [ ! -L "$p" ] && [ -e "$p" ] ;;
      linked) [ -L "$p" ] && [ -e "$p" ] ;;
      dangling) [ -L "$p" ] && [ ! -e "$p" ] ;;
    esac && printf '%s\n' "$n"
  done
  return 0
}
# The directory a global resolves to; empty when it resolves to nothing.
node_dir() { (cd -P "$NVM_DIR/versions/node/$1/lib/node_modules/$2" 2>/dev/null && pwd) || true; }
# The globals of kind $3 that $1 has and $2 lacks, one per line. An installed one
# must exist under $2 (`-e`: a link to nothing doesn't count). A linked one must be
# a link there to the same directory: what nvm's carry-over makes of it
# (`cd <target> && npm link`), never a registry package of that name.
node_missing() {
  local n d
  while IFS= read -r n; do
    [ -n "$n" ] || continue
    if [ "$3" = linked ]; then
      d="$(node_dir "$2" "$n")"
      [ -L "$NVM_DIR/versions/node/$2/lib/node_modules/$n" ] && [ -n "$d" ] && [ "$d" = "$(node_dir "$1" "$n")" ]
    else
      [ -e "$NVM_DIR/versions/node/$2/lib/node_modules/$n" ]
    fi || printf '%s\n' "$n"
  done <<EOF
$(node_globals "$1" "$3")
EOF
}
node_list() { paste -sd ',' - | sed 's/,/, /g'; }

# nvm's `default` alias is kept on one exact version, and only this step moves
# it. Read as written (`26.14.0`, or a floating `26`, `node`, `lts/*`) for the
# notices, and resolved once: when it resolves to `system`, directly or through
# another alias, that is the owner's choice of the system Node first, and no path
# writes it. Decided on nvm_resolve_alias, the chain's literal end: `nvm version
# default` says N/A instead of `system` when no node outside nvm is on PATH.
node_alias() {
  local a=""
  if [ -r "$NVM_DIR/alias/default" ]; then read -r a < "$NVM_DIR/alias/default" || true; fi
  printf '%s' "$a"
}
NODE_EXACT_RE='^v?[0-9]+\.[0-9]+\.[0-9]+$'
node_alias_is() { local a; a="$(node_alias)"; [[ "$a" =~ $NODE_EXACT_RE ]] && [ "v${a#v}" = "$1" ]; }
NODE_DEFAULT="$(node_alias)"
NODE_SYSTEM=0
[ "$(nvm_resolve_alias default 2>/dev/null || true)" != system ] || NODE_SYSTEM=1
# Where to carry npm globals from, an exact installed version: the one `default`
# resolves to, the Node new shells get and the one this step last verified;
# without one, the newest Node nvm has installed. Not `nvm current`, which says
# "system" while another node is first.
OLD_NODE="$(nvm version default 2>/dev/null || true)"
node_installed "$OLD_NODE" || OLD_NODE="$(nvm version node 2>/dev/null || true)"
node_installed "$OLD_NODE" || OLD_NODE=""
# A step-3 failure. `default` already names the old Node (pinned below), so new
# shells keep the globals; a run stopped part-way leaves it there too. A rerun
# carries them only into a Node it installs itself, and moves `default` once the
# new Node has them all. With a `system` default there is nowhere to keep
# that source: the packages stay under the old Node, and later runs' comparison
# below names what the new one lacks, when the old Node is the older one. $2,
# optional, is appended (commands, one per line). node_stop also ends the run.
node_fail() {
  local later="" now
  now="$(node_alias)"
  if [ "$NODE_SYSTEM" -eq 1 ] && [ -n "$OLD_NODE" ]; then
    if [ -n "${NEW_NODE-}" ] && [ "$(node_key "$OLD_NODE" || echo 0)" -lt "$(node_key "$NEW_NODE" || echo 0)" ]; then
      later="; each later run names the ones $NEW_NODE lacks"
    fi
    fail_later "Node: $1 — nvm's default alias resolves to 'system' and is left alone, so the packages are still under $OLD_NODE$later${2-}"
  elif [ -n "$OLD_NODE" ]; then
    fail_later "Node: $1 — nvm's default alias names $OLD_NODE, so new shells keep the Node that has the globals. Rerun this script once the cause is fixed: it carries npm globals only into a Node it installs itself, and moves the alias once the new Node has all of $OLD_NODE's (each run names what it lacks)${2-}"
  else
    fail_later "Node: $1 — nvm's default alias is ${now:-none}. Rerun this script once the cause is fixed${2-}"
  fi
}
node_stop() { node_fail "$1, and the run stops here" "${2-}"; finish_run; }
# Pin `default` to the old exact version before `nvm install`: a floating,
# missing or uninstalled one would resolve to the new Node the moment it exists,
# before its globals are verified. It moves to the new version only after that.
if [ "$NODE_SYSTEM" -eq 0 ] && [ -n "$OLD_NODE" ] && ! node_alias_is "$OLD_NODE"; then
  if ! nvm alias default "$OLD_NODE" >/dev/null; then
    fail_later "Node: couldn't pin nvm's default alias to $OLD_NODE before installing; it is still '${NODE_DEFAULT:-none}', and nothing was installed (installing now could leave new shells on a Node without the globals). The run stops here; rerun this script once the alias can be written"
    finish_run
  fi
fi
# A link (npm link) of the old Node's whose directory is gone: npm 11 lists it as
# a bare `name@`, with no arrow and exit 0, so nvm would `npm install -g name@`,
# asking the registry for whatever package has that name (and step 4 would for
# `sf`). So the run stops before installing anything, with one exact `rm` per
# link: a single symlink, no -r, no glob.
NODE_DANGLING="$([ -z "$OLD_NODE" ] || node_globals "$OLD_NODE" dangling)"
if [ -n "$NODE_DANGLING" ]; then
  NODE_RM=""
  while IFS= read -r n; do
    NODE_RM="$NODE_RM"$'\n'"  rm $(node_quote "$NVM_DIR/versions/node/$OLD_NODE/lib/node_modules/$n")"
  done <<EOF
$NODE_DANGLING
EOF
  node_stop "these npm globals of $OLD_NODE are links (npm link) to directories that no longer exist: $(printf '%s\n' "$NODE_DANGLING" | node_list). npm lists each as a bare name, so a carry-over would fetch a registry package of that name instead; nothing was installed. Remove each link with the commands below (or run npm link again in its project)" "$NODE_RM"
fi
# Packages reach a new Node automatically only when this run installs it: a
# version already installed keeps its own globals (no bulk reinstall over them).
NODE_BEFORE=" $(for d in "$NVM_DIR"/versions/node/v*; do printf '%s ' "${d##*/}"; done)"
node_first "$OLD_NODE"
log "Node: installing $NODE_LINE (previous: ${OLD_NODE:-none}; nvm default: ${NODE_DEFAULT:-none})"
# Drive install from NODE_LINE (.nvmrc) so a bump there takes effect: the newest
# patch of that major.
NODE_RC=0
nvm install "$NODE_LINE" --latest-npm || NODE_RC=$?
[ "$NODE_RC" -eq 0 ] || node_stop "nvm install $NODE_LINE exited $NODE_RC (output above)"
NEW_NODE="$(nvm version "$NODE_LINE" 2>/dev/null || true)"
node_installed "$NEW_NODE" || node_stop "nvm install $NODE_LINE finished, but nvm reports no installed Node $NODE_LINE (${NEW_NODE:-nothing})"
node_first "$NEW_NODE"
NODE_RUNS="$(command -v node 2>/dev/null || true)"
NEW_BIN="$NVM_DIR/versions/node/$NEW_NODE/bin"
NODE_REPORTS="$(node --version 2>/dev/null || true)"
# Steps 4-9 run npm and the tools under this Node: never under one that fails
# its check. The run stops here, through its usual end.
if [ "$NODE_RUNS" != "$NEW_BIN/node" ] || [ "$NODE_REPORTS" != "$NEW_NODE" ]; then
  node_stop "$NEW_NODE is first on PATH, but node runs from ${NODE_RUNS:-nowhere} and reports ${NODE_REPORTS:-no version}, so no npm globals were carried over, and the later steps would run npm under it"
fi
NODE_OK=1 NODE_MOVE=1
# Carry `sf` and other globals forward, only when the version changed. Passing
# --reinstall-packages-from=current to `nvm install` instead fails (exit 2) on a
# re-run where Node is already on the latest patch of the pinned line.
if [ -n "$OLD_NODE" ] && [ "$OLD_NODE" != "$NEW_NODE" ]; then
  # Into a version installed before this run, nothing is carried and so nothing
  # verified: `default` moves to it only if it already has every global the old
  # Node has, so a fresh shell keeps working tools.
  NODE_RC=0 NODE_FRESH=1
  case "$NODE_BEFORE" in *" $NEW_NODE "*) NODE_FRESH=0 ;; esac
  if [ "$NODE_FRESH" -eq 1 ]; then
    log "Node: reinstalling global packages from $OLD_NODE"
    nvm reinstall-packages "$OLD_NODE" || NODE_RC=$?
  fi
  NODE_MISSING="$({ node_missing "$OLD_NODE" "$NEW_NODE" installed; node_missing "$OLD_NODE" "$NEW_NODE" linked; } | node_list)"
  if [ -n "$NODE_MISSING" ] && [ "$NODE_FRESH" -eq 1 ]; then
    NODE_OK=0
    node_fail "npm globals of $OLD_NODE missing under $NEW_NODE after nvm reinstall-packages: $NODE_MISSING"
  elif [ -n "$NODE_MISSING" ] && [ "$NODE_SYSTEM" -eq 0 ]; then
    NODE_MOVE=0
    notice_later "Node: nvm's default alias stays on $OLD_NODE: $NEW_NODE was installed before this run, so nothing was carried into it (packages reach a new Node automatically only when this script installs it), and it lacks these npm globals of $OLD_NODE: $NODE_MISSING. Install the ones you want under $NEW_NODE; the alias moves there on the run after it has them all"
  elif [ "$NODE_RC" -ne 0 ]; then
    NODE_OK=0
    node_fail "nvm reinstall-packages $OLD_NODE exited $NODE_RC (output above)"
  fi
  # nvm skips corepack, and newer Node releases no longer bundle it. Named only
  # when it was in use: `corepack enable` links pnpm, yarn, ... in the version's
  # bin to corepack's shims (corepack's own entry doesn't count), and the new
  # version has none that works.
  NODE_SHIMS=""
  for f in "$NVM_DIR/versions/node/$OLD_NODE/bin"/*; do
    [ -L "$f" ] && [ "${f##*/}" != corepack ] || continue
    case "$(readlink "$f")" in *node_modules/corepack/*) ;; *) continue ;; esac
    [ -e "$NEW_BIN/${f##*/}" ] || NODE_SHIMS="${NODE_SHIMS:+$NODE_SHIMS }${f##*/}"
  done
  if [ -n "$NODE_SHIMS" ]; then
    notice_later "Node: $OLD_NODE has corepack's shims ($NODE_SHIMS) and $NEW_NODE doesn't; nvm doesn't carry corepack. To put them back, run: (PATH=\"$NEW_BIN:\$PATH\"; npm install -g corepack && corepack enable)"
  fi
fi
if [ "$NODE_OK" -eq 1 ]; then
  # Globals stranded on an older installed version (what a run whose npm ran
  # under another Node left behind): the newest version older than the new one,
  # and only that one, so older ones and a newer major beside this one stay
  # quiet. Decided by comparison each run, so it repeats until they arrive or
  # that version goes. A notice, never a failure: `default` already resolved to
  # a version without them. It never prints a bulk carry-over, which would send a
  # broken link's name to the registry; a linked global gets `npm link` from its
  # own directory, never a registry install of its name.
  NODE_OTHER="" NODE_OTHER_KEY=-1 NODE_NEW_KEY="$(node_key "$NEW_NODE" || echo -1)"
  for d in "$NVM_DIR"/versions/node/v*; do
    v="${d##*/}"
    node_installed "$v" && k="$(node_key "$v")" || continue
    if [ "$k" -lt "$NODE_NEW_KEY" ] && [ "$k" -gt "$NODE_OTHER_KEY" ]; then NODE_OTHER="$v" NODE_OTHER_KEY="$k"; fi
  done
  if [ -n "$NODE_OTHER" ]; then
    lost="$(node_missing "$NODE_OTHER" "$NEW_NODE" installed | node_list)"
    links="$(node_missing "$NODE_OTHER" "$NEW_NODE" linked)"
    msg="" cmds=""
    [ -z "$lost" ] || msg=" Installed from the registry: $lost. Install each one you still want under $NEW_NODE: (PATH=\"$NEW_BIN:\$PATH\"; npm install -g <name>)."
    if [ -n "$links" ]; then
      while IFS= read -r n; do
        cmds="$cmds"$'\n'"  (cd $(node_quote "$(node_dir "$NODE_OTHER" "$n")") && PATH=\"$NEW_BIN:\$PATH\" npm link)"
      done <<EOF
$links
EOF
      msg="$msg Linked (npm link) to a project directory on this machine: $(printf '%s\n' "$links" | node_list). To link one under $NEW_NODE, run its line below; never npm install -g its name, which fetches whatever registry package has it."
    fi
    broken="$(node_globals "$NODE_OTHER" dangling | node_list)"
    [ -z "$msg" ] || [ -z "$broken" ] || msg="$msg $NODE_OTHER also has links (npm link) to directories that no longer exist, not offered: $broken."
    [ -z "$msg" ] || notice_later "Node: $NEW_NODE lacks npm globals that $NODE_OTHER has.$msg This is repeated on each run until they're under $NEW_NODE or $NODE_OTHER is uninstalled$cmds"
  fi
  if [ "$NODE_SYSTEM" -eq 1 ]; then
    notice_later "Node: nvm's default alias resolves to 'system', so shells outside nvm keep the system Node; left alone. $NEW_NODE is installed for the repo's .envrc"
  elif [ "$NODE_MOVE" -eq 0 ]; then
    :   # named above
  elif ! node_alias_is "$NEW_NODE" && ! nvm alias default "$NEW_NODE" >/dev/null; then
    fail_later "Node: couldn't point nvm's default alias at $NEW_NODE (it is $(node_alias || true))"
  elif [[ "$NODE_DEFAULT" =~ $NODE_EXACT_RE ]] && [ "v${NODE_DEFAULT#v}" = "$NEW_NODE" ]; then
    log "Node: nvm's default alias is already $NODE_DEFAULT"
  elif [ -z "$NODE_DEFAULT" ] || [[ "$NODE_DEFAULT" =~ $NODE_EXACT_RE ]]; then
    log "Node: nvm's default alias ${NODE_DEFAULT:-(none)} -> $NEW_NODE"
  else
    notice_later "Node: nvm's default alias was '$NODE_DEFAULT', not one exact version (a floating alias follows whatever nvm installs next); it now names the exact $NEW_NODE, which this script moves on each update"
  fi
fi
log "Node: now on $NEW_NODE ($NODE_RUNS)"

# ── 4. sf CLI ───────────────────────────────────────────────────────────────
# Update the `sf` that runs (the first on PATH), through the tool that installed
# it. Routing on whether an npm copy merely exists updated that copy even when a
# standalone install ran first, and then logged the standalone's unchanged
# version as "now". An npm install needs npm: `sf update` refuses it ("not
# updatable") while still exiting 0. `-ef` compares the files, so the npm bin
# symlink matches however PATH spells its directory (bash 3.2 has it).
RUN_SF="$(command -v sf 2>/dev/null || true)"
# `|| true`: a plain assignment from a failing npm would end the script here
# under `set -e`. With no prefix there is no npm copy to match, so NPM_SF stays
# empty rather than becoming `/bin/sf` (on Linux often the same file as a
# system /usr/bin/sf).
NPM_PREFIX="$(npm prefix -g 2>/dev/null || true)"
NPM_SF=""
if [ -n "$NPM_PREFIX" ]; then NPM_SF="$NPM_PREFIX/bin/sf"; fi
# Homebrew's sf formula is an npm package too, so `sf update` refuses it; step 1's
# `brew upgrade --formula` is its update. Its opt path names the formula's file
# whether or not it is installed (`-ef` is then false).
HB_SF=""
# Step 1 already needs brew; the guard is for the step-4 test harness, which has none.
if command -v brew >/dev/null 2>&1; then
  HB_PREFIX="$(brew --prefix sf 2>/dev/null || true)"
  if [ -n "$HB_PREFIX" ]; then HB_SF="$HB_PREFIX/bin/sf"; fi
fi
if [ -z "$RUN_SF" ]; then
  warn "sf not found on PATH for $NEW_NODE — installing"
  npm install -g @salesforce/cli@latest || fail_later "sf CLI install failed — try: npm install -g @salesforce/cli@latest"
elif [ -n "$NPM_SF" ] && [ "$RUN_SF" -ef "$NPM_SF" ]; then
  log "sf CLI: npm install -g @salesforce/cli@latest (was $(sf --version 2>/dev/null | head -1 | cut -d' ' -f1))"
  npm install -g @salesforce/cli@latest || fail_later "sf CLI update failed — try: npm install -g @salesforce/cli@latest"
  log "sf CLI: now $(sf --version 2>/dev/null | head -1 | cut -d' ' -f1)"
elif [ -n "$HB_SF" ] && [ "$RUN_SF" -ef "$HB_SF" ]; then
  log "sf CLI: Homebrew install at $RUN_SF — upgraded by step 1's brew upgrade when that succeeds (and sf isn't pinned), now $(sf --version 2>/dev/null | head -1 | cut -d' ' -f1)"
else
  log "sf CLI: installer-based install at $RUN_SF — sf update"
  sf update || fail_later "sf update failed"
fi
# Name every other `sf` on PATH: no update above reaches it, so it drifts in
# version, and it runs instead whenever PATH puts it first. One standalone or
# Homebrew copy for shells outside the repo is a supported setup (validate_setup
# passes it while its version matches), but it still needs its own update.
# Listed once each by file, not by spelling, so a directory PATH repeats, or
# reaches through a symlink, still counts once.
OTHER_SF=""   # one path per line
RUN_SF="$(command -v sf 2>/dev/null || true)"
while IFS= read -r p; do
  [ -n "$p" ] || continue
  if [ -n "$RUN_SF" ] && [ "$p" -ef "$RUN_SF" ]; then continue; fi
  SEEN=0
  while IFS= read -r q; do
    if [ -n "$q" ] && [ "$p" -ef "$q" ]; then SEEN=1; fi
  done <<LISTED
$OTHER_SF
LISTED
  if [ "$SEEN" = 0 ]; then OTHER_SF="$OTHER_SF$p
"; fi
done <<FOUND
$(type -ap sf 2>/dev/null || true)
FOUND
if [ -n "$OTHER_SF" ]; then
  OTHER_SHOWN="$(printf '%s' "$OTHER_SF" | tr '\n' ' ')"
  HB_NOTE=""
  while IFS= read -r p; do
    if [ -n "$p" ] && [ -n "$HB_SF" ] && [ "$p" -ef "$HB_SF" ]; then
      HB_NOTE="the Homebrew one ($p) is upgraded by step 1's brew upgrade when that succeeds (and sf isn't pinned), and its bottle can trail npm's latest by days; "
    fi
  done <<LISTED
$OTHER_SF
LISTED
  warn "sf CLI: other copies on PATH were not updated by this step: ${OTHER_SHOWN% } — ${HB_NOTE}update a standalone one with \`<its path> update\`, and another npm copy with \`npm install -g @salesforce/cli\` under the Node that owns it (dev-environment-setup.md, Troubleshooting → More than one \`sf\` install)"
fi

# ── 5. CCI (pipx) ───────────────────────────────────────────────────────────
# Re-bootstrap pipx under $PY_TARGET first. A Python patch bump can break the
# existing pipx script's shebang (it pointed at the old patch's python3, which
# may have been uninstalled). `command -v pipx` would still succeed in that
# case but invocations would fail with a broken interpreter. Reinstalling pipx
# under the current target Python (idempotent) repairs this proactively.
log "pipx: refresh under Python $PY_TARGET"
"$PY_TARGET_BIN" -m pip install --user --upgrade pipx
# Rewrite pipx's own scripts in ~/.local/bin (pipx, userpath, the argcomplete
# helpers) for this patch. Every 3.13 patch shares ~/.local/lib/python3.13, so an
# upgrade that finds them current leaves their shebangs on the old patch, and
# uninstalling that patch would break them.
"$PY_TARGET_BIN" -m pip install --user --force-reinstall --no-deps --quiet pipx userpath argcomplete \
  || fail_later "couldn't rewrite pipx's scripts in ~/.local/bin for Python $PY_TARGET"
"$PY_TARGET_BIN" -m pipx ensurepath >/dev/null 2>&1 || true

# Pin pipx invocation to the target Python so subsequent calls aren't subject
# to PATH ordering surprises or shebang breakage from previous patch installs.
# We never invoke bare `pipx` after this point, so no PATH check is needed —
# this works even from a minimal env where ~/.local/bin isn't yet on PATH.
PIPX=( "$PY_TARGET_BIN" -m pipx )

CCI_VENV="$("${PIPX[@]}" environment --value PIPX_LOCAL_VENVS)/cumulusci" \
  || die "couldn't resolve pipx's venv directory (pipx environment --value PIPX_LOCAL_VENVS)"

# The Python patch CCI's venv actually runs, or empty if it's missing or broken.
cci_python() {
  "$CCI_VENV/bin/python" -c 'import platform, ssl; print(platform.python_version())' 2>/dev/null || true
}

# The packages pipx records as injected into CCI's venv, one per line: with
# `repo`, the ones the repo had people inject (setuptools, PyYAML from the old
# gate-script hints, and the robot/requirements.txt names); with `other`, the
# rest, which are the owner's; with `source`, a line when CCI
# itself was installed from something other than PyPI's cumulusci, or with pip
# arguments (it prints no spec or arguments: they can hold credentials).
# This script and the guides injected the repo's with `pipx inject` before pipx
# 1.21. From 1.21 on, pipx pins every recorded injection at its installed version
# while it upgrades or reinstalls CCI, and checks each against CCI's own
# requirements. CCI 4.11.0 declares selenium<4 and SeleniumLibrary<6, so while
# the repo's selenium 4 and SeleniumLibrary 6 are recorded, every upgrade,
# reinstall and inject fails (an upgrade walks back through old CCI releases
# first); a recorded setuptools<71 from an old guide fails the same way. So this
# step records nothing: it installs its packages with the venv's own pip.
recorded_injections() {
  "$PY_TARGET_BIN" - "$1" "$CCI_VENV/pipx_metadata.json" "$REPO_ROOT/robot/requirements.txt" <<'PY'
import json, re, sys
mode, metadata, requirements = sys.argv[1:4]
def canon(name):
    return re.sub(r"[-_.]+", "-", name).lower()
try:
    with open(metadata, encoding="utf-8") as f:
        record = json.load(f)
    injected = record.get("injected_packages") or {}
    main = record.get("main_package") or {}
    if not isinstance(main, dict):
        main = {}
except (OSError, ValueError, AttributeError):
    sys.exit(0)
if mode == "source":
    spec = str(main.get("package_or_url") or "cumulusci")
    if main.get("pip_args") or not re.fullmatch(r"\s*cumulusci\s*(\[[^\]]*\])?\s*([<>=!~][^@]*)?", spec, re.I):
        print("custom")
    sys.exit(0)
wanted = {"setuptools", "pyyaml"}  # CCI requires PyYAML: uninject keeps it installed
with open(requirements, encoding="utf-8") as f:
    for line in f:
        m = re.match(r"\s*([A-Za-z0-9][A-Za-z0-9._-]*)", line.split("#", 1)[0])
        if m:
            wanted.add(canon(m.group(1)))
for name in sorted(injected):
    if (canon(name) in wanted) == (mode == "repo"):
        print(name)
PY
}

cci_reinstall() {
  log "CCI: reinstalling under Python $PY_TARGET"
  # `pipx reinstall` rebuilds the venv on the new interpreter and keeps injected
  # packages. `pipx install --force --python` doesn't: pipx 1.17 ignores --python
  # with --force and rebuilds the venv in place, still linked to the old patch.
  # Test the venv directory, not `pipx list`: that exits 1 when any venv is
  # broken, and omits a venv whose interpreter is gone, which is this case.
  if [ -d "$CCI_VENV" ]; then
    # pipx 1.21+ won't reinstall a venv an older pipx recorded ("this record has
    # no preinstall history") until told it was installed without --preinstall,
    # which neither this script nor the installation guide uses. Older pipx has
    # no such flag. Read the help into a variable: `| grep -q` under pipefail can
    # fail on a match when grep closes the pipe early.
    local reinstall_help assume=()
    reinstall_help="$("${PIPX[@]}" reinstall --help 2>/dev/null || true)"
    case "$reinstall_help" in *--assume-no-preinstalls*) assume=(--assume-no-preinstalls) ;; esac
    CCI_REINSTALLED=1
    "${PIPX[@]}" reinstall ${assume[@]+"${assume[@]}"} cumulusci --python "$PY_TARGET_BIN" \
      || die "pipx couldn't reinstall CCI — see docs/guides/dev-environment-setup.md (pipx can't upgrade, reinstall or inject into CumulusCI). Once it works, run pipx upgrade cumulusci, then put the repo's packages back: pipx runpip cumulusci install \"setuptools>=75.4\" -r \"$REPO_ROOT/robot/requirements.txt\""
  else
    "${PIPX[@]}" install cumulusci --python "$PY_TARGET_BIN" \
      || die "pipx couldn't install CCI — see docs/guides/local-installation.md (Step 7 — Install CumulusCI)"
  fi
  [ "$(cci_python)" = "$PY_TARGET" ] \
    || die "CCI's venv isn't running Python $PY_TARGET after the reinstall — see docs/guides/dev-environment-setup.md (pipx venv broken after Python patch bump)"
}

# Stop recording the repo's packages as injections before pipx touches the venv
# (see recorded_injections). On pipx 1.21+ uninjecting keeps a package CCI
# requires installed (setuptools, PyYAML, selenium, SeleniumLibrary) and removes
# the rest; older pipx removes them all, and the upgrade or reinstall restores
# CCI's own. The install below puts the repo's back, unrecorded. Uninject runs
# the venv's own Python, so when that is gone neither it nor a reinstall (which
# replays the recorded pins) can work: remove the venv instead, and the step
# below installs CCI afresh. Other packages injected into it are named, for the
# owner to put back, and pipx's record of them is copied out first. A Python
# that is there but won't start is left for the owner to repair.
REPO_INJECTED=""
CCI_REINSTALLED=0
if [ -d "$CCI_VENV" ]; then
  REPO_INJECTED="$(recorded_injections repo)" \
    || die "couldn't read pipx's record of CCI's injections ($CCI_VENV/pipx_metadata.json) against robot/requirements.txt"
fi
if [ -n "$REPO_INJECTED" ]; then
  # Whether the interpreter runs at all, not cci_python(): uninject needs only
  # that, and a venv whose Python runs but can't import ssl must keep the
  # owner's injections (the reinstall below repairs it).
  if "$CCI_VENV/bin/python" -c pass >/dev/null 2>&1; then
    log "CCI: no longer recording the repo's packages as pipx injections: $(printf '%s' "$REPO_INJECTED" | paste -sd ' ' -)"
    # shellcheck disable=SC2086  # one package name per word
    "${PIPX[@]}" uninject cumulusci $REPO_INJECTED \
      || die "couldn't uninject the repo's packages from CCI's venv, and pipx can't upgrade or reinstall CCI while they're recorded — see docs/guides/dev-environment-setup.md (pipx can't upgrade, reinstall or inject into CumulusCI). If some were removed, put them back: pipx runpip cumulusci install \"setuptools>=75.4\" -r \"$REPO_ROOT/robot/requirements.txt\""
  elif [ -e "$CCI_VENV/bin/python" ]; then
    # -e follows the symlinks: a dangling link to an uninstalled patch fails it.
    die "CCI's venv Python ($CCI_VENV/bin/python) is there but won't start, so pipx can neither uninject nor reinstall it. Repair it (for a pyenv build, pyenv install --force <its patch>), then run this again — see docs/guides/dev-environment-setup.md (pipx can't upgrade, reinstall or inject into CumulusCI)"
  else
    OTHER_INJECTED="$(recorded_injections other)" \
      || die "couldn't read pipx's record of CCI's injections ($CCI_VENV/pipx_metadata.json)"
    CCI_SOURCE="$(recorded_injections source)" \
      || die "couldn't read pipx's record of CCI ($CCI_VENV/pipx_metadata.json)"
    # A fresh install would be PyPI's cumulusci, replacing a fork or a private
    # index's build; and replaying the recorded pip arguments here could pass on
    # credentials. Leave that venv for its owner to reinstall from its spec.
    [ -z "$CCI_SOURCE" ] \
      || die "CCI's venv Python is gone, and CCI was installed from a source other than PyPI's cumulusci, or with pip arguments (main_package in $CCI_VENV/pipx_metadata.json). Not replacing it with PyPI's: reinstall it from that spec, then run this again — see docs/guides/dev-environment-setup.md (pipx can't upgrade, reinstall or inject into CumulusCI)"
    # The record goes with the venv: CCI's own install spec and pip arguments,
    # and the versions, extras and sources of what was injected. Keep a private
    # copy (pip arguments can name an index with credentials).
    CCI_RECORD_COPY="$HOME/pipx-backup-cumulusci-metadata-$(date +%Y%m%d-%H%M%S).json"
    ( umask 077 && cp "$CCI_VENV/pipx_metadata.json" "$CCI_RECORD_COPY" ) \
      || die "couldn't copy pipx's record of CCI ($CCI_VENV/pipx_metadata.json) to $CCI_RECORD_COPY before removing its venv"
    log "CCI: its venv's Python is gone and pipx can't reinstall it with the repo's packages recorded — removing it to install afresh (pipx's record is copied to $CCI_RECORD_COPY)"
    "${PIPX[@]}" uninstall cumulusci \
      || die "couldn't remove CCI's broken venv — see docs/guides/dev-environment-setup.md (pipx can't upgrade, reinstall or inject into CumulusCI)"
    [ -z "$OTHER_INJECTED" ] \
      || notice_later "CCI was installed afresh, without what you had injected into it: $(printf '%s' "$OTHER_INJECTED" | paste -sd ' ' -). pipx's record of them (versions, extras, sources) is copied to $CCI_RECORD_COPY. Put back the ones you use with: pipx runpip cumulusci install <package> (pipx 1.21+ refuses pipx inject while the Robot pins are installed; pipx doesn't keep what runpip installs, so repeat it after any reinstall). runpip doesn't put their commands on your PATH: for any that were (injected with --include-apps, --include-deps or --include-resources-from; the copy shows which), link each: ln -s \"$CCI_VENV/bin/<command>\" \"\$(pipx environment --value PIPX_BIN_DIR)/\""
  fi
fi

# Decide on the venv's real interpreter, not on whether this run bumped Python,
# so a re-run after a failed reinstall repairs it.
if [ "$PY_UPGRADED" -eq 1 ] || [ "$(cci_python)" != "$PY_TARGET" ]; then
  cci_reinstall
  # A reinstall installs the spec pipx recorded, so an install pinned to one
  # version (cumulusci==4.10.1) stays on it: upgrade now, as the other branch
  # does every run, rather than on the next run. A fresh install is already the
  # newest, and a failure here leaves CCI working on the new Python at its old
  # version.
  if [ "$CCI_REINSTALLED" -eq 1 ]; then
    log "CCI: upgrading after the reinstall"
    "${PIPX[@]}" upgrade cumulusci \
      || fail_later "pipx couldn't upgrade CCI after reinstalling it: it works on Python $PY_TARGET at its old version — see docs/guides/dev-environment-setup.md (pipx can't upgrade, reinstall or inject into CumulusCI)"
  fi
else
  log "CCI: upgrade in place"
  if ! "${PIPX[@]}" upgrade cumulusci; then
    warn "pipx upgrade failed — reinstalling"
    cci_reinstall
  fi
fi

# The repo's packages, installed with the venv's own pip (`pipx runpip`), not
# `pipx inject` (see recorded_injections). pip records nothing for pipx to pin.
#
# setuptools>=75.4: modern CCI 4.8+ with snowfakery 4.x requires it. The
# historical `<71` pin is incompatible — see docs/guides/local-installation.md,
# "Step 7 — Install CumulusCI" (Note on setuptools). CI
# (.github/workflows/prepare-rlm-org.yml) pins CCI 4.11.0 with the same uncapped
# setuptools>=75.4; the old `<77` cap was only needed for CCI 4.8.1.
#
# robot/requirements.txt: CCI 4.11.0 declares selenium<4 and SeleniumLibrary<6,
# and `pipx upgrade` above re-resolves CCI's requirements, so it moves them down
# (selenium 3.141.0). That pin is for CCI's own Salesforce Robot library, which
# this repo doesn't use. The repo's suites need selenium 4 (they build drivers
# with Service), and selenium 3 fails under urllib3 2. CI's build already runs
# CCI 4.11.0 with robot/requirements.txt. Re-apply those pins here:
# validate_setup floor-checks only selenium, so a SeleniumLibrary left on 5.x
# would pass it silently. pip installs them and prints "ERROR: pip's dependency
# resolver ... incompatible" for the two pins: expected, and it exits 0.
log "CCI: installing setuptools>=75.4 and robot/requirements.txt (pip's warning that CCI requires selenium<4 and SeleniumLibrary<6 is expected)"
"${PIPX[@]}" runpip cumulusci install "setuptools>=75.4" -r "$REPO_ROOT/robot/requirements.txt" \
  || fail_later "couldn't install the repo's packages into CCI's venv — run: pipx runpip cumulusci install \"setuptools>=75.4\" -r \"$REPO_ROOT/robot/requirements.txt\" (validate_setup only flags selenium below 4.10)"


# ── 6. sf plugins ───────────────────────────────────────────────────────────
log "sf plugins: update"
sf plugins update || fail_later "sf plugins update failed"

# Rebuild a venv on pyenv's $PY_TARGET when it runs another Python, or one not
# built from pyenv's directory, carrying the packages it holds over. Both the
# patch and the base matter: a venv on Homebrew's python@3.13 passes a patch
# check while the two happen to match, then breaks or drifts when they don't.
# pyvenv.cfg's `home` names the base; resolved directories are compared so a
# symlinked PYENV_ROOT still matches. LABEL starts every message.
PY_TARGET_BASE="$(cd "$(dirname "$PY_TARGET_BIN")" && pwd -P)"
venv_home() { sed -n 's/^home *= *//p' "$1/pyvenv.cfg" 2>/dev/null | head -1 || true; }
# A process started from the venv is running (a ./tui-cci session in another
# worktree, a gate run). Clearing or upgrading packages under it breaks its next
# import, so neither happens while this is true. It sees processes started by the
# venv's path, which is how tui-cci and the gate start theirs; one started from
# an activated shell as plain `python` isn't. pgrep takes a regex, so the path is
# escaped for `(`, `+`, `[` … in it to match literally.
venv_in_use() {
  pgrep -f -- "$(printf '%s' "$1/bin/" | sed 's/[][\\.*^$+?(){}|]/\\&/g')" >/dev/null 2>&1
}
venv_base() {
  local home
  home="$(venv_home "$1")"
  if [ -n "$home" ]; then (cd "$home" 2>/dev/null && pwd -P) || true; fi
}
refresh_venv() {
  local venv="$1" label="$2" version home keep lost="" req rebuild=1
  version="$("$venv/bin/python" -c 'import platform; print(platform.python_version())' 2>/dev/null || true)"
  home="$(venv_home "$venv")"
  if [ "$version" = "$PY_TARGET" ] && [ "$(venv_base "$venv")" = "$PY_TARGET_BASE" ]; then
    return 0
  fi
  # Returns 1 when it's left for being in use, so the caller makes no other
  # change to it either.
  if venv_in_use "$venv"; then
    fail_later "$label: $venv needs a rebuild onto Python $PY_TARGET (it's on ${version:-an unusable Python}), but a process is running from it — left; rerun once it has exited"
    return 1
  fi
  # --clear empties the whole venv, so list what it holds first.
  keep="$(mktemp "${TMPDIR:-/tmp}/venv-packages.XXXXXX")"
  if ! gate_python --carry-over "$venv" >"$keep"; then
    if [ -n "$version" ]; then
      # It still runs, so clearing it would destroy what can't be listed for
      # nothing. Leave it on its old patch.
      fail_later "$label: couldn't list the packages in $venv — left on Python $version from ${home:-an unknown base} instead of rebuilding it; rerun once the cause is fixed"
      rebuild=0
    else
      fail_later "$label: couldn't list the packages in $venv, and its Python is gone — rebuilt without them; reinstall any you need"
    fi
  fi
  if [ "$rebuild" -eq 1 ]; then
    log "$label: rebuilding $venv on pyenv's Python $PY_TARGET (was ${version:-unusable} from ${home:-an unknown base})"
    "$PY_TARGET_BIN" -m venv --clear "$venv"
    # If the new venv still doesn't record pyenv's directory (a framework build
    # can name Python.framework instead), say so rather than rebuild every run.
    [ "$(venv_base "$venv")" = "$PY_TARGET_BASE" ] \
      || fail_later "$label: rebuilt $venv, but its pyvenv.cfg home ($(venv_home "$venv")) still isn't $PY_TARGET_BASE, so every run will rebuild it; see docs/guides/dev-environment-setup.md (Troubleshooting)"
    if [ -s "$keep" ]; then
      log "$label: reinstalling the $(wc -l <"$keep" | tr -d ' ') package(s) it held"
      # All at once first. pip resolves a requirements file all-or-nothing,
      # so on failure go one at a time, retrying a pin that won't install on
      # this Python unpinned, and lose only what really can't come back.
      if ! "$venv/bin/python" -m pip install -r "$keep"; then
        # fd 3, so a pip that reads stdin can't swallow the rest of the list.
        while IFS= read -r req <&3; do
          case "$req" in
            "") continue ;;
            "-e "*) "$venv/bin/python" -m pip install -e "${req#-e }" && continue ;;
            *) "$venv/bin/python" -m pip install "$req" && continue
               case "$req" in
                 *==*) "$venv/bin/python" -m pip install "${req%%==*}" && continue ;;
               esac ;;
          esac
          lost="${lost:+$lost, }$req"
        done 3<"$keep"
        [ -z "$lost" ] \
          || fail_later "$label: these didn't come back: $lost (full list: $keep)"
      fi
    fi
  fi
  [ -n "$lost" ] || rm -f "$keep"
}

# ── 7. Gate interpreter (<main checkout>/.venv) ─────────────────────────────
# scripts/ai/pr_gate.py, the loop Stop hook and validate_setup's "Gate
# interpreter" check all run under <main checkout>/.venv. gate_python.py
# resolves and probes it for every one of them, so this step asks it too
# rather than restating where the venv lives. Like the pipx venv, its python
# is a symlink into one pyenv patch dir, so it's rebuilt when it isn't on
# $PY_TARGET (this also covers a symlink broken by an uninstalled patch). Then
# pr_gate.py's requirements are reinstalled, which picks up any DEPS change. Only
# an existing venv is managed: creating it is a setup step (local-installation.md,
# Step 6). A $RLM_GATE_PYTHON override is someone else's to manage, but it is
# still probed. Whichever venv is the gate interpreter must end up usable:
# validate_setup only warns about it, so a failure here fails the script
# (after validate_setup has run) instead of ending in "Done".
GATE_FAILED=""
if [ -n "${RLM_GATE_PYTHON:-}" ]; then
  log "Gate interpreter: \$RLM_GATE_PYTHON is set ($RLM_GATE_PYTHON) — probing it, not managing it"
  gate_python >/dev/null || GATE_FAILED="\$RLM_GATE_PYTHON ($RLM_GATE_PYTHON) can't run every pr_gate.py check"
elif ! GATE_VENV="$(gate_python --default-venv)"; then
  warn "Gate interpreter: $REPO_ROOT is not a git checkout — skipping"
elif [ -d "$GATE_VENV" ]; then
  if ! refresh_venv "$GATE_VENV" "Gate interpreter"; then
    : # in use and due a rebuild: left untouched, and the failure is already recorded
  elif venv_in_use "$GATE_VENV"; then
    # Current, but a gate run is using it: `pip install --upgrade` could replace a
    # package under that run, so its requirements wait for the next run.
    fail_later "Gate interpreter: a process is running from $GATE_VENV — its pr_gate.py requirements weren't reinstalled; rerun once it has exited"
  else
    log "Gate interpreter: installing pr_gate.py requirements into $GATE_VENV"
    # One stage at a time, CumulusCI first: its 4.11.0 metadata caps seleniumlibrary and
    # selenium below what the Robot packages need, so one combined install cannot resolve
    # (the same order as prepare-rlm-org.yml and the Docker image; pip's closing conflict
    # warning is expected). On an existing venv stage 1 downgrades the Robot stack to satisfy
    # those caps and stage 2 puts it back, so a failed stage 2 leaves the downgraded stack;
    # rerun once the cause is fixed (the same trade-off prepare-rlm-org.yml accepts). Globbing
    # is off around the unquoted expansion so a spec with extras cannot be pathname-expanded;
    # one requirement per line, split into pip arguments.
    gate_failed_stage=""
    set -f
    for stage in 1 2; do
      # shellcheck disable=SC2046
      if ! "$GATE_VENV/bin/python" -m pip install --upgrade \
          $("$GATE_VENV/bin/python" "$REPO_ROOT/scripts/ai/pr_gate.py" --requirements --all --stage "$stage"); then
        gate_failed_stage="$stage"
        break
      fi
    done
    set +f
    if [ -n "$gate_failed_stage" ]; then
      GATE_FAILED="pip install of stage $gate_failed_stage (1 = CumulusCI, 2 = Robot packages) into $GATE_VENV failed"
    # The same probe the Stop hook and validate_setup run: every pr_gate.py
    # dependency imports, and the Python is new enough for every check.
    elif ! gate_python >/dev/null; then
      GATE_FAILED="$GATE_VENV still can't run every pr_gate.py check"
    fi
  fi
else
  log "Gate interpreter: $GATE_VENV not found — create it per docs/guides/local-installation.md (Step 6)"
fi
[ -z "$GATE_FAILED" ] || warn "Gate interpreter: $GATE_FAILED — see docs/guides/dev-environment-setup.md (Troubleshooting)"

# ── 8. Build-harness TUI venvs (<checkout>/.harness/tui-venv) ───────────────
# ./tui-cci creates its venv once and never rebuilds it, so it stays on the
# Python patch it was made with, and uninstalling that patch breaks it (tui-cci
# then misreports it as "Python < 3.11"). Each checkout of this repository,
# main or worktree, has its own, so every one gets the gate venv's treatment.
# tui-cci reinstalls its own requirements on its next run if any are missing.
TUI_SEEN=0
while IFS= read -r wt <&4; do
  [ -d "$wt/.harness/tui-venv" ] || continue
  TUI_SEEN=$((TUI_SEEN + 1))
  refresh_venv "$wt/.harness/tui-venv" "TUI venv" || true  # in use: recorded, left
done 4< <(git -C "$REPO_ROOT" worktree list --porcelain 2>/dev/null | sed -n 's/^worktree //p')
log "TUI venv: $TUI_SEEN found, each on pyenv's Python $PY_TARGET unless a warning above says otherwise"

# Other pipx apps are the owner's, so only name the ones on a superseded patch of
# this line: they break when that patch is uninstalled. An app kept on another
# line (3.12, 3.14) or a non-pyenv Python is a choice, not stale. Repeated
# before "Done".
for v in "$(dirname "$CCI_VENV")"/*/; do
  v="${v%/}"
  [ -f "$v/pyvenv.cfg" ] || continue
  [ "$(venv_base "$v")" = "$PY_TARGET_BASE" ] && continue
  v_home="$(venv_home "$v")"
  case "$v_home" in */versions/"$PY_LINE".*) ;; *) continue ;; esac
  notice_later "pipx app $(basename "$v") is on ${v_home:-an unknown Python}, not $PY_TARGET. Before uninstalling that Python: pipx reinstall $(basename "$v") --python \"$PY_TARGET_BIN\" (add --assume-no-preinstalls if pipx says the record has no preinstall history)"
done

# pipx's shared venv holds the pip every pipx venv uses for installs, injects and
# upgrades. pipx builds it on whichever Python first ran pipx and rebuilds it only
# once that Python is gone, so nothing above moves it (`pipx upgrade-shared` only
# upgrades pip in place). Each venv's pipx_shared.pth names the shared venv's
# lib/pythonX.Y, so a rebuild on another line leaves it pointing at nothing. The
# fix depends on whether the old Python must stay, so it's only named here. An app
# kept on another line always loads pip from another lib (there's one shared venv),
# so only a missing directory is named for it.
PIPX_SHARED="$("${PIPX[@]}" environment --value PIPX_SHARED_LIBS 2>/dev/null || true)"
SHARED_DOC="docs/guides/dev-environment-setup.md (pipx's shared venv is on another Python)"
if [ -f "$PIPX_SHARED/pyvenv.cfg" ] && [ "$(venv_base "$PIPX_SHARED")" != "$PY_TARGET_BASE" ]; then
  notice_later "pipx's shared venv (the pip every pipx app uses) is on $(venv_home "$PIPX_SHARED"), not $PY_TARGET, and no pipx command moves it while that Python is installed. Don't uninstall that Python before reading $SHARED_DOC"
fi
for v in "$(dirname "$CCI_VENV")"/*/; do
  v="${v%/}"
  for pth in "$v"/lib/python*/site-packages/pipx_shared.pth; do
    [ -f "$pth" ] || continue
    shared_site="$(head -1 "$pth")"
    own_lib="$(basename "$(dirname "$(dirname "$pth")")")"  # pythonX.Y
    if [ ! -d "$shared_site" ]; then
      notice_later "pipx app $(basename "$v") loads pip from $shared_site, which doesn't exist, so pipx inject and upgrade fail for it. See $SHARED_DOC"
    elif [ "$own_lib" = "python$PY_LINE" ] && [ "$(basename "$(dirname "$shared_site")")" != "$own_lib" ]; then
      notice_later "pipx app $(basename "$v") runs $own_lib but loads pip from $shared_site, another Python's site-packages. It works now, but loses pip once the shared venv is rebuilt. See $SHARED_DOC"
    fi
  done
done

# ── 9. Verify ───────────────────────────────────────────────────────────────
log "Running validate_setup"
cci task run validate_setup || fail_later "validate_setup failed (output above)"

[ -z "$GATE_FAILED" ] || STEP_FAILED+=("Gate interpreter: $GATE_FAILED, so the local gate (scripts/ai/pr_gate.py) can't run all its checks")
finish_run
