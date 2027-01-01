"""Configure Revenue Settings page via Robot Framework.

Sets default procedures (Pricing, Usage Rating), enables Instant Pricing,
sets the Create Orders from Quote screen flow, and optionally sets the
Create Contracts from Quote and Manage Assets flows. Must run after all
data/metadata is deployed and before decision table refresh.
Asset Context is configured separately via enable_constraints_settings.
Without a pricing_procedure option, a pricing procedure the page already
selects that is not the shipped one is kept, with a warning; with none
selected the task checks the shipped one and tries to select it.

Follows the same pattern as rlm_enable_constraints_settings.py.
"""

import subprocess
import sys
from pathlib import Path

try:
    from cumulusci.tasks.salesforce import BaseSalesforceTask
    from cumulusci.core.exceptions import TaskOptionsError
except ImportError:
    BaseSalesforceTask = object  # type: ignore
    TaskOptionsError = Exception  # type: ignore

from tasks.robot_utils import check_urllib3_for_robot, robot_results_dir, scratch_org_arguments
from tasks.soql_utils import project_api_version, soql_quote, without_org

DEFAULT_SUITE = "robot/rlm-base/tests/setup/configure_revenue_settings.robot"
DEFAULT_OUTPUT_DIR = "robot/rlm-base/results"
DEFAULT_PRICING_PROCEDURE = "RLM Revenue Management Default Pricing Procedure"
BASE_CONTEXT = "SalesTransactionContext__stdctx"
_MAX_CONTEXT_DEPTH = 5


def check_pricing_procedure_context(query, label):
    """Raise TaskOptionsError unless the procedure's context extends the base.

    ``query`` is a callable taking SOQL and returning the record list. The
    platform refuses a default pricing procedure whose context definition is
    not SalesTransactionContext__stdctx or an extension of it, and the Robot
    suite clears a selected default before it selects this one, so refuse up front.
    """
    rows = query(
        "SELECT ExpressionSetDefinitionId, ContextDefinitionApiName "
        "FROM ExpressionSetDefinitionContextDefinition "
        f"WHERE ExpressionSetDefinition.MasterLabel = {soql_quote(label)}"
    )
    contexts = {r.get("ContextDefinitionApiName") for r in rows} - {None}
    if not contexts:
        raise TaskOptionsError(
            f"Pricing procedure '{label}' was not found with a context definition; "
            "pricing_procedure must be the label of a SalesTransactionContext-based "
            "procedure. Revenue Settings was not changed."
        )
    procedures = {r.get("ExpressionSetDefinitionId") for r in rows} - {None}
    shared = (
        f" The label matches {len(procedures)} procedures and each one must pass."
        if len(procedures) > 1
        else ""
    )
    for ctx in sorted(contexts):
        seen = []
        current = ctx
        while (
            current
            and current != BASE_CONTEXT
            and current not in seen
            and len(seen) < _MAX_CONTEXT_DEPTH
        ):
            seen.append(current)
            parents = query(
                "SELECT InheritedFrom FROM ContextDefinition "
                f"WHERE DeveloperName = {soql_quote(current)}"
            )
            if not parents and current.endswith("__stdctx"):
                # Standard definitions are file-based and may return no row; a standard
                # definition other than the base is a root, so the chain ends here.
                current = None
                break
            if not parents:
                raise TaskOptionsError(
                    f"Pricing procedure '{label}': context definition '{current}' (from "
                    f"'{ctx}') was not found, so its inheritance from {BASE_CONTEXT} "
                    f"could not be checked.{shared} Revenue Settings was not changed."
                )
            current = parents[0].get("InheritedFrom")
        if current == BASE_CONTEXT:
            continue
        if current:
            # The walk stopped on a repeat or the depth cap, not on a root: say what was not checked.
            raise TaskOptionsError(
                f"Pricing procedure '{label}': could not resolve the inheritance of context "
                f"definition '{ctx}' to {BASE_CONTEXT} (a cycle, or more than "
                f"{_MAX_CONTEXT_DEPTH} levels).{shared} Revenue Settings was not changed."
            )
        raise TaskOptionsError(
            f"Pricing procedure '{label}' uses context definition '{ctx}', which is "
            f"not an extension of {BASE_CONTEXT}; the platform refuses it as the "
            f"default pricing procedure.{shared} Revenue Settings was not changed."
        )


class ConfigureRevenueSettings(BaseSalesforceTask):
    """Run the Robot test that configures Revenue Settings page defaults.

    Sets default Pricing Procedure, Usage Rating Procedure, enables Instant
    Pricing, sets the Create Orders from Quote flow, and optionally sets the
    Create Contracts from Quote and Manage Assets flows. Required before
    decision table refresh can run successfully.
    """

    task_options = {
        "suite": {
            "description": "Path to the Robot test suite.",
            "required": False,
        },
        "outputdir": {
            "description": "Parent directory for Robot output; each run gets its own <suite>_<timestamp> folder.",
            "required": False,
        },
        "pricing_procedure": {
            "description": (
                "Label of the default Pricing Procedure to set. Must use a "
                "SalesTransactionContext__stdctx-based context definition; checked "
                "before Revenue Settings is touched. Unset: a procedure the page "
                "already selects is kept, and with none the shipped one is tried."
            ),
            "required": False,
        },
        "usage_rating_procedure": {
            "description": "Name of the default Usage Rating Procedure to set.",
            "required": False,
        },
        "create_orders_flow": {
            "description": "API name of the Create Orders from Quote screen flow.",
            "required": False,
        },
        "create_contracts_flow": {
            "description": "API name of the Create Contracts from Quote screen flow.",
            "required": False,
        },
        "manage_assets_flow": {
            "description": "API name of the Set Up Flow for Managing Assets.",
            "required": False,
        },
    }

    def _query(self, soql):
        import requests

        version = project_api_version(self.project_config, TaskOptionsError, "68.0")
        response = requests.get(
            f"{self.org_config.instance_url}/services/data/v{version}/query",
            headers={"Authorization": f"Bearer {self.org_config.access_token}"},
            params={"q": soql},
            timeout=60,
        )
        if not response.ok:
            raise TaskOptionsError(
                f"SOQL query failed ({response.status_code}): {response.text}"
            )
        return response.json().get("records", [])

    def _own_pricing_procedure(self, repo_root):
        """The pricing procedure Revenue Settings selects when it is not the shipped one, else "". Read in a browser
        by the reader the promotions tasks use; raises when the page could not be read."""
        from tasks.rlm_promotions_setup import read_default_pricing_procedure  # that module imports this one

        selected = read_default_pricing_procedure(self.org_config, str(repo_root),
                                                  unchanged="Revenue Settings was not changed.")
        return "" if selected in ("", DEFAULT_PRICING_PROCEDURE) else selected

    def _run_task(self):
        check_urllib3_for_robot(task_name="ConfigureRevenueSettings")
        org_name = getattr(self.org_config, "username", None)
        if not org_name:
            org_name = getattr(self.org_config, "name", None) or getattr(
                self.org_config, "alias", None
            )
        if not org_name:
            raise TaskOptionsError(
                "ConfigureRevenueSettings requires an org (run as part of a flow "
                "with --org, or set org_config)."
            )

        repo_root = Path(self.project_config.repo_root)
        pricing_procedure = self.options.get("pricing_procedure")
        kept = "" if pricing_procedure else self._own_pricing_procedure(repo_root)
        if kept:
            # The suite finds the page's pill equal to this label and leaves it selected.
            pricing_procedure = kept
            self.logger.warning(
                "Revenue Settings selects the pricing procedure '%s', not %s; it is kept. To select the "
                "shipped one while Promotions for Transactions is off, run this task with -o pricing_procedure \"%s\"; "
                "while it is on, see skills/promotions/references/post-spin-runbook.md#after-a-rebuild.",
                kept, DEFAULT_PRICING_PROCEDURE, DEFAULT_PRICING_PROCEDURE,
            )
        else:
            # Named on the command line even when it is the shipped one, so that a PRICING_PROCEDURE in an
            # inherited ROBOT_OPTIONS cannot replace the procedure checked here.
            pricing_procedure = pricing_procedure or DEFAULT_PRICING_PROCEDURE
            check_pricing_procedure_context(self._query, pricing_procedure)

        suite = self.options.get("suite") or DEFAULT_SUITE
        suite_path = repo_root / suite
        if not suite_path.exists():
            raise FileNotFoundError(f"Robot suite not found: {suite_path}")

        outputdir = self.options.get("outputdir") or DEFAULT_OUTPUT_DIR
        out_path = robot_results_dir(repo_root / outputdir, suite_path)

        cmd = [
            sys.executable,
            "-m",
            "robot",
            "--variable",
            f"ORG_ALIAS:{org_name}",
            *scratch_org_arguments(self.org_config),
        ]

        cmd.extend(["--variable", f"PRICING_PROCEDURE:{pricing_procedure}"])
        # Pass optional overrides as Robot variables
        if self.options.get("usage_rating_procedure"):
            cmd.extend(["--variable", f"USAGE_RATING_PROCEDURE:{self.options['usage_rating_procedure']}"])
        if self.options.get("create_orders_flow"):
            cmd.extend(["--variable", f"CREATE_ORDERS_FLOW:{self.options['create_orders_flow']}"])
        if self.options.get("create_contracts_flow"):
            cmd.extend(
                [
                    "--variable",
                    f"CREATE_CONTRACTS_FLOW:{self.options['create_contracts_flow']}",
                ]
            )
        if self.options.get("manage_assets_flow"):
            cmd.extend(["--variable", f"MANAGE_ASSETS_FLOW:{self.options['manage_assets_flow']}"])

        cmd.extend([
            "--outputdir",
            str(out_path),
            str(suite_path),
        ])

        # No org identifier: a CCI name can be the username, an email address, and the log is kept.
        # The command is not logged, because its variables name the org.
        self.logger.info("Running configure revenue settings test for the target org: %s", suite_path)
        result = subprocess.run(
            cmd,
            cwd=str(repo_root),
            capture_output=True,
            text=True,
        )
        if result.returncode != 0:
            self.logger.error("Robot stdout: %s", without_org(result.stdout, self.org_config))
            self.logger.error("Robot stderr: %s", without_org(result.stderr, self.org_config))
            raise RuntimeError(
                f"Configure revenue settings test failed (exit code {result.returncode}). "
                f"Check {out_path / 'log.html'} for details."
            )
        configured = [
            "Usage Rating", "Instant Pricing", "Create Orders Flow",
        ]
        if not kept:
            configured.insert(0, "Pricing Procedure")
        if self.options.get("create_contracts_flow"):
            configured.append("Create Contracts Flow")
        if self.options.get("manage_assets_flow"):
            configured.append("Manage Assets Flow")
        self.logger.info(
            "Revenue Settings configured: %s.", ", ".join(configured)
        )
