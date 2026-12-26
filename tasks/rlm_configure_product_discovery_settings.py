"""Configure Product Discovery Settings page via Robot Framework.

Sets the Default Catalog to the specified catalog name (default: "QuantumBit Software").
Must run after the product data that holds that catalog has been loaded, so the record exists.

Optionally turns on four toggles that no Settings metadata type exposes (todo 250):
Partial Search, Price Book Filtering, Product Catalog Management Cache and List Price
from Cache. Each is off unless its option is true, and the task never turns one off.
index_and_search (todo 519) turns on Index and Search, and Partial Search with it.

The page also holds the discover-products flow, which this task must not change. It reads that
flow from the org's settings before and after the suite, a failed one included, because the page can show the field
empty while a flow is stored, and fails when the two differ.

Follows the same pattern as rlm_configure_revenue_settings.py.
"""

import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path

# Import repo `tasks.*` before cumulusci (see tasks/rlm_configure_search_index.py).
from tasks.robot_utils import check_urllib3_for_robot, robot_results_dir
from tasks.soql_utils import option_flag
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from sf_errors import sf_error_detail  # noqa: E402

try:
    from cumulusci.tasks.salesforce import BaseSalesforceTask
    from cumulusci.core.exceptions import CommandException, TaskOptionsError
except ImportError:
    BaseSalesforceTask = object  # type: ignore
    CommandException = RuntimeError  # type: ignore
    TaskOptionsError = Exception  # type: ignore

DEFAULT_SUITE = "robot/rlm-base/tests/setup/configure_product_discovery_settings.robot"
DEFAULT_OUTPUT_DIR = "robot/rlm-base/results"
DEFAULT_CATALOG = "QuantumBit Software"
# Task option -> suite variable for the optional toggles (all off by default).
OPTIONAL_TOGGLES = {
    "index_and_search": "INDEX_AND_SEARCH",
    "partial_search": "PARTIAL_SEARCH",
    "price_book_filtering": "PRICE_BOOK_FILTERING",
    "pcm_cache": "PCM_CACHE",
    "list_price_from_cache": "LIST_PRICE_FROM_CACHE",
}

FLOW_FIELD = "discoverProductsFlowNameOrgValue"
# The last line of the error when the flow is lost or not known. The build harness classes a failure by its last
# line with a word such as "error", and retries by itself one that reads like a timeout (or holds "429", as a path
# can). A retry would take the lost flow as the one to keep, so this line stays short, to survive wrapping.
FLOW_NOT_KEPT = "Error: discover-products flow lost or unknown. Restore it, then rerun."


def discover_products_flow(username: str, cwd: str, when: str) -> str:
    """The discover-products flow in the org's Product Discovery settings, or "" when none is set."""
    with tempfile.TemporaryDirectory(prefix="product-discovery-") as tmp:
        result = subprocess.run(
            ["sf", "project", "retrieve", "start", "--metadata", "Settings:ProductDiscovery",
             "--target-org", username, "--target-metadata-dir", tmp, "--unzip", "--wait", "10", "--json"],
            cwd=cwd, capture_output=True, text=True)
        if result.returncode != 0:
            raise CommandException(f"Reading the Product Discovery settings {when} the suite failed: {sf_error_detail(result)}")
        # sf exits 0 for a component it cannot find and writes no file for it.
        files = list(Path(tmp).rglob("ProductDiscovery.settings"))
        if len(files) != 1:
            raise CommandException(f"Expected one ProductDiscovery.settings in the retrieve {when} the suite, found {len(files)}.")
        return (ET.parse(files[0]).getroot().findtext(f"{{*}}{FLOW_FIELD}") or "").strip()


class ConfigureProductDiscoverySettings(BaseSalesforceTask):
    """Run the Robot test that sets the Default Catalog on Product Discovery Settings.

    Navigates to /lightning/setup/ProductDiscoverySettings/home and sets the
    "Select Default Catalog" combobox to the configured catalog name. The page
    auto-saves on selection (no explicit Save button needed).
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
        "default_catalog": {
            "description": "Name of the Default Catalog to select in ProductDiscoverySettings.",
            "required": False,
        },
        "index_and_search": {
            "description": "Turn on Index and Search in Product Discovery Settings, and Partial "
            "Search with it. prepare_rlm_org passes the index_and_search flag, which also makes "
            "Product Code and SKU searchable before the build's index rebuild. Default false.",
            "required": False,
        },
        "partial_search": {
            "description": "Turn on Partial Search (Index and Search Configuration > Index Settings). "
            "Applies after a full index rebuild, to Product Code and Product SKU when they are "
            "searchable. Default false.",
            "required": False,
        },
        "price_book_filtering": {
            "description": "Turn on Price Book Filtering in Product Discovery Settings. Default false.",
            "required": False,
        },
        "pcm_cache": {
            "description": "Turn on the Product Catalog Management Cache in Product Discovery Settings "
            "(needs Data Translation off). Default false.",
            "required": False,
        },
        "list_price_from_cache": {
            "description": "Turn on List Price from Cache in Product Discovery Settings (needs the "
            "Product Catalog Management Cache on). Default false.",
            "required": False,
        },
    }

    def _run_task(self):
        check_urllib3_for_robot(task_name="ConfigureProductDiscoverySettings")
        org_name = getattr(self.org_config, "username", None)
        if not org_name:
            org_name = getattr(self.org_config, "name", None) or getattr(
                self.org_config, "alias", None
            )
        if not org_name:
            raise TaskOptionsError(
                "ConfigureProductDiscoverySettings requires an org (run as part of a flow "
                "with --org, or set org_config)."
            )

        repo_root = Path(self.project_config.repo_root)
        suite = self.options.get("suite") or DEFAULT_SUITE
        suite_path = repo_root / suite
        if not suite_path.exists():
            raise FileNotFoundError(f"Robot suite not found: {suite_path}")

        outputdir = self.options.get("outputdir") or DEFAULT_OUTPUT_DIR
        catalog = self.options.get("default_catalog") or DEFAULT_CATALOG
        toggle_vars = []
        for option, variable in OPTIONAL_TOGGLES.items():
            on = option_flag(self.options.get(option), option, TaskOptionsError)
            toggle_vars += ["--variable", f"{variable}:{'true' if on else 'false'}"]

        flow_before = discover_products_flow(org_name, str(repo_root), "before")
        # After every option and the flow are read, so a failure there leaves no empty folder.
        out_path = robot_results_dir(repo_root / outputdir, suite_path)
        cmd = [
            sys.executable,
            "-m",
            "robot",
            "--variable",
            f"ORG_ALIAS:{org_name}",
            "--variable",
            f"DEFAULT_CATALOG:{catalog}",
            *toggle_vars,
            "--outputdir",
            str(out_path),
            str(suite_path),
        ]

        self.logger.info(
            "Running configure product discovery settings test for org %s: %s",
            org_name,
            " ".join(cmd),
        )
        result = subprocess.run(
            cmd,
            cwd=str(repo_root),
            capture_output=True,
            text=True,
        )
        failures = []
        if result.returncode != 0:
            self.logger.error("Robot stdout: %s", result.stdout)
            self.logger.error("Robot stderr: %s", result.stderr)
            failures.append(
                f"Configure product discovery settings test failed (exit code {result.returncode}). "
                f"Check {out_path / 'log.html'} for details."
            )
        # After a failed suite too: a retry would take a flow this run lost as the one to keep.
        flow_after, kept = None, False
        try:
            flow_after = discover_products_flow(org_name, str(repo_root), "after")
        except Exception as exc:
            failures.append(f"Whether the discover-products flow is still {flow_before or 'empty'} is not known: {exc}")
        else:
            kept = flow_after == flow_before
        if flow_after is not None and not kept:
            failures.append(
                "The discover-products flow in Product Discovery Settings changed while the Default Catalog was "
                f"set: it was {flow_before or 'empty'} and is now {flow_after or 'empty'}. Before running "
                "this task again, deploy a settings file with the flow you want: "
                "skills/product-catalog-loading/references/browsing-setup.md, Select the flow and the procedure.")
        if not kept:
            failures.append(FLOW_NOT_KEPT)
        if failures:
            raise RuntimeError("\n".join(failures))
        self.logger.info(
            "Product Discovery Settings configured: Default Catalog set to '%s'; discover-products flow "
            "still %s.", catalog, flow_after or "empty"
        )
