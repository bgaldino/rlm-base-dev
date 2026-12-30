"""
Custom CumulusCI task that stamps a build's provenance into a Salesforce org.

A thin wrapper over ``scripts/build_stamp`` (the shared collect / write / read-back module,
also used by the build harness and the skills). The module reads git from the repository root,
gathers the org identity, release and toolchain, deploys a history record and, unless
``history_only``, ``RLM_Build_Info__mdt.Latest``, then reads the records back and compares them.

The log names the records and verdict. For a full build the harness supplies a private
output file for this attempt's intended payload and the org read-back.

Usage:
    In cumulusci.yml:
        stamp_git_commit:
            class_path: tasks.rlm_stamp_commit.StampGitCommit
            options:
                flow_name: prepare_rlm_org

    Command line:
        cci task run stamp_git_commit --org beta
"""
import json
import os
import sys
from pathlib import Path

# Import repo `tasks.*` before cumulusci: its project_config empties tasks.__path__, so a later `tasks.soql_utils` import fails.
from tasks.soql_utils import project_api_version

# The shared module lives in scripts/build_stamp; put the repository root on the path so it imports as `scripts.build_stamp`.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts.build_stamp import BuildStampError, collect_stamp, write_stamp
from scripts.build_stamp.org import MISMATCH, UNVERIFIED

#: Receipt verdict when the write raised before any read-back (the read-back verdicts are match,
#: mismatch, unverified). A deploy that timed out or did not finish may still land.
FAILED = "failed"

try:
    from cumulusci.tasks.sfdx import SFDXBaseTask
    from cumulusci.core.exceptions import TaskOptionsError
    from cumulusci.core.keychain import BaseProjectKeychain
except ImportError:
    SFDXBaseTask = object
    TaskOptionsError = Exception
    BaseProjectKeychain = object

#: Attempt-specific JSON receipt requested by the harness.
OUT_ENV = "RLM_BUILD_STAMP_OUT"
#: Prefix of the log line naming the records written and the read-back verdict.
LOG_PREFIX = "RLM_BUILD_STAMP"


def _truthy(value):
    if isinstance(value, str):
        return value.strip().lower() in ("1", "true", "yes", "on")
    return bool(value)


class StampGitCommit(SFDXBaseTask):
    """
    Stamps the build's commit, branch, flow, org shape, release, toolchain and feature flags
    into the org as Custom Metadata Type records (a history record and, unless ``history_only``,
    ``RLM_Build_Info__mdt.Latest``), then reads them back.

    Non-fatal by default: a failure is logged as a warning so this task never breaks a flow that
    has already completed all real work. A missing org or username always raises TaskOptionsError. Set ``fail_on_error`` to fail when the stamp cannot be
    collected, deployed or saved, or reads back different; an unverified read-back only warns.
    """

    # SFDXBaseTask leaves this False, which makes cci reject --org.
    salesforce_task = True

    keychain_class = BaseProjectKeychain

    task_options = {
        "flow_name": {
            "description": (
                "Name of the CCI flow that triggered this stamp "
                "(e.g. prepare_rlm_org). Defaults to 'manual'."
            ),
            "required": False,
        },
        "fail_on_error": {
            "description": (
                "Fail the task when the stamp cannot be collected, deployed or saved, or reads "
                "back different, instead of logging a warning. Defaults to False."
            ),
            "required": False,
        },
        "record_name": {
            "description": (
                "Name of the history record to write. Defaults to "
                "B<yyyymmddHHMMSS>_<sha8>."
            ),
            "required": False,
        },
        "history_only": {
            "description": (
                "Write the history record only and leave RLM_Build_Info__mdt.Latest alone. "
                "Use it for flows other than prepare_rlm_org, so Latest keeps naming the build. "
                "Defaults to False."
            ),
            "required": False,
        },
    }

    def _api_version(self):
        """The project's source API version, as bare text; TaskOptionsError when unset."""
        return project_api_version(self.project_config, TaskOptionsError)

    def _problem(self, message, fail_on_error):
        if fail_on_error:
            raise TaskOptionsError(message)
        self.logger.warning(f"Failed to stamp org (non-fatal): {message}")

    def _save_receipt(self, out_path, receipt, fail_on_error):
        if not out_path:
            return
        try:
            with open(out_path, "x", encoding="utf-8") as f:
                json.dump(receipt, f)
        except OSError as exc:
            self._problem(f"could not write {OUT_ENV}: {exc}", fail_on_error)

    def _fail(self, message, out_path, fail_on_error):
        """The write did not complete and the org was not read: say so, rather than leave no receipt."""
        self._save_receipt(out_path, {"read_back": FAILED, "error": message, "records": []}, False)
        self._problem(message, fail_on_error)

    def _run_task(self):
        history_only = _truthy(self.options.get("history_only"))
        out_path = None if history_only else os.environ.get(OUT_ENV)
        org_config = getattr(self, "org_config", None)
        if not org_config:
            self._fail("No org config available. This task requires a connected org.", out_path, True)
        org_username = getattr(org_config, "username", None)
        if not org_username:
            self._fail("Org config has no username. This task requires an org with a username.", out_path, True)

        flow_name = self.options.get("flow_name") or "manual"
        fail_on_error = _truthy(self.options.get("fail_on_error"))
        record_name = self.options.get("record_name") or None

        try:
            api_version = self._api_version()
        except TaskOptionsError as exc:
            self._fail(str(exc), out_path, fail_on_error)
            return

        try:
            stamp = collect_stamp(
                self.project_config.repo_root,
                org_username,
                flow=flow_name,
                custom=self.project_config.project__custom,
                org_shape=getattr(self.org_config, "config_name", None),
                api_version=api_version,
            )
            result = write_stamp(
                stamp,
                org_username,
                api_version,
                latest=not history_only,
                record_name=record_name,
            )
        except Exception as exc:  # noqa: BLE001 - a stamp must never fail the build it describes
            self._fail(
                f"{type(exc).__name__}: {exc}\nThe commit stamp may not have been deployed: "
                "read it back to know.",
                out_path,
                fail_on_error,
            )
            return

        self.logger.info(f"{LOG_PREFIX} {','.join(result.record_names)} {result.verdict}")
        self._save_receipt(out_path, {
            "intended": result.payload,
            "records": result.record_names,
            "read_back": result.verdict,
            "diffs": result.diffs,
            "org": result.rows.get("Latest"),
            "history": result.rows.get(result.record_names[0]),
        }, fail_on_error)

        if result.verdict == UNVERIFIED:
            self.logger.warning(
                "The stamp was deployed but could not be read back: unverified, a human must read it back "
                "(python -m scripts.build_stamp read --target-org <alias>)."
            )
        if result.verdict == MISMATCH:
            diffs = "; ".join(result.diffs) or "no detail"
            self._problem(f"the stored stamp differs from what was written: {diffs}", fail_on_error)
