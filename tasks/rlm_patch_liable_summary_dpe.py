"""Patch the overage amount expression in the org's Create_Liable_Summary_v4 DPE (todo 047).

The platform creates Create_Liable_Summary_v4 when the org is created, with

    TotalBillingAmount = {OverageUnits} * (IF(ISNULL({CmtNetUnitRate}) , {NetUnitRate} , {CmtNetUnitRate}))

`CmtNetUnitRate` comes from a join on the commitment-rate aggregate, which has no row for an asset
without a commitment. There the ISNULL branch takes the wrong side and the liable summary
(`UsageBillingPeriodItem.OverageAmount`) bills the rated overage as 0. Measured on a fresh 264
build, 2026-12-07: stock 0 twice, patched 10,919.75 = 15,500 x 0.7045 on the same row.

The task patches the org's own copy rather than deploying a file from the repo, because the rest of
the definition belongs to the platform release. It changes nothing when the definition is missing,
already patched, or no longer carries the stock expression (Salesforce may have fixed it).
"""
import re
import subprocess
import tempfile
from pathlib import Path

# Import before CumulusCI: cumulusci's project_config does sys.modules.setdefault("tasks", <synthetic>) and then
# sets tasks.__path__ = [], which empties the repo package's path, so a later `tasks.soql_utils` import fails.
from tasks.soql_utils import option_flag
from scripts.sf_errors import sf_error_detail

try:
    from cumulusci.tasks.salesforce import BaseSalesforceTask
    from cumulusci.core.exceptions import CommandException, TaskOptionsError
except ImportError:
    BaseSalesforceTask = object
    CommandException = RuntimeError
    TaskOptionsError = ValueError

DEFINITION = "Create_Liable_Summary_v4"
STOCK = "{OverageUnits} * (IF(ISNULL({CmtNetUnitRate}) , {NetUnitRate} , {CmtNetUnitRate}))"
PATCHED = "{OverageUnits} * (IF({CmtNetUnitRate} != null , {CmtNetUnitRate} , {NetUnitRate}))"
_STATUS = re.compile(r"<status>(\w+)</status>")


class PatchLiableSummaryDpe(BaseSalesforceTask):
    task_docs = __doc__
    task_options = {
        "dry_run": {
            "description": "Retrieve and report what would change, deploying nothing. Default false.",
            "required": False,
        },
    }

    def _run_task(self):
        dry_run = option_flag(self.options.get("dry_run"), "dry_run", TaskOptionsError)
        username = getattr(self.org_config, "username", None)
        if not username:
            raise TaskOptionsError("No target org username available for the retrieve and deploy.")
        self._username = username
        with tempfile.TemporaryDirectory(prefix="liable-dpe-") as tmp:
            bundle = self._retrieve(Path(tmp) / "retrieved")
            if bundle is None:
                self.logger.warning(
                    f"{DEFINITION} is not on this org (usage rating not enabled?); nothing patched.")
                return
            source = self._definition_file(bundle)
            text = source.read_text(encoding="utf-8")
            if PATCHED in text:
                self.logger.info(f"{DEFINITION} already carries the != null overage expression; nothing to do.")
                return
            if text.count(STOCK) != 1:
                self.logger.warning(
                    f"{DEFINITION} no longer carries the stock ISNULL overage expression, so it was left as is. "
                    "Salesforce may have changed or fixed it: check that an uncommitted asset's overage still "
                    "bills a non-zero UsageBillingPeriodItem.OverageAmount (todo 047).")
                return
            status = self._status(text)
            if dry_run:
                self.logger.info(f"dry run: would patch {DEFINITION} (status {status}); deployed nothing.")
                return
            if status == "Active":
                # An active definition cannot be deployed over: deploy it inactive first.
                self._deploy(bundle, source, text.replace("<status>Active</status>", "<status>Inactive</status>"),
                             "deactivate")
            try:
                self._deploy(bundle, source, text.replace(STOCK, PATCHED), "patch")
            except CommandException:
                if status == "Active":
                    self._restore(bundle, source, text)
                raise
            self._verify(Path(tmp) / "check", status)
            self.logger.info(f"{DEFINITION}: overage amount now uses != null (todo 047); status {status}.")

    def _sf(self, args):
        return subprocess.run(["sf", *args, "--target-org", self._username, "--json"],
                              capture_output=True, text=True)

    def _retrieve(self, target: Path):
        """The retrieved bundle directory (holding package.xml), or None when the org has no such definition."""
        result = self._sf(["project", "retrieve", "start", "--metadata", f"BatchCalcJobDefinition:{DEFINITION}",
                           "--target-metadata-dir", str(target), "--unzip", "--wait", "10"])
        if result.returncode != 0:
            raise CommandException(f"Retrieving {DEFINITION} failed: {sf_error_detail(result)}")
        files = list(target.rglob(f"{DEFINITION}.batchCalcJobDefinition"))
        return files[0].parent.parent if files else None

    @staticmethod
    def _definition_file(bundle: Path) -> Path:
        return bundle / "batchCalcJobDefinitions" / f"{DEFINITION}.batchCalcJobDefinition"

    @staticmethod
    def _status(text: str) -> str:
        found = _STATUS.findall(text)
        if len(found) != 1:
            raise CommandException(f"{DEFINITION}: expected one <status> element, found {len(found)}.")
        return found[0]

    def _deploy(self, bundle: Path, source: Path, text: str, step: str):
        source.write_text(text, encoding="utf-8")
        result = self._sf(["project", "deploy", "start", "--metadata-dir", str(bundle), "--wait", "10"])
        if result.returncode != 0:
            raise CommandException(f"{DEFINITION} {step} deploy failed: {sf_error_detail(result)}")

    def _restore(self, bundle: Path, source: Path, original: str):
        """Put the stock definition back, active, after the patch deploy failed on a deactivated definition."""
        try:
            self._deploy(bundle, source, original, "restore")
        except CommandException as exc:
            self.logger.error(
                f"{DEFINITION} is left INACTIVE: the patch deploy failed and so did restoring it ({exc}). "
                "Usage liable summaries will not run until it is activated again.")

    def _verify(self, target: Path, status: str):
        bundle = self._retrieve(target)
        text = self._definition_file(bundle).read_text(encoding="utf-8") if bundle else ""
        if PATCHED not in text or self._status(text) != status:
            raise CommandException(
                f"{DEFINITION} deployed, but the org does not read back the patched expression with status {status}.")
