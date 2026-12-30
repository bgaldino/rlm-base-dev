"""Give the filtered ledger rules their filter rows and activate them, or report their state.

The work is scripts/apex/activateLedgerRuleFilters.apex. This task adds two things around it. After a
run that writes, it reads the rules and their filter rows back in separate queries, and fails when the
org does not hold what the script says it intended. Before any run, it makes the one check Apex can't:
that the field the filter rows read is in the org. A rule whose filter names a missing field
logs an error and posts nothing, so the line falls to the general rule and no invoice shows it. An
Apex describe can't tell that case apart, because it leaves out a field the running user has no
access to, and nobody needs access to this field. The Tooling API lists it either way.

With param1 "strict" a run that writes also fails when a rule needs attention. The script throws, which undoes
that run, and its message, which names the rules, is this task's error. A strict run that passes is read back
like any other; when that read-back fails, the task fails and what the script wrote stays.
"""
import json
import re
import subprocess
import sys
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

from tasks.rlm_apex_file import CommandException, FileBasedAnonymousApexTask
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from sf_errors import parse_sf_json, sf_error_detail  # noqa: E402

LEDGER_FIELD = "RLM_Ledger_Class__c"
LEDGER_OBJECTS = ("InvoiceLine", "CreditMemoLine")
INTENDED = "INTENDED "  # how the script's line that lists the intended end state begins


def query(org: str, soql: str, *flags: str, run: Optional[Callable] = None) -> List[Dict[str, Any]]:
    """The records of one SOQL query. Raises RuntimeError when the read fails."""
    run = run or subprocess.run  # looked up at call time, so a test can replace it
    try:
        proc = run(["sf", "data", "query", *flags, "-q", soql, "--target-org", org, "--json"],
                   capture_output=True, text=True, timeout=120)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise RuntimeError(str(exc)) from exc
    payload = parse_sf_json(proc.stdout)
    result = payload.get("result") if isinstance(payload, dict) else None
    rows = result.get("records") if isinstance(result, dict) else None
    if proc.returncode != 0 or not isinstance(rows, list):
        raise RuntimeError(sf_error_detail(proc, limit=300))
    return rows


def objects_without_field(org: str, field: str = LEDGER_FIELD, *,
                          run: Optional[Callable] = None) -> List[str]:
    """The objects in LEDGER_OBJECTS that do not hold `field` in `org`.

    Raises RuntimeError when the read fails: a filter row can't be removed through the API, so
    "could not check" must not pass as "the field is there".
    """
    names = "', '".join(LEDGER_OBJECTS)
    try:
        rows = query(org, "SELECT TableEnumOrId FROM CustomField "
                          f"WHERE DeveloperName = '{field[:-len('__c')]}' AND TableEnumOrId IN ('{names}')",
                     "--use-tooling-api", run=run)
    except RuntimeError as exc:
        raise RuntimeError(f"could not check for {field}: {exc}") from exc
    found = {row.get("TableEnumOrId") for row in rows}
    return [name for name in LEDGER_OBJECTS if name not in found]


def intended_state(output: List[str]) -> Dict[str, str]:
    """Rule Id -> the class it should post, or "Inactive", from the script's output."""
    lines = [line[len(INTENDED):] for line in output if line.startswith(INTENDED)]
    try:
        state = json.loads(lines[0]) if len(lines) == 1 else None
    except ValueError:
        state = None
    if not isinstance(state, dict) or not all(re.fullmatch(r"\w{15,18}", key) for key in state):
        raise RuntimeError("the script did not say which state it intended")
    return state


def read_back(org: str, intended: Dict[str, str], *, run: Optional[Callable] = None) -> Tuple[List[str], List[str]]:
    """(what the org holds for each intended rule, what is wrong). Raises RuntimeError when a read fails."""
    if not intended:
        return [], []
    ids = "', '".join(sorted(intended))
    rules = {r["Id"]: r for r in query(
        org, f"SELECT Id, Name, Status, Priority, TransactionType FROM GeneralLedgerAcctAsgntRule WHERE Id IN ('{ids}')", run=run)}
    filters: Dict[str, List[Dict[str, Any]]] = {}
    for row in query(org, "SELECT BatchCriteriaId, ObjectName, ColumnEnum, CustomCriteriaFieldName, Operation, Value "
                          f"FROM BillingBatchFilterCriteria WHERE BatchCriteriaId IN ('{ids}')", run=run):
        filters.setdefault(row["BatchCriteriaId"], []).append(row)
    held, wrong = [], []
    for rule_id, want in intended.items():
        rule = rules.get(rule_id)
        if rule is None:
            wrong.append(f"{rule_id}: the rule is not in the org")
            continue
        rows = filters.get(rule_id, [])
        shown = ", ".join(f"{r['CustomCriteriaFieldName']} {r['Operation']} {r['Value']}" for r in rows) or "none"
        line = f"{rule['Name']}: {rule['Status']}, priority {rule['Priority']}, filter rows: {shown}"
        held.append(line)
        if want == "Inactive":
            right = rule["Status"] == "Inactive"
        else:
            # The platform ignores the case of Value, but not of the field name, when it matches a line.
            right = (rule["Status"] == "Active" and rule["Priority"] == 0 and len(rows) == 1
                     and [rows[0][k] for k in ("ObjectName", "ColumnEnum", "CustomCriteriaFieldName", "Operation")]
                     == [rule["TransactionType"], "TransactionJournalingCustomField", LEDGER_FIELD, "Equals"]
                     and (rows[0]["Value"] or "").lower() == want.lower())
        if not right:
            expected = want if want == "Inactive" else f"Active, priority 0, one filter row: {LEDGER_FIELD} Equals {want}"
            wrong.append(f"{line} (expected {expected})")
    return held, wrong


class ActivateLedgerRuleFilters(FileBasedAnonymousApexTask):
    """Check for the field, run the Apex step, read the result back. See the module docstring."""

    _output: List[str] = []

    def _check_result(self, result):
        super()._check_result(result)
        self._output = self._extract_script_output((result.get("result") or {}).get("logs") or "")

    def _run_task(self):
        modes = {m.strip().lower() for m in (self.options.get("param1") or "").split(",")} - {""}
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
                if modes != {"check"}:
                    raise CommandException(message)
                self.logger.warning(message)
                return
        super()._run_task()
        if "check" in modes:
            return
        try:
            held, wrong = read_back(org, intended_state(self._output))
        except RuntimeError as exc:
            raise CommandException(f"The run finished, but its result was not read back: {exc}. Run this task again with "
                                   "-o param1 check,strict.") from exc
        for line in held:
            self.logger.info(f"READ BACK {line}")
        if wrong:
            raise CommandException("The org does not hold what this run intended:\n" + "\n".join(wrong))
