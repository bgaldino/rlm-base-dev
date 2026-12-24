#!/usr/bin/env bash
#
# build_pde_dev_r1.sh — Build a Partner Development Environment (PDE) org.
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
#     writes to datasets/sfdmu/ (SFDMU export.json) in the checkout. The script
#     REQUIRES those paths to be clean before it starts, then reverts all churn
#     there on exit (tracked + untracked): success, failure, Ctrl-C or a kill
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
#   CLEAN_BUILD_ARTIFACTS=true   require/clean post_ux + datasets build churn
#
# Exit codes are the harness's: 0 success, 10 build failure, 20 configuration
# error (also this script's own checks), 30 resume blocked; 2 is an option the
# harness does not know.
#
set -euo pipefail

EXIT_CONFIG_ERROR=20
SHAPE="${SHAPE:-tfid-pde}"
CLEAN_BUILD_ARTIFACTS="${CLEAN_BUILD_ARTIFACTS:-true}"

cd "$(dirname "${BASH_SOURCE[0]}")/.."

# Tracked paths the prepare_rlm_org flow is known to regenerate at runtime.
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

if [[ -z "${PYTHON:-}" ]]; then
  PYTHON=python3
  if [[ -x .venv/bin/python ]]; then PYTHON=.venv/bin/python; fi
fi
"$PYTHON" -c 'import yaml' 2>/dev/null ||
  die "${PYTHON} cannot run the build harness (it needs PyYAML). Set PYTHON to an interpreter that has it."

changes=""
if [[ "$CLEAN_BUILD_ARTIFACTS" == "true" ]]; then
  changes="$(artifact_changes)" || die "git status failed, so ${ARTIFACT_PATHS[*]} cannot be checked for your edits."
fi
if [[ -n "$changes" ]]; then
  printf '%s\n' "$changes" >&2
  die "uncommitted changes under ${ARTIFACT_PATHS[*]}." \
      "The build regenerates and then reverts these paths, which would discard them." \
      "Your own edits: commit or stash them first. Left by a build that was killed: revert them;" \
      "do not commit or stash them, an export.json there can hold the org's access token." \
      "CLEAN_BUILD_ARTIFACTS=false skips this check and the revert."
fi

# Installed only now that the paths are known to be clean (or are the caller's to
# manage), so an early exit never reverts the caller's files.
#
# rc is set only when the harness returns, so an exit before that is never
# reported as a success.
rc=130
finish() {
  trap '' PIPE
  if [[ "$CLEAN_BUILD_ARTIFACTS" == "true" ]]; then
    # Unstages too: git checkout alone would restore a staged change from the index.
    if ! changes="$(artifact_changes)"; then
      log "WARNING: git status failed, so ${ARTIFACT_PATHS[*]} was not reverted. Check it before committing."
    elif [[ -z "$changes" ]]; then
      :
    elif git restore --staged --worktree -- "${ARTIFACT_PATHS[@]}" && git clean -fdq -- "${ARTIFACT_PATHS[@]}"; then
      log "Reverted build-generated churn under ${ARTIFACT_PATHS[*]}."
    else
      log "WARNING: could not revert ${ARTIFACT_PATHS[*]}. Check git status there before committing."
    fi
  fi
  if [[ $rc -eq 0 ]]; then
    log "PDE build SUCCEEDED (run ${RUN_ID}). The report above names the org; its sf alias is rlm-base__<org_alias>."
  elif [[ $rc -eq 2 || $rc -eq 20 || $rc -eq 30 ]]; then
    log "PDE build stopped (run ${RUN_ID}, exit ${rc}): see the message above."
  elif [[ -f ".harness/runs/${RUN_ID}/scenarios/${SCENARIO}/checkpoint.json" ]]; then
    log "PDE build did not finish (run ${RUN_ID}, exit ${rc}). Once the cause is fixed, continue it"
    log "(add --scenarios-file <copy> if the build had one):"
    log "  scripts/build_pde_dev_r1.sh resume ${RUN_ID}"
  else
    log "PDE build did not finish its first step (run ${RUN_ID}, exit ${rc}), so there is nothing to resume: start a new build."
  fi
}
trap finish EXIT

# The harness runs in its own process group (set -m) while the script waits. A
# signal to the script alone would otherwise end it at once, and the revert would
# change files under a build that is still running. Every signal becomes the
# Ctrl-C the harness stops cleanly on, sent to its whole group as a terminal would.
# Only the first one is sent: a second would cut short the running step's cleanup.
harness_pid=""
stopping=false
interrupt_harness() {
  if [[ -z "$harness_pid" ]]; then exit 130; fi
  # Signal before printing: the terminal may be gone.
  trap '' PIPE
  if [[ "$stopping" == "false" ]]; then
    stopping=true
    kill -INT -- "-${harness_pid}" 2>/dev/null || true
  fi
  log "Stopping the harness; waiting for the running step to clean up."
}
trap interrupt_harness INT TERM HUP

log "Harness ${MODE}: profile ${SCENARIO}, run ${RUN_ID}. Log: .harness/runs/${RUN_ID}/scenarios/${SCENARIO}/scenario.log"
set -m
# -u: without it, output sent to a file or a pipe shows nothing for minutes.
# /dev/null: a background process group that read the terminal would be suspended.
"$PYTHON" -u scripts/build_harness/harness.py "$MODE" --run-id "$RUN_ID" --scenario "$SCENARIO" --keep-orgs "$@" </dev/null &
harness_pid=$!
set +m
# A signal ends wait early, so wait again until the harness is gone.
while :; do
  harness_rc=0
  wait "$harness_pid" || harness_rc=$?
  kill -0 "$harness_pid" 2>/dev/null || break
done
rc=$harness_rc
exit "$rc"
