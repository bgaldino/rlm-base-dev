"""Give the filtered ledger rules their filter rows and activate them, or report their state.

The work is scripts/apex/activateLedgerRuleFilters.apex. This task adds the one check Apex can't
make: that the field the filter rows read is in the org. A rule whose filter names a missing field
logs an error and posts nothing, so the line falls to the general rule and no invoice shows it. An
Apex describe can't tell that case apart, because it leaves out a field the running user has no
access to, and nobody needs access to this field. The Tooling API lists it either way.
"""
import subprocess
from typing import Callable, List, Optional

from scripts.sf_errors import parse_sf_json, sf_error_detail
from tasks.rlm_apex_file import CommandException, FileBasedAnonymousApexTask

LEDGER_FIELD = "RLM_Ledger_Class__c"
LEDGER_OBJECTS = ("InvoiceLine", "CreditMemoLine")


def objects_without_field(org: str, field: str = LEDGER_FIELD, *,
                          run: Optional[Callable] = None) -> List[str]:
    """The objects in LEDGER_OBJECTS that do not hold `field` in `org`.

    Raises RuntimeError when the read fails: a filter row can't be removed through the API, so
    "could not check" must not pass as "the field is there".
    """
    run = run or subprocess.run  # looked up at call time, so a test can replace it
    names = "', '".join(LEDGER_OBJECTS)
    soql = ("SELECT TableEnumOrId FROM CustomField "
            f"WHERE DeveloperName = '{field[:-len('__c')]}' AND TableEnumOrId IN ('{names}')")
    try:
        proc = run(["sf", "data", "query", "--use-tooling-api", "-q", soql, "--target-org", org,
                    "--json"], capture_output=True, text=True, timeout=120)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise RuntimeError(f"could not check for {field}: {exc}") from exc
    payload = parse_sf_json(proc.stdout)
    result = payload.get("result") if isinstance(payload, dict) else None
    rows = result.get("records") if isinstance(result, dict) else None
    if proc.returncode != 0 or not isinstance(rows, list):
        raise RuntimeError(f"could not check for {field}: {sf_error_detail(proc, limit=300)}")
    found = {row.get("TableEnumOrId") for row in rows}
    return [name for name in LEDGER_OBJECTS if name not in found]


class ActivateLedgerRuleFilters(FileBasedAnonymousApexTask):
    """Check for the field, then run the Apex step. See the module docstring."""

    def _run_task(self):
        org = getattr(self.org_config, "username", None)
        if org:  # without one, the parent refuses with its own message
            try:
                missing = objects_without_field(org)
            except RuntimeError as exc:
                raise CommandException(f"Nothing was changed: {exc}") from exc
            if missing:
                message = (f"{LEDGER_FIELD} is not on {' or '.join(missing)}, so no filtered ledger rule "
                           "can match and nothing was changed. Deploy the field first: skills/billing-payments/references/"
                           "accounting.md, On an org built earlier. (deploy_post_billing also rewrites Billing Settings.)")
                modes = {m.strip().lower() for m in (self.options.get("param1") or "").split(",")}
                if modes != {"check"}:
                    raise CommandException(message)
                self.logger.warning(message)
                return
        super()._run_task()
