"""Set the Default Catalog in Product Discovery Settings, and turn on optional toggles there.

The Default Catalog is a settings field that holds the catalog's record id. The task finds the catalog
by name, deploys a settings file with only that field, and reads the settings back: the field must hold
the id, and no other field may have changed. A deploy keeps the fields a settings file does not name,
and it accepts an id or a name that does not exist, so the read-back is the check. Must run after the
product data that holds the catalog has been loaded.

No Settings metadata type exposes the toggles (todo 250), so a Robot suite turns them on, and runs only
when one is asked for: Partial Search, Price Book Filtering, Product Catalog Management Cache and List
Price from Cache. Each is off unless its option is true, and the task never turns one off.
index_and_search (todo 519) turns on Index and Search, and Partial Search with it. The settings are read
before and after the suite too, and none may have changed.
"""

import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path

# Import repo `tasks.*` before cumulusci (see tasks/rlm_configure_search_index.py).
from tasks.robot_utils import check_urllib3_for_robot, robot_results_dir, scratch_org_arguments
from tasks.soql_utils import option_flag, option_text, project_api_version, soql_quote, without_org
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from sf_errors import parse_sf_json, sf_error_detail  # noqa: E402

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

CATALOG_FIELD = "prodDiscDefaultCatalogOrgValue"
METADATA_NS = "http://soap.sforce.com/2006/04/metadata"
# The last line of any error once a change has started and the settings are not confirmed. The build harness
# classes a failure by its last line with a word such as "error", and retries by itself one that reads like a
# timeout (or holds "429", as a path can). A retry would find the catalog set and pass, so this line stays
# short, to survive wrapping.
SETTINGS_NOT_KEPT = "Error: Product Discovery settings changed or unknown. Check them, then rerun."
SETTINGS_PAGE = "skills/product-catalog-loading/references/browsing-setup.md"
COMPARE_FIRST = ("A rerun may find the catalog set and pass without comparing the other fields, so compare them first: "
                 f"the settings from before the change are in the log above, and {SETTINGS_PAGE}, "
                 "After any of these changes, says how to read them now.")


def _sf(args: list, username: str, cwd: str, doing: str) -> dict:
    """The JSON result of one sf command, or an error that says what was being done."""
    result = subprocess.run(["sf", *args, "--target-org", username, "--json"], cwd=cwd, capture_output=True, text=True)
    if result.returncode != 0:
        raise CommandException(f"{doing} failed: {sf_error_detail(result)}")
    payload = (parse_sf_json(result.stdout) or {}).get("result")
    if not isinstance(payload, dict):
        raise CommandException(f"{doing} returned no readable result.")
    return payload


def read_settings(username: str, cwd: str, member: str = "ProductDiscovery", label: str = "Product Discovery") -> dict:
    """The org's Product Discovery settings, or those of another settings ``member``, field name to value."""
    with tempfile.TemporaryDirectory(prefix="product-discovery-") as tmp:
        _sf(["project", "retrieve", "start", "--metadata", f"Settings:{member}",
             "--target-metadata-dir", tmp, "--unzip", "--wait", "10"],
            username, cwd, f"Reading the {label} settings")
        # sf exits 0 for a component it cannot find and writes no file for it.
        files = list(Path(tmp).rglob(f"{member}.settings"))
        if len(files) != 1:
            raise CommandException(f"Expected one {member}.settings in the retrieve, found {len(files)}.")
        return {field.tag.rpartition("}")[2]: (field.text or "").strip() for field in ET.parse(files[0]).getroot()}


def find_catalog(name: str, stored: str, username: str, cwd: str) -> str:
    """The id of the catalog called ``name``. When several share it, the stored one if it is among them."""
    # SOQL compares text without case; the names are compared again so another catalog is never taken.
    records = _sf(["data", "query", "--query", f"SELECT Id, Name FROM ProductCatalog WHERE Name = {soql_quote(name)}"],
                  username, cwd, f"Finding the catalog '{name}'")["records"]
    ids = [record["Id"] for record in records if record["Name"] == name]
    if stored in ids:
        return stored
    if not ids:
        raise CommandException(f"No catalog is called '{name}'. Load the product data that holds it, or pass "
                               "default_catalog with the exact name.")
    if len(ids) > 1:
        raise CommandException(f"{len(ids)} catalogs are called '{name}', so which one to use is not known.")
    return ids[0]


def deploy_field(field: str, value: str, what: str, username: str, cwd: str, api_version: str) -> None:
    """Deploy a Product Discovery settings file with only ``field``; ``what`` names it in an error."""
    with tempfile.TemporaryDirectory(prefix="product-discovery-") as tmp:
        folder = Path(tmp) / "settings"
        folder.mkdir()
        (Path(tmp) / "package.xml").write_text(
            f'<?xml version="1.0" encoding="UTF-8"?>\n<Package xmlns="{METADATA_NS}"><types>'
            f"<members>ProductDiscovery</members><name>Settings</name></types><version>{api_version}</version>"
            "</Package>\n", encoding="utf-8")
        (folder / "ProductDiscovery.settings").write_text(
            f'<?xml version="1.0" encoding="UTF-8"?>\n<ProductDiscoverySettings xmlns="{METADATA_NS}">'
            f"<{field}>{value}</{field}></ProductDiscoverySettings>\n", encoding="utf-8")
        result = _sf(["project", "deploy", "start", "--metadata-dir", tmp, "--wait", "10"],
                     username, cwd, f"Deploying {what}")
        if result.get("status") != "Succeeded":
            raise CommandException(f"Deploying {what} ended as {result.get('status')}.")


def _not_kept(problem: str) -> RuntimeError:
    return RuntimeError(f"{problem}\n{COMPARE_FIRST}\n{SETTINGS_NOT_KEPT}")


def check_settings(wanted: dict, done: str, username: str, cwd: str) -> None:
    """Read the settings after ``done`` and require every field to be as in ``wanted``, and no other to be set."""
    try:
        after = read_settings(username, cwd)
    except Exception as exc:
        raise _not_kept(f"{done}, but the Product Discovery settings could not be read back: {exc}") from None
    wrong = [f"{field} is {after.get(field) or 'empty'}, expected {wanted.get(field) or 'empty'}"
             for field in sorted({*wanted, *after}) if after.get(field, "") != wanted.get(field, "")]
    if wrong:
        raise _not_kept(f"{done}, but the Product Discovery settings are not as expected: {'; '.join(wrong)}. "
                        "To set a field back, deploy a settings file with it: "
                        f"{SETTINGS_PAGE}, Select the flow and the procedure.")


def set_default_catalog(name: str, username: str, cwd: str, api_version: str, logger) -> bool:
    """Make the catalog called ``name`` the default. False when it already was."""
    before = read_settings(username, cwd)
    catalog_id = find_catalog(name, before.get(CATALOG_FIELD, ""), username, cwd)
    if before.get(CATALOG_FIELD) == catalog_id:
        return False
    # In the log before the deploy, so that a run that fails or is stopped here leaves the values to compare with.
    logger.info("Product Discovery settings before the deploy: %s", before)
    try:
        deploy_field(CATALOG_FIELD, catalog_id, "the Default Catalog", username, cwd, api_version)
    except Exception as exc:
        # A deploy that sf gave up on can still land, so its failure is not known to have changed nothing.
        raise _not_kept(f"Setting the Default Catalog to '{name}' was not confirmed: {exc}") from None
    check_settings({**before, CATALOG_FIELD: catalog_id}, f"The Default Catalog was set to '{name}'", username, cwd)
    return True


class ConfigureProductDiscoverySettings(BaseSalesforceTask):
    """Set the Default Catalog by a settings deploy, then run the Robot suite for the toggles asked for."""

    task_options = {
        "suite": {
            "description": "Path to the Robot suite that turns on the toggles. Not run when none is asked for.",
            "required": False,
        },
        "outputdir": {
            "description": "Parent directory for Robot output; each run gets its own <suite>_<timestamp> folder.",
            "required": False,
        },
        "default_catalog": {
            "description": "Exact name of the catalog to make the Default Catalog.",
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
        catalog = option_text(self.options.get("default_catalog"), "default_catalog", TaskOptionsError) or DEFAULT_CATALOG
        toggles = {variable: option_flag(self.options.get(option), option, TaskOptionsError)
                   for option, variable in OPTIONAL_TOGGLES.items()}

        changed = set_default_catalog(catalog, org_name, str(repo_root),
                                      project_api_version(self.project_config, TaskOptionsError), self.logger)
        self.logger.info("Default Catalog %s '%s'.", "set to" if changed else "is already", catalog)
        if any(toggles.values()):
            self._turn_on_toggles(org_name, repo_root, toggles)

    def _turn_on_toggles(self, org_name, repo_root, toggles):
        check_urllib3_for_robot(task_name="ConfigureProductDiscoverySettings")
        suite_path = repo_root / (self.options.get("suite") or DEFAULT_SUITE)
        if not suite_path.exists():
            raise FileNotFoundError(f"Robot suite not found: {suite_path}")
        out_path = robot_results_dir(repo_root / (self.options.get("outputdir") or DEFAULT_OUTPUT_DIR), suite_path)
        cmd = [sys.executable, "-m", "robot", "--variable", f"ORG_ALIAS:{org_name}",
               *scratch_org_arguments(self.org_config)]
        for variable, on in toggles.items():
            cmd += ["--variable", f"{variable}:{'true' if on else 'false'}"]
        cmd += ["--outputdir", str(out_path), str(suite_path)]

        before = read_settings(org_name, str(repo_root))
        self.logger.info("Product Discovery settings before the toggles: %s", before)
        # No org identifier: a CCI name can be the username, an email address, and the log is kept.
        # The command is not logged, because its variables name the org.
        self.logger.info("Turning on Product Discovery toggles for the target org: %s", suite_path)
        result = subprocess.run(cmd, cwd=str(repo_root), capture_output=True, text=True)
        if result.returncode != 0:
            self.logger.error("Robot stdout: %s", without_org(result.stdout, self.org_config))
            self.logger.error("Robot stderr: %s", without_org(result.stderr, self.org_config))
        # No toggle is a settings field, so none of the fields may differ. Compared before a failed suite is
        # reported too: a rerun would start from the settings as they are then.
        check_settings(before, f"The Robot suite for the toggles ended with exit code {result.returncode} ({out_path / 'log.html'})",
                       org_name, str(repo_root))
        if result.returncode != 0:
            raise RuntimeError(
                f"Configure product discovery settings test failed (exit code {result.returncode}). "
                f"Check {out_path / 'log.html'} for details."
            )
        self.logger.info("Product Discovery toggles are on: %s.",
                         ", ".join(variable for variable, on in toggles.items() if on))
