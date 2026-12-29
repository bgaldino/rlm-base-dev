#!/usr/bin/env bash
#
# build_pde_dev_r1.sh — Build a Partner Development Environment (PDE) org.
#
# READ FIRST: on 264 the default shape, tfid-pde, stops at step 3
# (prepare_expression_sets), and again on resume. SHAPE=dev-r1 builds to the end,
# with a different license baseline (a standard Developer Edition, not a Partner
# Developer Edition). See skills/pde-org-build/SKILL.md.
#
# Runs a PDE profile (scripts/build_harness/scenarios.json) through the build
# harness: a new 30-day scratch org from the `tfid-pde` or `dev-r1` shape, built by
# prepare_rlm_org with pde=true and billing_ui=false. The harness applies those
# flags in the run's own workspace, so cumulusci.yml in the checkout is never
# edited, and it records each step under .harness/runs/<run-id>/.
#
# This script adds what the harness does not do:
#   * It always keeps the org (the harness deletes a successful one by default).
#   * The build regenerates files under unpackaged/post_ux/ (UX assembly) and
#     puts SFDMU's ignored output under datasets/sfdmu/ in the checkout. The script
#     REQUIRES those paths to be clean before it starts, then reverts all churn
#     there on exit (tracked + untracked, not ignored): success, failure, Ctrl-C or a kill
#     other than -9. It first lets the harness stop, so no file changes under it.
#
# Usage:
#   scripts/build_pde_dev_r1.sh [harness run options]
#   scripts/build_pde_dev_r1.sh resume <run-id> [harness resume options]
#
# For another lifetime or alias prefix, edit a copy of scenarios.json (keep the
# scenario ids) and pass --scenarios-file <copy>, to resume too.
#
# Environment variables:
#   SHAPE=tfid-pde               shape of a new build: tfid-pde (profile `pde`) or
#                                dev-r1 (profile `pde-dev-r1`). resume uses the run's
#   RUN_ID=pde-<datetime>-<pid>  run id of a new build; the org alias ends in its
#                                last 12 characters
#   PYTHON=<interpreter>         runs the harness; needs PyYAML. Default:
#                                .venv/bin/python, else python3
#   CLEAN_BUILD_ARTIFACTS=true   require post_ux + datasets/sfdmu clean, revert them after
#
# Exit codes are the harness's: 0 success, 4 paused, 10 build failure (or a crash of the
# harness), 20 configuration error (also this script's own checks), 30 resume
# blocked, 2 an option the harness does not know. 130 means the build was stopped
# (Ctrl-C, kill), and 1 that it succeeded but the revert failed.
#
set -euo pipefail

EXIT_CONFIG_ERROR=20
SHAPE="${SHAPE:-tfid-pde}"
CLEAN_BUILD_ARTIFACTS="${CLEAN_BUILD_ARTIFACTS:-true}"

cd "$(dirname "${BASH_SOURCE[0]}")/.."

# Paths the script requires clean and reverts. The build regenerates tracked files in post_ux only;
# datasets/sfdmu is a safeguard.
ARTIFACT_PATHS=(unpackaged/post_ux datasets/sfdmu)

# Never fails: with the terminal gone, a failed printf would end the script (set -e).
log() { printf '\n[build-pde] %s\n' "$*" 2>/dev/null || true; }
die() { printf '[build-pde] ERROR: %s\n' "$@" >&2; exit "$EXIT_CONFIG_ERROR"; }

# --untracked-files=all is mandatory: with status.showUntrackedFiles=no, git would
# hide the caller's untracked files here and the revert below would delete them.
artifact_changes() { git status --porcelain --untracked-files=all -- "${ARTIFACT_PATHS[@]}"; }

for arg in "$@"; do
  if [[ "$arg" == "-h" || "$arg" == "--help" ]]; then
    sed -n '3,/^set /s/^# \{0,1\}//p' "scripts/${BASH_SOURCE[0]##*/}"
    exit 0
  fi
done

if [[ -z "${PYTHON:-}" ]]; then
  PYTHON=python3
  if [[ -x .venv/bin/python ]]; then PYTHON=.venv/bin/python; fi
fi
python_rc=0
"$PYTHON" -c 'import signal, sys, yaml; sys.exit(3 if signal.getsignal(signal.SIGINT) == signal.SIG_IGN else 0)' \
  2>/dev/null || python_rc=$?
if [[ $python_rc -eq 3 ]]; then
  # Started with "&" from a script or an agent's shell, this inherits an ignored
  # SIGINT. bash cannot trap or restore a signal it was started with ignored, so the
  # handler below would never hear a Ctrl-C: start again with the default.
  exec "$PYTHON" -c 'import os, signal, sys
signal.signal(signal.SIGINT, signal.SIG_DFL)
os.execvp("bash", ["bash", *sys.argv[1:]])' "scripts/${BASH_SOURCE[0]##*/}" "$@"
elif [[ $python_rc -ne 0 ]]; then
  die "${PYTHON} cannot run the build harness (it needs PyYAML). Set PYTHON to an interpreter that has it."
fi

# Earlier versions of this script read these. Ignoring one would build a different
# org from the one asked for.
for name in ORG FLOW; do
  if [[ -n "${!name:-}" ]]; then
    die "${name} is set, but this script no longer reads it." \
        "ORG: set RUN_ID, or org_alias_prefix in a --scenarios-file copy." \
        "FLOW: the harness always runs prepare_rlm_org. Unset ${name} and run again."
  fi
done

case "$SHAPE" in
  tfid-pde) SCENARIO=pde ;;
  dev-r1) SCENARIO=pde-dev-r1 ;;
  *) die "SHAPE=${SHAPE} has no PDE profile: use tfid-pde or dev-r1." ;;
esac

if [[ "${1:-}" == "resume" ]]; then
  MODE=resume
  RUN_ID="${2:-}"
  if [[ -z "$RUN_ID" || "$RUN_ID" == -* ]]; then
    die "resume needs the run id: scripts/build_pde_dev_r1.sh resume <run-id>"
  fi
  shift 2
  SCENARIO=""
  for id in pde pde-dev-r1; do
    if [[ -d ".harness/runs/${RUN_ID}/scenarios/${id}" ]]; then SCENARIO=$id; fi
  done
  if [[ -z "$SCENARIO" ]]; then die "no PDE build ${RUN_ID} under .harness/runs in this checkout."; fi
else
  MODE=run
  # The PID keeps two builds started in the same second apart, in the run id and
  # in the org alias taken from its end.
  RUN_ID="${RUN_ID:-pde-$(date +%Y%m%d%H%M%S)-$$}"
fi

# The script passes these two itself; a second one would win over it in the harness.
for arg in "$@"; do
  case "$arg" in
    --r* | --scenario | --scenario=*)
      die "${arg%%=*} is not an option here: set RUN_ID for the run id, SHAPE for the profile." ;;
  esac
done

changes=""
if [[ "$CLEAN_BUILD_ARTIFACTS" == "true" ]]; then
  changes="$(artifact_changes)" || die "git status failed, so ${ARTIFACT_PATHS[*]} cannot be checked for your edits."
fi
if [[ -n "$changes" ]]; then
  printf '%s\n' "$changes" >&2
  die "uncommitted changes under ${ARTIFACT_PATHS[*]}." \
      "This script reverts these paths when the build ends, which would discard them." \
      "Your own edits: commit or stash them first. Left by a build that was killed: revert them;" \
      "do not commit or stash them, an export.json that an older version left there can hold an org's access token." \
      "CLEAN_BUILD_ARTIFACTS=false skips this check and the revert."
fi

# Installed only now that the paths are known to be clean (or are the caller's to
# manage), so an early exit never reverts the caller's files.
#
# rc is set only when the harness returns, so an exit before that is never
# reported as a success.
rc=130
finish() {
  # Nothing may cut the revert short: not a second Ctrl-C, not a closed terminal.
  trap '' INT TERM HUP QUIT PIPE
  local reverted=true
  if [[ "$CLEAN_BUILD_ARTIFACTS" == "true" ]]; then
    # Unstages too: git checkout alone would restore a staged change from the index.
    if ! changes="$(artifact_changes)"; then
      reverted=false
      log "WARNING: git status failed, so ${ARTIFACT_PATHS[*]} was not reverted. Check it before committing."
    elif [[ -z "$changes" ]]; then
      :
    elif git restore --staged --worktree -- "${ARTIFACT_PATHS[@]}" && git clean -fdq -- "${ARTIFACT_PATHS[@]}"; then
      log "Reverted build-generated churn under ${ARTIFACT_PATHS[*]}."
    else
      reverted=false
      log "WARNING: could not revert ${ARTIFACT_PATHS[*]}. Check git status there before committing."
    fi
  fi
  if [[ $rc -eq 0 && "$reverted" == "false" ]]; then
    log "PDE build finished (run ${RUN_ID}), but its generated files are still in the checkout: see the warning above."
    exit 1
  elif [[ $rc -eq 0 ]]; then
    log "PDE build SUCCEEDED (run ${RUN_ID}). The report above names the org; its sf alias is rlm-base__<org_alias>."
  elif [[ $rc -eq 4 ]]; then
    log "PDE build paused after a completed step (run ${RUN_ID}). Resume the same run with:"
    log "(add --scenarios-file <copy> if the build had one)"
    log "  scripts/build_pde_dev_r1.sh resume ${RUN_ID}"
  elif [[ $rc -eq 2 || $rc -eq 20 || $rc -eq 30 ]]; then
    log "PDE build stopped (run ${RUN_ID}, exit ${rc}): see the message above."
  elif [[ -f ".harness/runs/${RUN_ID}/scenarios/${SCENARIO}/checkpoint.json" ]]; then
    log "PDE build did not finish (run ${RUN_ID}, exit ${rc}). Once the cause is fixed, continue it"
    log "(add --scenarios-file <copy> if the build had one):"
    log "  scripts/build_pde_dev_r1.sh resume ${RUN_ID}"
  else
    log "PDE build did not finish its first step (run ${RUN_ID}, exit ${rc}), so there is nothing to resume: start a new build."
    log "It may have left a 30-day scratch org. Its org_alias is in .harness/runs/${RUN_ID}/scenarios/${SCENARIO}/scenario_manifest.json;"
    log "delete it with: cci org scratch_delete <org_alias>"
  fi
}
trap finish EXIT

# The harness runs in its own process group (set -m) while the script waits. A
# signal to the script alone would otherwise end it at once, and the revert would
# change files under a build that is still running. Every signal becomes the
# Ctrl-C the harness stops cleanly on, sent to its whole group as a terminal would.
# Only the first one is sent: the harness needs no more, and holds later ones back while it stops.
harness_pid=""
stopping=false
interrupt_harness() {
  # Signal before printing: the terminal may be gone.
  trap '' PIPE
  if [[ "$stopping" == "false" && -n "$harness_pid" ]]; then
    kill -INT -- "-${harness_pid}" 2>/dev/null || true
  fi
  stopping=true
  log "Stopping the harness; waiting for the running step to clean up."
}
trap interrupt_harness INT TERM HUP QUIT

log "Harness ${MODE}: profile ${SCENARIO}, run ${RUN_ID}. Log: .harness/runs/${RUN_ID}/scenarios/${SCENARIO}/scenario.log"
if [[ "$SCENARIO" == "pde" ]]; then
  log "NOTE: on 264 a build of this shape (tfid-pde) stops at step 3. SHAPE=dev-r1 builds to the end, with a different license baseline."
fi
set -m
# -u: without it, output sent to a file or a pipe shows nothing for minutes.
# /dev/null: a background process group that read the terminal would be suspended.
"$PYTHON" -u scripts/build_harness/harness.py "$MODE" --run-id "$RUN_ID" --scenario "$SCENARIO" --keep-orgs "$@" </dev/null &
set +m
# bash 3.2 loses a signal sent to a process it has only just started. Until
# harness_pid is set the handler only notes the signal, and it is passed on below.
# The pause ignores Ctrl-C, which would otherwise end it, and the script with it.
(trap '' INT TERM HUP QUIT; sleep 0.2) || true
harness_pid=$!
if [[ "$stopping" == "true" ]]; then kill -INT -- "-${harness_pid}" 2>/dev/null || true; fi
# A signal ends wait early, so wait again until the harness is gone.
while :; do
  harness_rc=0
  wait "$harness_pid" || harness_rc=$?
  kill -0 "$harness_pid" 2>/dev/null || break
done
# wait may have returned the signal's status instead of the harness's.
if [[ "$stopping" == "true" && $harness_rc -ne 0 ]]; then harness_rc=130; fi
# 1 is Python's code for a crash. Here it would read as "built, revert failed".
if [[ $harness_rc -eq 1 ]]; then harness_rc=10; fi
rc=$harness_rc
exit "$rc"
