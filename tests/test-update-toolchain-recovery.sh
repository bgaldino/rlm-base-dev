#!/bin/bash
# Integration test for scripts/bash/update-toolchain.sh step 5 (CumulusCI under pipx):
# runs the step, as the script holds it, against real pipx in a throwaway PIPX_HOME and
# HOME. Your own CumulusCI, pipx, pyenv Pythons and shell files are not touched.
# tests/toolchain/test_update_toolchain_cci.py covers the same logic offline with a stub pipx; this
# checks it against what pipx really does. Not run by pr_gate (network, ~10 min): run it
# after changing step 5, and on each workstation you want to vouch for.
#
#   bash tests/test-update-toolchain-recovery.sh [path/to/rlm-base-dev]   (default: this checkout)
#
# Scenarios (each prints PASS or FAIL; exit 1 if any fails):
#   A  unknown preinstall history: a venv an older pipx built on cumulusci==4.10.1, with
#      the Robot pins recorded as injections, reinstalled under the newest pipx (a Python
#      patch bump); it must end on the newest CumulusCI with the pins kept, unrecorded
#   B  shared pip missing: pipx's shared venv removed, then a normal run
#   C  Python there but won't start: the venv's interpreter is not executable
#   D  backup fails: the venv's Python is gone and the record can't be copied
#   E  Python gone, backup works: fresh install, private copy of the record, notice
#   F  Python gone, CumulusCI installed with pip arguments: stops, nothing replaced
# Needs: macOS, pyenv with a 3.13 patch, network to PyPI, ~1 GB free in $TMPDIR.
# A uv on PATH is ignored: the test pins pipx to its pip backend, so the script on a
# uv-backed pipx is not covered by this test. In the one run observed with a real uv on
# PATH, the step itself ended with no failed steps; only B's pip-only checks failed.
set -uo pipefail
R="${1:-$(cd "$(dirname "$0")/.." && pwd)}"
R="$(cd "$R" && pwd)"
[ -f "$R/scripts/bash/update-toolchain.sh" ] || { echo "not a rlm-base-dev checkout: $R"; exit 2; }
command -v pyenv >/dev/null || { echo "needs pyenv with a 3.13 patch"; exit 2; }

# Every pipx location comes from the sandbox: none of yours may be inherited.
unset PIPX_HOME PIPX_BIN_DIR PIPX_MAN_DIR PIPX_SHARED_LIBS PIPX_COMPLETION_DIR \
      PIPX_GLOBAL_HOME PIPX_GLOBAL_BIN_DIR PIPX_GLOBAL_MAN_DIR PIPX_DEFAULT_PYTHON \
      PIPX_DEFAULT_BACKEND
# The step runs with a sandbox HOME, which hides a per-user pip config (a corporate
# index or proxy): hand the first one pip would read to every pip in the sandbox.
if [ -z "${PIP_CONFIG_FILE:-}" ]; then
  for f in "$HOME/Library/Application Support/pip/pip.conf" "$HOME/.config/pip/pip.conf" "$HOME/.pip/pip.conf"; do
    [ -f "$f" ] && { export PIP_CONFIG_FILE="$f"; break; }
  done
fi
L="$(mktemp -d "${TMPDIR:-/tmp}/step5-verify.XXXXXX")"
LREAL="$(cd "$L" && pwd -P)"
setup_failed() { echo "setup failed: $1 (sandbox kept: $L)"; exit 3; }
PY="$(pyenv prefix "$(pyenv latest 3.13)")/bin/python3"
PYV="$("$PY" -c 'import platform; print(platform.python_version())')"
echo "sandbox: $L   python: $PYV"
# pipx builds a new venv with uv rather than pip when it finds a uv that runs (on PATH,
# or bundled with pipx) and PIPX_DEFAULT_BACKEND (unset above) names none. Measured with
# a stand-in uv first on PATH: pipx 1.18.11 and 1.22.0 each called it to build a venv. A
# uv venv has no $PIPX_HOME/shared and no pip for `pipx runpip`, so B's checks would fail
# with the step itself fine. Every scenario runs pip-backed: drop each PATH directory
# holding a uv (after pyenv's last use, as it can share one), check the tools the test
# and the step call are still found, and stop if the new pipx still picks uv.
NO_UV_PATH=""
while IFS= read -r d; do
  if [ -n "$d" ] && [ -f "$d/uv" ] && [ -x "$d/uv" ]; then echo "   ignoring the uv in $d"
  elif [ -n "$d" ]; then NO_UV_PATH="${NO_UV_PATH:+$NO_UV_PATH:}$d"; fi
done <<EOF
$(printf '%s\n' "$PATH" | tr ':' '\n')
EOF
[ -n "$NO_UV_PATH" ] || setup_failed "PATH is empty once the directories holding a uv are dropped"
export PATH="$NO_UV_PATH"
for tool in cat chmod cp date dirname grep head ls mkdir mv paste rm stat; do
  command -v "$tool" >/dev/null || setup_failed "$tool is not on PATH once the directories holding a uv are dropped"
done
results=()
pass() { results+=("PASS  $1"); echo "  -> PASS"; }
fail() { results+=("FAIL  $1: $2"); echo "  -> FAIL: $2"; }

echo "== setup: pipx 1.18.11 (old) and the newest pipx, in their own venvs"
"$PY" -m venv "$L/pipx-old" && "$L/pipx-old/bin/pip" install -q "pipx==1.18.11" || setup_failed "pipx 1.18.11"
"$PY" -m venv "$L/pipx-new" && "$L/pipx-new/bin/pip" install -q --upgrade "pipx>=1.21" || setup_failed "the newest pipx"
echo "   new pipx: $("$L/pipx-new/bin/pipx" --version)"
mkdir -p "$L/home-probe"
backend="$(cd /tmp && PIPX_HOME="$L/probe" PIPX_BIN_DIR="$L/probe/bin" PIPX_MAN_DIR="$L/probe/man" HOME="$L/home-probe" \
  "$L/pipx-new/bin/python" -m pipx environment --value PIPX_RESOLVED_BACKEND 2>"$L/probe.err")"
[ "$backend" = pip ] || setup_failed "the new pipx would build venvs with '$backend', not pip: $(cat "$L/probe.err")"
"$PY" - "$R" > "$L/step5.sh" <<'PY'
import re, sys
t = open(sys.argv[1] + "/scripts/bash/update-toolchain.sh", encoding="utf-8").read()
print(re.search(r"^CCI_VENV=.*?(?=^# ── 6\.)", t, re.M | re.S).group(0))
PY
cat > "$L/run5.sh" <<EOF
set -euo pipefail
unset PIPX_DEFAULT_PYTHON
REPO_ROOT="$R"; PY_TARGET_BIN="$PY"; PY_TARGET="$PYV"; PY_UPGRADED="\${PY_UPGRADED:-0}"; STEP_FAILED=()
log() { printf '[update] %s\n' "\$*"; }; warn() { printf '[warn] %s\n' "\$*"; }
die() { printf '[fail] %s\n' "\$*"; exit 1; }
fail_later() { warn "\$*"; STEP_FAILED+=("\$*"); }; notice_later() { printf '[notice] %s\n' "\$*"; }
PIPX=( "$L/pipx-new/bin/python" -m pipx )
source "$L/step5.sh"
echo "STEP_FAILED=\${#STEP_FAILED[@]}"
EOF
# An old-pipx venv as the older guides left it: Robot pins and setuptools recorded as injections.
old_venv() {  # $1 = PIPX_HOME, $2 = interpreter to build it on, $3 = CumulusCI spec, $4.. = more install args
  PIPX_HOME="$1" PIPX_BIN_DIR="$1/bin" PIPX_MAN_DIR="$1/man" "$L/pipx-old/bin/pipx" install -q "${3:-cumulusci}" --python "$2" "${@:4}" >/dev/null &&
  PIPX_HOME="$1" PIPX_BIN_DIR="$1/bin" PIPX_MAN_DIR="$1/man" "$L/pipx-old/bin/pipx" inject -q cumulusci "setuptools>=75.4" >/dev/null &&
  PIPX_HOME="$1" PIPX_BIN_DIR="$1/bin" PIPX_MAN_DIR="$1/man" "$L/pipx-old/bin/pipx" inject -q --force cumulusci -r "$R/robot/requirements.txt" >/dev/null
}
run5() {  # $1 = PIPX_HOME, $2 = HOME, $3 = PY_UPGRADED, $4 = log
  (cd /tmp && PIPX_HOME="$1" PIPX_BIN_DIR="$1/bin" PIPX_MAN_DIR="$1/man" HOME="$2" PY_UPGRADED="$3" /bin/bash "$L/run5.sh" > "$4" 2>&1)
}
venv_state() {  # prints: cci-version selenium-version recorded-injections
  "$1/venvs/cumulusci/bin/python" - "$1/venvs/cumulusci/pipx_metadata.json" <<'PY'
import importlib.metadata as m, json, sys
rec = json.load(open(sys.argv[1]))["injected_packages"]
print(m.version("cumulusci"), m.version("selenium"), ",".join(sorted(rec)) or "-")
PY
}

echo "== A: unknown preinstall history, reinstalled under pipx 1.21"
H="$L/a"; mkdir -p "$L/home-a"
if old_venv "$H" "$PY" "cumulusci==4.10.1"; then
  echo "   before: $(venv_state "$H")"
  run5 "$H" "$L/home-a" 1 "$L/a.log"; rc=$?
  st="$(venv_state "$H" 2>/dev/null)"; echo "   after:  $st (exit $rc)"
  case "$rc/$st" in 0/4.10.1\ *) fail A "still on the recorded cumulusci==4.10.1 — see $L/a.log" ;;
    0/4.1[1-9]*\ 4.*\ -|0/[5-9]*\ 4.*\ -) pass A ;; *) fail A "see $L/a.log" ;; esac
else fail A "old pipx couldn't build the venv"; fi

echo "== B: pipx's shared venv missing, then a normal run"
mv "$H/shared" "$L/shared-aside" 2>/dev/null
run5 "$H" "$L/home-a" 0 "$L/b.log"; rc=$?
if [ "$rc" = 0 ] && [ -x "$H/shared/bin/python" ] && grep -q 'STEP_FAILED=0' "$L/b.log" \
   && PIPX_HOME="$H" "$L/pipx-new/bin/python" -m pipx runpip cumulusci --version >/dev/null 2>&1; then pass B
else fail B "see $L/b.log"; fi

echo "== C-E: a venv on a copied interpreter, so it can be broken without touching pyenv"
# Copy the interpreter's tree, not a link to it ("src/." follows a linked version
# directory), so the chmod and rm below can only reach the sandbox's copy.
copy_python() { mkdir "$1" && cp -a "$(dirname "$(dirname "$PY")")/." "$1/"; }
in_sandbox() { case "$("$PY" -c 'import os, sys; print(os.path.realpath(sys.argv[1]))' "$1")" in "$LREAL"/*) true ;; *) false ;; esac; }
copy_python "$L/pycopy"
H="$L/ce"
if ! in_sandbox "$L/pycopy/bin/python3"; then
  fail C-E "the copied interpreter resolves outside the sandbox; not breaking it"
elif old_venv "$H" "$L/pycopy/bin/python3"; then
  REAL="$("$PY" -c 'import os, sys; print(os.path.realpath(sys.argv[1]))' "$L/pycopy/bin/python3")"

  echo "== C: Python there but won't start"
  chmod 000 "$REAL"
  run5 "$H" "$L/home-a" 0 "$L/c.log"; rc=$?
  chmod 755 "$REAL"
  if [ "$rc" = 1 ] && grep -q "is there but won't start" "$L/c.log" && [ -f "$H/venvs/cumulusci/pipx_metadata.json" ]; then pass C
  else fail C "see $L/c.log"; fi

  rm -rf "$L/pycopy"   # now the venv's Python is gone

  echo "== D: Python gone, record can't be copied (HOME is a file)"
  : > "$L/home-is-a-file"
  run5 "$H" "$L/home-is-a-file" 0 "$L/d.log"; rc=$?
  if [ "$rc" = 1 ] && grep -q "couldn't copy pipx's record" "$L/d.log" && [ -f "$H/venvs/cumulusci/pipx_metadata.json" ]; then pass D
  else fail D "see $L/d.log"; fi

  echo "== E: Python gone, record copied, CCI installed afresh"
  mkdir -p "$L/home-e"
  run5 "$H" "$L/home-e" 0 "$L/e.log"; rc=$?
  copy="$(ls "$L"/home-e/pipx-backup-cumulusci-metadata-*.json 2>/dev/null | head -1)"
  st="$(venv_state "$H" 2>/dev/null)"; echo "   after:  $st (exit $rc)"
  mode="$( [ -n "$copy" ] && stat -f %Lp "$copy")"
  if [ "$rc" = 0 ] && [ "$mode" = 600 ] && case "$st" in 4.1[1-9]*\ 4.*\ -|[5-9]*\ 4.*\ -) true ;; *) false ;; esac; then pass E
  else fail E "exit $rc, copy mode '${mode:-none}', state '$st' — see $L/e.log"; fi
else fail C-E "old pipx couldn't build the venv on the copied interpreter"; fi

echo "== F: Python gone, CumulusCI installed with pip arguments"
copy_python "$L/pycopy-f"
H="$L/f"
if ! in_sandbox "$L/pycopy-f/bin/python3"; then
  fail F "the copied interpreter resolves outside the sandbox; not removing it"
elif old_venv "$H" "$L/pycopy-f/bin/python3" cumulusci --pip-args=--no-cache-dir; then
  rm -rf "$L/pycopy-f"
  mkdir -p "$L/home-f"
  run5 "$H" "$L/home-f" 0 "$L/f.log"; rc=$?
  if [ "$rc" = 1 ] && grep -q "Not replacing it with PyPI's" "$L/f.log" && ! grep -q -- '--no-cache-dir' "$L/f.log" \
     && [ -f "$H/venvs/cumulusci/pipx_metadata.json" ] && [ -z "$(ls "$L/home-f")" ]; then pass F
  else fail F "see $L/f.log"; fi
else fail F "old pipx couldn't build the venv with pip arguments"; fi

echo; echo "== results"; printf '  %s\n' "${results[@]}"
case "${results[*]}" in
  *FAIL*) echo "logs: $L/*.log   (remove the sandbox with: rm -rf $L)"; exit 1 ;;
  *) chmod -R u+rwx "$L" 2>/dev/null; rm -rf "$L"; echo "all passed; sandbox removed" ;;
esac
