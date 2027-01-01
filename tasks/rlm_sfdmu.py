import json
import os
import re
import requests
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
from abc import abstractmethod
from typing import Dict, Any, List, Optional

# Bootstrap the repo's scripts/ dir onto sys.path so the shared SFDMU parsing
# primitives (`sfdmu_export`) resolve when this task module is imported by CCI.
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "scripts"))
import sfdmu_export  # noqa: E402  (after the path bootstrap above)
import sfdmu_conditional_steps  # noqa: E402
import sfdmu_id_lookups  # noqa: E402
from sf_errors import sf_error_detail  # noqa: E402

# ANSI escape code pattern for stripping color codes from subprocess output.
# SFDMU and other CLI tools emit color codes; stripping them improves log readability.
ANSI_ESCAPE_PATTERN = re.compile(r'\x1b\[[0-9;]*m')

# Import before CumulusCI: cumulusci's project_config does sys.modules.setdefault("tasks", <synthetic>) and then
# sets tasks.__path__ = [], which empties the repo package's path, so a later `tasks.soql_utils` import fails.
from tasks.soql_utils import option_flag, project_api_version, require_identifier, soql_quote

# Note: If CumulusCI is not installed, you'll need to install it or mock these imports for development.
try:
    from cumulusci.core.config import ScratchOrgConfig
    from cumulusci.tasks.salesforce import BaseSalesforceTask
    from cumulusci.tasks.sfdx import SFDXBaseTask
    from cumulusci.core.exceptions import TaskOptionsError, CommandException
    from cumulusci.core.keychain import BaseProjectKeychain
except ImportError:
    print("CumulusCI not found. Please install it or mock these imports for development.")
    # For development without CumulusCI, you can use:
    # ScratchOrgConfig = object
    # SFDXBaseTask = object
    # TaskOptionsError = Exception
    # CommandException = Exception
    # BaseProjectKeychain = object

# Constants
LOAD_COMMAND = "sf sfdmu run --sourceusername CSVFILE --targetusername {targetusername} -p {pathtoexportjson} --canmodify {instanceurl} --noprompt --verbose"
SCRATCHORG_LOAD_COMMAND = "sf sfdmu run --sourceusername CSVFILE --targetusername {targetusername} -p {pathtoexportjson} --canmodify {instanceurl} --noprompt --verbose"
EXTRACT_COMMAND = "sf sfdmu run --sourceusername {sourceusername} --targetusername CSVFILE -p {pathtoexportjson} --noprompt --verbose"
EXPORT_JSON_FILENAME = "export.json"
TEMP_PLAN_PREFIX = "sfdmu_load_"  # after a kill, scripts/build_harness/harness/execution.py looks for sfdmu_*
SFDMU_RUNTIME_DIRS = ("source", "target", "reports")  # SFDMU run output inside a plan dir
DRO_ASSIGNED_TO_PLACEHOLDER = "__DRO_ASSIGNED_TO_USER__"
DRO_CSV_FILES_TO_REPLACE = ("FulfillmentStepDefinition.csv", "User.csv", "UserAndGroup.csv")


def strip_ansi_codes(text: str) -> str:
    """Strip ANSI escape codes from subprocess output for readable logs."""
    return ANSI_ESCAPE_PATTERN.sub('', text)


def target_org_user_name(username) -> str:
    """Query the org of `username` for that user's Name (dynamic_assigned_to_user)."""
    if not username or "@" not in str(username):
        raise CommandException(
            "dynamic_assigned_to_user requires an org with a username (e.g. scratch or connected org). "
            "Cannot determine user when target is token-only."
        )
    # Use username for -o so SF CLI finds the org (CCI org name like 'tfid-cdo' may not be a valid CLI alias)
    org_for_cli = str(username)
    query = "SELECT Name FROM User WHERE Username = " + soql_quote(org_for_cli)
    result = subprocess.run(
        ["sf", "data", "query", "-q", query, "-o", org_for_cli, "--json"],
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        raise CommandException(f"Failed to query User Name: {sf_error_detail(result)}")
    out = json.loads(result.stdout)
    records = out.get("result", {}).get("records") or []
    if not records:
        raise CommandException("No User record found for target org username.")
    name = records[0].get("Name")
    if not name:
        raise CommandException("User record has no Name.")
    return name


def replace_assigned_to_placeholder(plan_dir: str, placeholder: str, user_name: str, log) -> None:
    """Replace the DRO assigned-to placeholder with `user_name` in a (temp) plan copy's CSVs."""
    for filename in DRO_CSV_FILES_TO_REPLACE:
        path = os.path.join(plan_dir, filename)
        if not os.path.isfile(path):
            continue
        with open(path, "r", encoding="utf-8", newline="") as f:
            content = f.read()
        if placeholder not in content:
            continue
        with open(path, "w", encoding="utf-8", newline="") as f:
            f.write(content.replace(placeholder, user_name))
        log(f"Replaced placeholder in {filename}")


def derive_qb_reference_plan_dir(plan_dir: str) -> Optional[str]:
    """Derive the qb/en-US 'golden' sibling of a variant plan directory.

    Plans live at ``datasets/sfdmu/<variant>/<locale>/<variant>-<suffix>`` (e.g.
    ``datasets/sfdmu/q3/en-US/q3-rates``).  The canonical reference is the qb,
    en-US plan with the same suffix (``datasets/sfdmu/qb/en-US/qb-rates``).  ja
    plans (``datasets/sfdmu/qb/ja/qb-pricing``) derive to their en-US counterpart.

    Returns the reference path only when it exists on disk and differs from the
    plan itself (so qb/en-US plans don't align to themselves); otherwise None.
    """
    plan_dir = os.path.normpath(plan_dir)
    parts = plan_dir.split(os.sep)
    try:
        sroot = len(parts) - 1 - parts[::-1].index("sfdmu")
    except ValueError:
        return None
    sfdmu_root = os.sep.join(parts[: sroot + 1])
    plan_name = parts[-1]
    if "-" not in plan_name:
        return None
    suffix = plan_name.split("-", 1)[1]
    reference = os.path.join(sfdmu_root, "qb", "en-US", f"qb-{suffix}")
    if os.path.normpath(reference) == plan_dir:
        return None
    if not os.path.isfile(os.path.join(reference, EXPORT_JSON_FILENAME)):
        return None
    return reference


def run_post_process_script(
    extraction_dir: str,
    plan_dir: str,
    output_dir: str,
    cwd: Optional[str] = None,
    logger: Optional[Any] = None,
    reference_plan_dir: Optional[str] = None,
    code_map_file: Optional[str] = None,
    copy_to_plan: bool = False,
) -> None:
    """Run post_process_extraction.py to make extracted CSVs v5 import-ready ($$ columns, header normalization).
    Shared by ExtractSFDMUData and TestSFDMUIdempotency.

    When ``reference_plan_dir`` is given it is passed as ``--reference-plan-dir`` so
    the processed CSVs are aligned to that reference plan's (golden) column schema
    rather than to the target plan's own (possibly stale) CSVs.

    When ``code_map_file`` is given it is passed as ``--code-map-file`` so the
    post-process can backfill cross-object externalId code components (e.g.
    UsageResource.Code) that SFDMU blanked to #N/A during extraction.
    """
    cwd = cwd or os.getcwd()
    script = os.path.join(cwd, "scripts", "post_process_extraction.py")
    if not os.path.isfile(script):
        raise FileNotFoundError(f"Post-process script not found: {script}")
    cmd = [sys.executable, script, extraction_dir, plan_dir, "--output-dir", output_dir]
    if reference_plan_dir:
        cmd += ["--reference-plan-dir", reference_plan_dir]
    if code_map_file:
        cmd += ["--code-map-file", code_map_file]
    if copy_to_plan:
        cmd += ["--copy-to-plan"]
    if logger:
        logger.info(f"Running post-process: {shlex.join(cmd)}")
    result = subprocess.run(cmd, capture_output=True, text=True, cwd=cwd)
    if logger:
        for line in (result.stdout or "").splitlines():
            logger.info(strip_ansi_codes(line))
    if result.returncode != 0:
        if logger:
            for line in (result.stderr or "").splitlines():
                logger.error(strip_ansi_codes(line))
        raise CommandException(f"Post-process failed with exit code {result.returncode}")
    if logger and result.stderr:
        for line in result.stderr.splitlines():
            logger.warning(strip_ansi_codes(line))


def copy_plan_control_files(plan_dir: str, dest_dir: str) -> None:
    """Copy the files that make `dest_dir` loadable as `plan_dir`: export.json and, when the plan
    has them, its parent_id_lookups.json and conditional_steps.json. Without the lookups file a
    processed extraction of a lookup plan loads with no Ids for its children's matching key; without
    the conditions file it loads steps the org cannot run."""
    shutil.copy2(os.path.join(plan_dir, EXPORT_JSON_FILENAME), os.path.join(dest_dir, EXPORT_JSON_FILENAME))
    lookups_src = os.path.join(plan_dir, sfdmu_id_lookups.LOOKUPS_FILENAME)
    if os.path.isfile(lookups_src):
        shutil.copy2(lookups_src, os.path.join(dest_dir, sfdmu_id_lookups.LOOKUPS_FILENAME))
    conditions_src = os.path.join(plan_dir, sfdmu_conditional_steps.CONDITIONS_FILENAME)
    if os.path.isfile(conditions_src):
        shutil.copy2(conditions_src, os.path.join(dest_dir, sfdmu_conditional_steps.CONDITIONS_FILENAME))


def redact_secret(text: str, *secrets: Optional[str]) -> str:
    """`text` with every occurrence of each of `secrets` (access tokens) masked, for logging.

    On a non-scratch org with no username option, the token itself is SFDMU's org name
    (`--targetusername`, `orgs[].name`), so it appears in commands, export.json and possibly
    SFDMU's own output beyond the `accessToken` field. Pass every token the task holds (an
    `accesstoken` option can differ from the org's). What SFDMU receives is unchanged; only
    what is logged is masked."""
    text = str(text)
    for secret in sorted({str(s) for s in secrets if s}, key=len, reverse=True):
        text = text.replace(secret, "<redacted>")
    return text


def redact_task_secrets(task, text) -> str:
    """`text` safe to log from an SFDMU task: every access token it holds masked (the
    `accesstoken` option and the org's, which can differ). Never raises: a task that hasn't
    resolved its credentials yet has nothing to mask."""
    secrets = [getattr(task, "accesstoken", None)]
    try:
        secrets.append(getattr(getattr(task, "org_config", None), "access_token", None))
    except Exception:
        pass
    return redact_secret(text, *secrets)


def sfdmu_cli_org(org_config, explicit: Optional[str] = None) -> str:
    """Org for `sf` CLI calls: the scratch username, else `explicit` (a username/alias task
    option) or `org_config.username`. Never the access token (it fails CLI auth and leaks into
    logs). Scratch orgs ignore `explicit`, as the SFDMU commands do."""
    if isinstance(org_config, ScratchOrgConfig):
        return org_config.username
    org = explicit or getattr(org_config, "username", None)
    if not org:
        raise TaskOptionsError(
            "No username/alias for Salesforce CLI calls. Set the task's username option or use an "
            "org with org_config.username; the access token is never passed to the CLI.")
    return str(org)


def sf_query_records(org: str, soql: str) -> List[dict]:
    """All records for `soql` on `org` (`sf data query --json`); raises on any failure."""
    result = subprocess.run(["sf", "data", "query", "-q", soql, "-o", org, "--json"],
                            capture_output=True, text=True)
    try:
        payload = json.loads(result.stdout or "{}")
    except json.JSONDecodeError:
        payload = {}
    if result.returncode != 0 or payload.get("status", 0) != 0:
        detail = sf_error_detail(result)
        raise CommandException(f"sf data query failed ({soql}): {detail}")
    return payload.get("result", {}).get("records") or []


def clear_credentials_under(directory: str, warn) -> List[str]:
    """Empty `orgs` in every export.json under `directory` and return the files changed. Never raises;
    an unreadable file is reported through `warn`."""
    cleared = []
    for root, _dirs, files in os.walk(directory):
        if EXPORT_JSON_FILENAME not in files:
            continue
        path = os.path.join(root, EXPORT_JSON_FILENAME)
        try:
            with open(path, "r") as f:
                data = json.load(f)
            if data.get("orgs"):
                data["orgs"] = []
                with open(path, "w") as f:
                    json.dump(data, f, indent=2)
                cleared.append(path)
        except Exception as e:
            warn(f"Could not clear credentials from {path}: {e}")
    return cleared


def _uncleared_export_json(folder: str, names: List[str]) -> List[str]:
    """For copytree: leave out an export.json that still holds a token, because it could not be parsed."""
    if EXPORT_JSON_FILENAME in names:
        with open(os.path.join(folder, EXPORT_JSON_FILENAME), "rb") as f:
            if b"accessToken" in f.read():
                return [EXPORT_JSON_FILENAME]
    return []


def copy_plan_to_temp(plan_dir: str, warn) -> str:
    """A copy of the plan outside the checkout, for one load. Returns its path; the caller deletes it.

    SFDMU reads the org's access token from export.json, and a load that is killed cleans nothing up, so
    the token must never be in a tracked file. It also keeps per-org edits out of the tracked CSVs, and
    two loads of one plan apart. An earlier run's SFDMU output is not copied.
    """
    if not os.path.isdir(plan_dir):
        raise FileNotFoundError(f"Path to export.json is not valid: {plan_dir}")
    export_json = os.path.join(plan_dir, EXPORT_JSON_FILENAME)
    if not os.path.isfile(export_json):
        raise FileNotFoundError(f"export.json is missing: {export_json}")
    # Loads used to write the token into the plan itself, and a killed one left it there.
    for path in clear_credentials_under(plan_dir, warn):
        warn(f"{path} named an org under `orgs`. Earlier versions left the org's access token there when a load "
             "was killed. The entry is removed now: do not commit an older copy of that file.")
    temp_dir = tempfile.mkdtemp(prefix=TEMP_PLAN_PREFIX)
    try:
        shutil.copytree(plan_dir, temp_dir, dirs_exist_ok=True, ignore=lambda folder, names: (
            set(SFDMU_RUNTIME_DIRS) & set(names) if folder == plan_dir else ()))
        os.chmod(temp_dir, 0o700)  # copytree gave it the plan's mode, and the token is written here
    except BaseException:
        shutil.rmtree(temp_dir, ignore_errors=True)
        raise
    return temp_dir


def finish_temp_plan(temp_dir: str, plan_dir: str, logger, plan_stays: bool = True) -> None:
    """Delete a load's temp copy, after putting SFDMU's output (source/, target/, reports/) beside the plan.

    Never raises: the load has already passed or failed, and that is what the task must report."""
    try:
        os.remove(os.path.join(temp_dir, EXPORT_JSON_FILENAME))  # first: it holds the access token
    except FileNotFoundError:
        pass
    except OSError as e:
        logger.warning(f"Could not delete export.json in {temp_dir}: {e}")
    saved = []
    for name in SFDMU_RUNTIME_DIRS:
        output, kept = os.path.join(temp_dir, name), os.path.join(plan_dir, name)
        if os.path.isdir(output):
            try:
                shutil.rmtree(kept, ignore_errors=True)
                shutil.copytree(output, kept, dirs_exist_ok=True)
                saved.append(f"{name}/")
            except OSError as e:
                logger.warning(f"Could not keep SFDMU's {name}/ in {plan_dir}: {e}")
    if saved and plan_stays:  # the paths that SFDMU printed are in the temp copy
        logger.info(f"What SFDMU wrote is in {plan_dir}: {', '.join(saved)}")
    shutil.rmtree(temp_dir, ignore_errors=True)
    if os.path.exists(temp_dir):
        logger.warning(f"Could not delete {temp_dir}. Its export.json may hold the org's access token: delete it yourself.")


class LoadSFDMUData(SFDXBaseTask, BaseSalesforceTask):
    keychain_class = BaseProjectKeychain
    task_options: Dict[str, Dict[str, Any]] = {
        "pathtoexportjson": {
            "description": "Directory path to the export.json to upload",
            "required": True
        },
        "targetusername": {
            "description": "Username or alias of the account that will be used to upload the data (defaults to the org's; never logged if it is a token)",
            "required": False
        },
        "instanceurl": {
            "description": "Instance url for the targetusername.",
            "required": False
        },
        "accesstoken": {
            "description": "Passed in accesstoken associated to the targetusername and instance url.",
            "required": False
        },
        "dynamic_assigned_to_user": {
            "description": "If true, query the target org for the default user's Name and replace the placeholder in DRO CSVs (FulfillmentStepDefinition.csv, User.csv, UserAndGroup.csv) so one plan works for both scratch (User User) and TSO (Admin User).",
            "required": False
        },
        "sync_objectset_source_to_source": {
            "description": "If true, before running SFDMU copy objectset_source/object-set-* into source/object-set-* so object set 2+ use the version-controlled CSVs as source (avoids org-export overwriting desired state for billing etc.).",
            "required": False
        },
        "object_sets": {
            "description": "Optional list of 0-based object set indices to run (e.g. [0] for Pass 1 only, [1, 2] for Pass 2 and 3). If omitted, all object sets run.",
            "required": False
        },
        "assigned_to_placeholder": {
            "description": "Placeholder string in DRO CSVs to replace with the target org user's Name. Used when dynamic_assigned_to_user is true.",
            "required": False
        },
        "simulation": {
            "description": "If true, run SFDMU in simulation mode (dry run without writing to the target org).",
            "required": False
        },
        "fail_on_row_errors": {
            "description": "Default true: after a successful run, read the plan's target/*_target.csv files and FAIL if any row has an Errors value (SFDMU exits 0 and logs Inserted N even when Salesforce rejects every row). Set false to log the rejected rows as a warning instead.",
            "required": False
        },
        "ignore_row_errors_for": {
            "description": "Known, harmless row rejections: logged as a warning, never failing. A list of object API names, or a mapping of object -> expected error substring (then only rejections whose every error contains it are ignored; a new kind still fails). Any other object's rejections still fail. Prefer this to fail_on_row_errors false, which hides every object's rejections.",
            "required": False
        },
        "fail_on_dropped_fields": {
            "description": "Default true: FAIL when SFDMU left out a field because the org lacks it and a row of the plan's CSV has a value for it (SFDMU exits 0 and loads the other fields). Set false to log those fields as a warning instead.",
            "required": False
        },
        "ignore_dropped_fields": {
            "description": "Fields that some orgs lack and that the load may leave out there: logged as a warning, never failing. A list of Object.Field names (a lookup by its Id field). Any other dropped field still fails.",
            "required": False
        }
    }

    def _sync_objectset_source_to_source(self) -> None:
        """Copy objectset_source/object-set-* into source so SFDMU uses version-controlled CSVs.
        Object set 1: also copy to plan root (base) so Pass 1 uses our composites; copy to source/ with _source suffix.
        Object sets 2+ use source/object-set-N only.
        Set 1 must have BillingPolicy (no default treatment) and BillingTreatment so lookups resolve in order.
        """
        self._ensure_temp_plan_copy()
        base = self.pathtoexportjson
        objectset_source_dir = os.path.join(base, "objectset_source")
        source_dir = os.path.join(base, "source")
        if not os.path.isdir(objectset_source_dir):
            return
        for name in sorted(os.listdir(objectset_source_dir)):
            # Skip non-canonical names (object-set-1-backup, object-set-01) via the shared
            # matcher — the same rule the SFDMU validator enforces. SFDMU builds the path it
            # reads from the pass index (always canonical), so a loose `startswith` here would
            # copy such a directory into source/ as dead weight SFDMU never reads (pack 161,
            # finding 4). Also skip `object-set-0`: the matcher admits it (returns 0) so the
            # validator can report it as an out-of-range pass, but object sets are 1-based, so
            # for this sync it is one more directory SFDMU never reads — copying it would
            # create a dead `source/object-set-0/`.
            set_number = sfdmu_export.object_set_dir_number(name)  # 1-based, or None
            if set_number is None or set_number < 1:
                continue
            src_set = os.path.join(objectset_source_dir, name)
            if not os.path.isdir(src_set):
                continue
            # Object set 1 uses source/ (root); sets 2+ use source/object-set-N
            if set_number == 1:
                dst_set = source_dir
            else:
                dst_set = os.path.join(source_dir, name)
            os.makedirs(dst_set, exist_ok=True)
            for f in os.listdir(src_set):
                if not f.endswith(".csv"):
                    continue
                src_f = os.path.join(src_set, f)
                dst_name = f.replace(".csv", "_source.csv") if not f.endswith("_source.csv") else f
                dst_f = os.path.join(dst_set, dst_name)
                shutil.copy2(src_f, dst_f)
                self.logger.info(f"Synced objectset_source -> source: {name}/{f} -> {dst_set}/{dst_name}")
                # Pass 1 reads object set 1 from plan root (working dir); overwrite root with object-set-1 so composites match.
                if set_number == 1:
                    root_f = os.path.join(base, f)
                    shutil.copy2(src_f, root_f)
                    self.logger.info(f"Synced object-set-1 to plan root: {name}/{f} -> {root_f}")
                # Some SFDMU versions read object set 2+ by base name (e.g. BillingTreatment.csv); write both base and _source.
                elif not f.endswith("_source.csv"):
                    dst_base = os.path.join(dst_set, f)
                    shutil.copy2(src_f, dst_base)
                    self.logger.info(f"Synced object-set to source (base name): {name}/{f} -> {dst_base}")

    def _prepare_export_json_file(self) -> None:
        """Write the target org and the chosen object sets into the temp copy's export.json."""
        self._ensure_temp_plan_copy()
        export_json_path = os.path.join(self.pathtoexportjson, EXPORT_JSON_FILENAME)
        try:
            with open(export_json_path, "r", encoding="utf-8") as file:
                export_json = json.load(file)

            object_sets = self.options.get("object_sets")
            if object_sets is not None:
                if isinstance(object_sets, str):
                    object_sets = json.loads(object_sets)
                object_sets = [int(i) for i in object_sets]
                all_sets = export_json.get("objectSets", [])
                filtered = [all_sets[i] for i in object_sets if 0 <= i < len(all_sets)]
                if len(filtered) < len(object_sets):
                    raise TaskOptionsError(
                        f"object_sets {object_sets} out of range for {len(all_sets)} object sets"
                    )
                export_json["objectSets"] = filtered
                self.logger.info(f"Running only object sets (0-based): {object_sets}")

            org_data = {
                'name': self.targetusername,
                'accessToken': self.accesstoken,
                'instanceUrl': self.instanceurl
            }
            export_json["orgs"] = [org_data]

            with open(export_json_path, "w") as file:
                json.dump(export_json, file, indent=2)

            # Never log the access token: it lands in CCI logs and CI output.
            # No org identifier either: orgs[] holds the username and the instance address.
            shown = {key: value for key, value in export_json.items() if key != "orgs"}
            self.logger.info("Formatted EXPORT.JSON (orgs left out): "
                             + self._redact(json.dumps(shown, indent=2)))
        except json.JSONDecodeError as e:
            self.logger.error(f"Error parsing export.json: {e}")
            raise
        except IOError as e:
            self.logger.error(f"Error reading/writing export.json: {e}")
            raise

    def _get_target_org_user_name(self) -> str:
        """The target org user's Name (e.g. 'User User' or 'Admin User').

        Deliberately not sfdmu_cli_org: the query matches `Username = '<x>'`, so this needs a real
        username (org_config.username first), not an alias that targetusername may hold."""
        return target_org_user_name(getattr(self.org_config, "username", None) or self.targetusername)

    def _ensure_temp_plan_copy(self) -> None:
        """Point the run at a temp copy of the plan (once): see `copy_plan_to_temp`.

        Every step that writes calls it, so none can touch the tracked plan."""
        if getattr(self, "_temp_plan_dir", None):
            return
        self._temp_plan_dir = copy_plan_to_temp(self.pathtoexportjson, self.logger.warning)
        self.pathtoexportjson = self._temp_plan_dir

    def _apply_parent_id_lookups(self) -> None:
        """Resolve the plan's parent_id_lookups.json against the target org, in the temp copy."""
        if not sfdmu_id_lookups.load_lookups(self.pathtoexportjson):
            return
        self._ensure_temp_plan_copy()
        org = sfdmu_cli_org(self.org_config, self.options.get("targetusername"))
        filled = sfdmu_id_lookups.apply_lookups(
            self.pathtoexportjson, lambda soql: sf_query_records(org, soql), self.logger.info)
        self.logger.info(f"Resolved parent Ids for {filled} row(s) ({sfdmu_id_lookups.LOOKUPS_FILENAME}).")

    def _apply_conditional_steps(self) -> None:
        """Drop the plan's conditional DRO steps whose requirement the target org lacks, in the temp copy."""
        try:
            if not sfdmu_conditional_steps.load_conditions(self.pathtoexportjson):
                return
        except sfdmu_conditional_steps.ConditionalStepError as exc:
            raise CommandException(str(exc))
        self._ensure_temp_plan_copy()
        org = sfdmu_cli_org(self.org_config, self.options.get("targetusername"))
        try:
            sfdmu_conditional_steps.apply_conditions(
                self.pathtoexportjson, lambda soql: sf_query_records(org, soql), self.logger.info)
        except sfdmu_conditional_steps.ConditionalStepError as exc:
            raise CommandException(str(exc))

    def _apply_dynamic_assigned_to_user(self) -> None:
        """Replace the DRO assigned-to placeholder with the target org user's Name, in the temp copy."""
        placeholder = self.options.get("assigned_to_placeholder") or DRO_ASSIGNED_TO_PLACEHOLDER
        user_name = self._get_target_org_user_name()
        self.logger.info(f"Replacing DRO assigned-to placeholder with target org user Name: {user_name}")
        self._ensure_temp_plan_copy()
        replace_assigned_to_placeholder(self._temp_plan_dir, placeholder, user_name, self.logger.info)

    def _set_project_defaults(self, instanceurl: str) -> None:
        try:
            subprocess.run(["sf", "config set", f"instanceUrl={instanceurl}"], 
                           check=True, capture_output=True, text=True)
        except subprocess.CalledProcessError as e:
            self.logger.error(f"Error setting project defaults: {e}")
            raise CommandException(f"Error setting project defaults: {e}")

    def _init_options(self, kwargs: Dict[str, Any]) -> None:
        super(LoadSFDMUData, self)._init_options(kwargs)
        self.env = self._get_env()
        self.keychain: Optional[BaseProjectKeychain] = None

    def _redact(self, text) -> str:
        return redact_task_secrets(self, text)

    @property
    def keychain_cls(self):
        return self.get_keychain_class() or self.keychain_class

    @abstractmethod
    def get_keychain_class(self):
        return None

    @property
    def keychain_key(self):
        return self.get_keychain_key()

    @abstractmethod
    def get_keychain_key(self):
        return None
    
    def _load_keychain(self) -> None:
        if self.keychain is not None:
            return

        keychain_key = self.keychain_key if self.keychain_cls.encrypted else None

        if self.project_config is None:
            self.keychain = self.keychain_cls(self.universal_config, keychain_key)
        else:
            self.keychain = self.keychain_cls(self.project_config, keychain_key)
            self.project_config.keychain = self.keychain

    def _prep_runtime(self) -> None:
        # First, so a bad value fails before any side effect (temp copy, export.json rewrite).
        self._row_error_ignores = _parse_row_error_ignores(self.options.get("ignore_row_errors_for"))
        # The boolean options too, though some are read only after the load: a refused one must
        # fail before the temp copy, the export.json rewrite or the run.
        self._dropped_field_ignores = _parse_dropped_field_ignores(self.options.get("ignore_dropped_fields"))
        for name in ("dynamic_assigned_to_user", "sync_objectset_source_to_source", "simulation"):
            _as_bool(self.options.get(name), name)
        for name in ("fail_on_row_errors", "fail_on_dropped_fields"):
            _as_bool(self.options.get(name), name, default=True)
        self._load_keychain()
        
        self.pathtoexportjson = self.options.get("pathtoexportjson", "datasets/sfdmu/")

        if isinstance(self.org_config, ScratchOrgConfig):
            self.targetusername = self.org_config.username
        else:
            self.targetusername = self.options.get("targetusername") or self.org_config.access_token

        self.accesstoken = self.options.get("accesstoken") or self.org_config.access_token
        self.instanceurl = self.options.get("instanceurl") or self.org_config.instance_url

        # From here on self.pathtoexportjson is a temp copy, which _run_task's finally deletes.
        self._ensure_temp_plan_copy()
        if _as_bool(self.options.get("dynamic_assigned_to_user"), "dynamic_assigned_to_user"):
            self._apply_dynamic_assigned_to_user()
        self._apply_parent_id_lookups()
        self._apply_conditional_steps()
        # Was raw truthiness: `-o sync_objectset_source_to_source false` is the truthy string "false".
        if _as_bool(self.options.get("sync_objectset_source_to_source"), "sync_objectset_source_to_source"):
            self._sync_objectset_source_to_source()
        self._prepare_export_json_file()
    
    def _run_task(self) -> None:
        self._temp_plan_dir = None
        try:
            self._prep_runtime()
            
            self.logger.info(f'Target Path: {self.pathtoexportjson}')
            self.logger.info(f'Current Working Directory: {self.options.get("dir")}')
            
            cmd = self._get_command()
            # No org identifier: a CCI name can be the username, an email address, and the log is kept.
            # The command is not logged, because its arguments name the org.
            simulation = " (simulation)" if _as_bool(self.options.get("simulation"), "simulation") else ""
            self.logger.info(f"Running the SFDMU load{simulation} for the target org: {self.pathtoexportjson}")
            result = subprocess.run(cmd, shell=True, capture_output=True, text=True, cwd=self.options.get("dir"))
            
            if result.returncode != 0:
                self.logger.error(f"Command failed with exit code {result.returncode}")
                self.logger.error(f"STDOUT: {self._redact(strip_ansi_codes(result.stdout))}")
                self.logger.error(f"STDERR: {self._redact(strip_ansi_codes(result.stderr))}")
                raise CommandException(f"Command failed with exit code {result.returncode}")

            for line in result.stdout.splitlines():
                self.logger.info(self._redact(strip_ansi_codes(line)))
            log_sfdmu_warnings(self, result.stderr)

            self._check_row_errors()
            self._check_dropped_fields(result.stderr)
            
        except Exception as e:
            self.logger.error(f"An error occurred: {self._redact(e)}")
            raise
        finally:
            if self._temp_plan_dir:
                finish_temp_plan(self._temp_plan_dir, self.options.get("pathtoexportjson", "datasets/sfdmu/"), self.logger)

    def _check_row_errors(self) -> None:
        """Fail (or warn) on rows Salesforce rejected; the exit code does not show them."""
        if _as_bool(self.options.get("simulation"), "simulation"):
            return  # nothing was written, so there is nothing to have been rejected
        if not os.path.isdir(os.path.join(self.pathtoexportjson, "target")):
            # Not expected (SFDMU always writes target/), so say so rather than read as clean.
            self.logger.warning(f"No target/ under {self.pathtoexportjson}; per-row rejection check skipped.")
            return
        found = sfdmu_export.collect_target_row_errors(self.pathtoexportjson)
        if not found:
            return
        known, unknown = sfdmu_export.split_known_row_errors(found, self._row_error_ignores)
        # Blank is the default (fail); it used to read as false and let rejected rows through.
        failing = _as_bool(self.options.get("fail_on_row_errors"), "fail_on_row_errors", default=True)
        plan = self.options.get("pathtoexportjson")
        if known:
            self.logger.warning(
                f"Known row rejections (ignore_row_errors_for) in {plan}:\n"
                + sfdmu_export.format_target_row_errors(known))
        if not unknown:
            return
        total = sum(item["failed"] for item in unknown)
        message = (f"SFDMU reported success, but Salesforce rejected {total} row(s) in "
                   f"{len(unknown)} target file(s) of {plan}:\n"
                   + sfdmu_export.format_target_row_errors(unknown))
        if failing:
            raise CommandException(
                message + "\nFix the plan; if a rejection is known and harmless, list its object "
                "in -o ignore_row_errors_for (or -o fail_on_row_errors false to load anyway).")
        self.logger.warning(message)

    def _check_dropped_fields(self, stderr: str) -> None:
        """Fail (or warn) on fields that SFDMU left out although the plan's CSV fills them."""
        rows = {f"{obj}.{field}": sfdmu_export.count_filled_rows(self.pathtoexportjson, obj, field)
                for obj, field in sfdmu_export.parse_dropped_fields(strip_ansi_codes(stderr))}
        lost = {name: n for name, n in rows.items() if n}
        known = [name for name in lost if name.lower() in self._dropped_field_ignores]
        unknown = [name for name in lost if name not in known]
        plan = self.options.get("pathtoexportjson")
        listed = lambda names: ", ".join(f"{name} ({lost[name]} row(s))" for name in names)
        if known:
            self.logger.warning(f"Not on this org, so not loaded (ignore_dropped_fields) from {plan}: {listed(known)}")
        if not unknown:
            return
        message = (f"SFDMU reported success, but the org lacks fields that {plan} has values for, so it left them "
                   f"out: {listed(unknown)}")
        if _as_bool(self.options.get("fail_on_dropped_fields"), "fail_on_dropped_fields", default=True):
            raise CommandException(
                message + "\nFind what adds the field to the org (a setting, license, "
                "permission or deploy), do that first and run the load again. If orgs like this one never have it, "
                "list it in -o ignore_dropped_fields (or -o fail_on_dropped_fields false to load anyway).")
        self.logger.warning(message)

    def _get_command(self) -> str:
        trimmed_instance_url = self._trim_instance_url(self.instanceurl)
        if not isinstance(self.org_config, ScratchOrgConfig):
            cmd = LOAD_COMMAND.format(
                targetusername=self.targetusername,
                pathtoexportjson=self.pathtoexportjson,
                instanceurl=trimmed_instance_url
            )
        else:
            cmd = SCRATCHORG_LOAD_COMMAND.format(
                targetusername=self.targetusername,
                pathtoexportjson=self.pathtoexportjson,
                instanceurl=trimmed_instance_url
            )
        if _as_bool(self.options.get("simulation"), "simulation"):
            cmd += " --simulation"
        return cmd
        
    def _trim_instance_url(self, url: str) -> str:
        return url.replace("https://", "").replace("http://", "")


def log_sfdmu_warnings(task, stderr) -> None:
    """Log what a successful SFDMU run printed on stderr: its warnings are nowhere else.

    Except its note that a query's relationship fields were moved, which every plan with lookups gets."""
    for line in strip_ansi_codes(stderr or "").splitlines():
        if line.strip() and "Referenced field removed from the script query" not in line:
            task.logger.warning(f"SFDMU: {task._redact(line)}")


def _parse_dropped_field_ignores(value) -> set:
    """`ignore_dropped_fields` (a list, or a comma-separated string) as lower-case Object.Field names."""
    names = value.strip().strip("[]").split(",") if isinstance(value, str) else value or []
    if not isinstance(names, (list, tuple)):
        raise TaskOptionsError(f"ignore_dropped_fields must be a list of Object.Field names, not {value!r}")
    names = {str(name).strip().strip("\"'").lower() for name in names} - {""}
    wrong = sorted(name for name in names if "." not in name)
    if wrong:
        raise TaskOptionsError(f"ignore_dropped_fields: {', '.join(wrong)} is not an Object.Field name")
    return names


def _parse_row_error_ignores(value) -> Dict[str, Optional[str]]:
    """`ignore_row_errors_for`, parsed BEFORE the run so a bad value fails up front.

    A bracketed string from `-o` is read as YAML flow syntax, which also covers JSON, so
    `"[ProrationPolicy]"` and `"{ProrationPolicy: duplicate value found}"` both work.
    """
    if isinstance(value, str) and value.strip()[:1] in "[{":
        try:
            import yaml  # ships with CumulusCI; sfdmu_export stays dependency-free
            value = yaml.safe_load(value)
        except Exception as exc:
            raise TaskOptionsError(f"ignore_row_errors_for: cannot parse {value!r}: {exc}") from exc
    try:
        return sfdmu_export.parse_row_error_ignores(value)
    except (ValueError, TypeError) as exc:
        raise TaskOptionsError(f"ignore_row_errors_for: cannot parse {value!r}: {exc}") from exc


def _as_bool(value, option: str, default: bool = False) -> bool:
    """A CCI option as a bool: `-o name false` arrives as the string "false".

    soql_utils.option_flag: None, blank or whitespace is `default`, padded text is read, and a
    list (which bool() read as True) or a value outside CumulusCI's vocabulary is refused by name.
    """
    return option_flag(value, option, TaskOptionsError, default)


def _sobjects_from_export_json(export_path: str) -> list:
    """Parse export.json and return list of sobject API names (excluding excluded objects).

    Uses the shared SFDMU pass normalization (`sfdmu_export.normalize_object_sets`):
    a flat top-level `objects` becomes a pass, and a non-empty `objects` alongside
    a non-empty `objectSets` is prepended as pass 1 (SFDMU's unshift, pack 168) —
    not dropped, as the old exclusive fallback here did.
    """
    path = os.path.join(export_path, EXPORT_JSON_FILENAME)
    with open(path, "r") as f:
        data = json.load(f)
    sobjects = []
    object_sets = sfdmu_export.normalize_object_sets(data)
    for obj_set in object_sets:
        for obj in obj_set.get("objects", []):
            # JS truthiness, not Python's: SFDMU reads `excluded` in JS, where
            # `[]`/`{}` are truthy and skip the declaration — Python's plain `if`
            # would read them as live and count an object SFDMU never loads (pack
            # 168 now walks the prepended top-level pass through here too).
            if sfdmu_export.is_js_truthy(obj.get("excluded")):
                continue
            # Shared subquery-aware parser: a SELECT-clause subquery's inner FROM is not
            # mistaken for the outer object (`SELECT Id,(SELECT Id FROM Contacts) FROM
            # Account` -> Account), and a non-string query returns "" rather than raising.
            name = sfdmu_export.extract_object_name(obj.get("query", ""))
            if name and name not in sobjects:
                sobjects.append(name)
    return sobjects


class DeleteSFDMUData(BaseSalesforceTask):
    """Delete all records for Insert-operation objects defined in an SFDMU plan.

    Reads the plan's export.json, identifies all non-excluded objects with
    operation=Insert (in array order), and deletes ALL records of those types
    in REVERSE array order — children first, matching SFDMU's deleteOldData
    deletion sequence.

    Shape-agnostic: no WHERE-clause filtering is applied. The full type is
    cleared regardless of which data shape populated it. The plan file is the
    authoritative definition of which object types are managed.

    Intended as the cleanup step before running LoadSFDMUData on a plan that
    uses operation=Insert (without deleteOldData) to support layered data
    shapes: run DeleteSFDMUData once, then run each layered plan in sequence.

    A plan that matches on externalId (Upsert) has no Insert objects to select, so a
    teardown of one names its object types in ``sobjects`` instead. Each must be a type
    the plan writes (declared, not excluded, Insert or Upsert); a Readonly or Update-only
    type such as Product2 is refused. They are still deleted in reverse plan order.
    """

    keychain_class = BaseProjectKeychain
    task_options: Dict[str, Dict[str, Any]] = {
        "pathtoexportjson": {
            "description": (
                "Directory path to the SFDMU plan (same value used by LoadSFDMUData). "
                "export.json is read from this directory to determine which object types "
                "to delete."
            ),
            "required": True,
        },
        "api_version": {
            "description": "Salesforce API version override (e.g. '68.0'). Defaults to org or project version.",
            "required": False,
        },
        "object_sets": {
            "description": (
                "Optional list of 0-based object set indices to include "
                "(e.g. [0] for the first objectSet only). Omit to process all objectSets."
            ),
            "required": False,
        },
        "sobjects": {
            "description": (
                "Optional list of object types to delete instead of the plan's Insert-operation "
                "objects, for a plan that matches on externalId. Each must be one the plan "
                "inserts or upserts (not excluded, not only Readonly/Update); deleted in "
                "reverse plan order."
            ),
            "required": False,
        },
    }

    _BATCH_SIZE = 200  # REST composite sobjects delete limit

    @property
    def _access_token(self) -> str:
        return self.org_config.access_token

    @property
    def _instance_url(self) -> str:
        return self.org_config.instance_url.rstrip("/")

    @property
    def _api_version(self) -> str:
        return (
            project_api_version(self.project_config, TaskOptionsError, "68.0", self.options.get("api_version"))
        )

    @property
    def _auth_headers(self) -> Dict[str, str]:
        return {
            "Authorization": f"Bearer {self._access_token}",
            "Content-Type": "application/json",
        }

    def _run_task(self) -> None:
        plan_dir = self.options.get("pathtoexportjson", "datasets/sfdmu/")
        export_json_path = os.path.join(plan_dir, EXPORT_JSON_FILENAME)

        with open(export_json_path) as f:
            plan = json.load(f)

        # Apply the optional object_sets index filter to the RAW objectSets, THEN normalize —
        # matching LoadSFDMUData/ExtractSFDMUData (_prepare_export_json_file / _prepare_export_json),
        # whose indices refer to the raw `objectSets` array while SFDMU unshifts the top-level
        # `objects` pass at runtime regardless of the filter. Normalizing first would offset every
        # index by the prepended pass, so a both-array plan's object_sets=[0] would delete a
        # different pass than load/extract selected (records left undeleted). Normalizing AFTER the
        # filter keeps the top-level objects pass prepended (pack 168) under one selection contract.
        selected = self.options.get("object_sets")
        if selected is not None:
            if isinstance(selected, str):
                selected = json.loads(selected)
            selected = [int(i) for i in selected]
            raw_sets = plan.get("objectSets")
            if not isinstance(raw_sets, list):
                raw_sets = []
            filtered = [raw_sets[i] for i in selected if 0 <= i < len(raw_sets)]
            if len(filtered) < len(selected):
                raise TaskOptionsError(
                    f"object_sets {selected} out of range for {len(raw_sets)} object sets"
                )
            plan = {**plan, "objectSets": filtered}

        object_sets = sfdmu_export.normalize_object_sets(plan)

        named_set = None
        if self.options.get("sobjects") is not None:
            named = self.options["sobjects"]
            if isinstance(named, str):
                named = named.split(",")
            # An int, a dict or a list item that is not a string (`- ~`) is refused, not stringified.
            if not isinstance(named, (list, tuple)) or not all(isinstance(n, str) for n in named):
                raise TaskOptionsError(
                    f"sobjects must be a comma-separated string or a list of object names, got {named!r}"
                )
            named_set = {n.strip() for n in named} - {""}
            # Given but empty must fail: falling back to Insert mode would delete a different
            # set of types than the caller named (all of them, on a still-Insert plan).
            if not named_set:
                raise TaskOptionsError("sobjects is empty; name at least one object type")

        # Collect Insert-operation objects (or the named ones) in plan array order.
        # Insert mode keeps duplicates so the deletion order mirrors the plan exactly;
        # named mode deletes each type once.
        insert_sobjects: List[str] = []
        declared: set = set()
        for obj_set in object_sets:
            for obj in obj_set.get("objects", []):
                # JS truthiness (see _sobjects_from_export_json): `excluded: []`/`{}`
                # is truthy in SFDMU's JS and skips the object, so this destructive
                # cleanup must not delete its records — Python's plain `if` would.
                if sfdmu_export.is_js_truthy(obj.get("excluded")):
                    continue
                # Shared subquery-aware parser (see _sobjects_from_export_json): a SELECT-clause
                # subquery's inner FROM is not mistaken for the outer object, non-string safe.
                name = sfdmu_export.extract_object_name(obj.get("query", ""))
                if not name:
                    continue
                if named_set is not None:
                    # Only a type the plan writes rows of: a Readonly/Update declaration
                    # (Product2, ProrationPolicy) doesn't make the plan its owner, and this
                    # deletes every record of the type org-wide.
                    if sfdmu_export.resolve_operation(obj.get("operation")) not in ("insert", "upsert"):
                        continue
                    # Once per type: a type declared in two passes is still one delete.
                    if name in named_set and name not in declared:
                        insert_sobjects.append(name)
                    declared.add(name)
                    continue
                # `operation` may be a numeric enum index (SFDMU's ScriptLoader accepts
                # `0`=Insert), which the shared resolver maps to a canonical lowercase
                # name — a plain `.lower()` would raise AttributeError on an int, and a
                # numeric `0` Insert would be missed by a string compare.
                if sfdmu_export.resolve_operation(obj.get("operation")) != "insert":
                    continue
                insert_sobjects.append(name)

        if named_set is not None:
            # A typo or an object the plan doesn't manage must fail, not delete nothing (or,
            # worse, be widened): this task deletes every record of each type org-wide.
            unknown = sorted(named_set - declared)
            if unknown:
                raise TaskOptionsError(
                    f"sobjects {unknown} are not inserted or upserted by {export_json_path} "
                    f"(undeclared, excluded, or only Readonly/Update)"
                )

        if not insert_sobjects:
            self.logger.warning(f"No Insert-operation objects found in {plan_dir}. Nothing to delete.")
            return

        # Reverse = children first, matching SFDMU's deleteOldData sequence.
        deletion_order = list(reversed(insert_sobjects))
        # Validate every name before the first delete, so a bad one cannot stop the run halfway.
        for sobject_name in deletion_order:
            require_identifier(sobject_name, "sobject", CommandException)
        self.logger.info(
            f"Deleting {len(deletion_order)} "
            f"{'named' if named_set is not None else 'Insert-operation'} object type(s) "
            f"in reverse plan order:"
        )
        for i, name in enumerate(deletion_order, 1):
            self.logger.info(f"  {i}. {name}")

        total_deleted = 0
        for sobject_name in deletion_order:
            total_deleted += self._delete_all_records(sobject_name)

        self.logger.info(f"Done. Total records deleted: {total_deleted}")

    def _delete_all_records(self, sobject_name: str) -> int:
        """Query all records of sobject_name and delete via REST composite endpoint.

        Uses allOrNone=false for partial-success semantics: individual failures
        are logged as errors but do not abort deletion of remaining records.
        Returns the count of successfully deleted records.
        """
        query_url = f"{self._instance_url}/services/data/v{self._api_version}/query"
        records: List[dict] = []
        url = query_url
        params: Optional[Dict] = {
            "q": f"SELECT Id FROM {require_identifier(sobject_name, 'sobject', CommandException)}"
        }

        while True:
            resp = requests.get(url, headers=self._auth_headers, params=params)
            if resp.status_code != 200:
                self.logger.error(
                    f"{sobject_name}: SOQL query failed ({resp.status_code}): {resp.text}"
                )
                return 0
            body = resp.json()
            records.extend(body.get("records", []))
            next_url = body.get("nextRecordsUrl")
            if body.get("done", False) or not next_url:
                break
            url = f"{self._instance_url}{next_url}"
            params = None

        count = len(records)
        if count == 0:
            self.logger.info(f"{sobject_name}: 0 records found. Skipping.")
            return 0

        self.logger.info(f"{sobject_name}: Deleting {count} record(s)...")

        ids = [r["Id"] for r in records]
        delete_url = (
            f"{self._instance_url}/services/data/v{self._api_version}/composite/sobjects"
        )
        deleted = 0
        failed = 0

        for i in range(0, len(ids), self._BATCH_SIZE):
            batch = ids[i : i + self._BATCH_SIZE]
            resp = requests.delete(
                delete_url,
                headers=self._auth_headers,
                params={"ids": ",".join(batch), "allOrNone": "false"},
            )
            if resp.status_code != 200:
                self.logger.error(
                    f"{sobject_name}: Batch delete failed ({resp.status_code}): {resp.text}"
                )
                failed += len(batch)
                continue

            for result in resp.json():
                if result.get("success"):
                    deleted += 1
                else:
                    failed += 1
                    for err in result.get("errors", []):
                        self.logger.error(
                            f"{sobject_name}: Failed to delete {result.get('id', '?')}: "
                            f"{err.get('message', err)}"
                        )

        suffix = f" ({failed} failed)" if failed else ""
        self.logger.info(f"{sobject_name}: Deleted {deleted}/{count}{suffix}")
        return deleted


class TestSFDMUIdempotency(SFDXBaseTask, BaseSalesforceTask):
    """Run an SFDMU load twice and assert record counts do not increase (idempotency).

    Use this to verify that a data plan uses SFDMU v5 composite key notation correctly:
    objects with multi-component externalIds must have a $$ column in the CSV so the
    second run matches existing records instead of inserting duplicates.
    """

    keychain_class = BaseProjectKeychain
    task_options: Dict[str, Dict[str, Any]] = {
        "pathtoexportjson": {"description": "Directory path to the export.json (same as the load task)", "required": True},
        "targetusername": {"description": "Target org username or alias", "required": False},
        "instanceurl": {"description": "Instance URL for the target org", "required": False},
        "accesstoken": {"description": "Access token for the target org", "required": False},
        "use_extraction_roundtrip": {
            "description": "If true, second load uses extract -> post_process -> load from processed dir (validates v5 re-import from extracted data)",
            "required": False,
        },
        "persist_extraction_output": {
            "description": (
                "If true and use_extraction_roundtrip is true, keep the extraction and processed "
                "output: when the roundtrip ends, it is copied from its temp dir to a persistent "
                "directory derived from the plan directory. The base path is computed by going two levels up from the plan "
                "directory's parent, then appending extractions/<plan>/<timestamp>/. For the "
                "standard layout (<root>/<dataset>/<locale>/<plan>), this places output at "
                "<root>/extractions/<plan>/<timestamp>/ (e.g. "
                "datasets/sfdmu/extractions/qb-rating/2026-03-02T120000/). "
                "Omit or false to keep nothing."
            ),
            "required": False,
        },
        "dynamic_assigned_to_user": {
            "description": "Same as the load task's option: replace the DRO assigned-to placeholder with the target org user's Name, in a temp copy, before each load. Set it when the plan's load task does, or both loads send a blank AssignedTo.",
            "required": False,
        },
        "assigned_to_placeholder": {
            "description": "Placeholder string to replace when dynamic_assigned_to_user is true (default __DRO_ASSIGNED_TO_USER__).",
            "required": False,
        },
        "ignore_row_errors_for": {
            "description": "Known, harmless row rejections (same form as the load task's option). Tolerated on both loads, EXCEPT a rejected insert on the second load, which fails unless the first load's same target file rejected at least as many inserts: a rerun whose inserts are rejected instead of matched leaves counts flat and would read as idempotent.",
            "required": False,
        },
        "run_after_each_load_apex": {
            "description": (
                "Optional path to an Apex script to run after each load, for deduplication only. "
                "The script MUST NOT activate PUR, PUG, or any other records: every plan needs "
                "them to stay non-Active between loads. With an unscoped deleteOldData, "
                "Salesforce rejects REST DELETE of Active records, so activating after the first "
                "load doubles counts. Scoping the delete with a deleteQuery that skips Active "
                "rows (e.g. qb-rating) prevents data loss but not the doubling: the Active rows "
                "are kept and a fresh Draft set is inserted. Example use: a script that removes "
                "duplicate Draft PURs created by a re-run before counts are compared."
            ),
            "required": False,
        },
    }

    def _init_options(self, kwargs: Dict[str, Any]) -> None:
        super(TestSFDMUIdempotency, self)._init_options(kwargs)
        self.env = self._get_env()
        self.keychain: Optional[BaseProjectKeychain] = None

    def _redact(self, text) -> str:
        return redact_task_secrets(self, text)

    @property
    def keychain_cls(self):
        return self.get_keychain_class() or self.keychain_class

    def get_keychain_class(self):
        return None

    @property
    def keychain_key(self):
        return self.get_keychain_key()

    def get_keychain_key(self):
        return None

    def _load_keychain(self) -> None:
        if self.keychain is not None:
            return
        keychain_key = self.keychain_key if self.keychain_cls.encrypted else None
        if self.project_config is None:
            self.keychain = self.keychain_cls(self.universal_config, keychain_key)
        else:
            self.keychain = self.keychain_cls(self.project_config, keychain_key)
            self.project_config.keychain = self.keychain

    def _get_org_for_cli(self) -> str:
        # CLI commands (sf apex run, sf data query) require an authorized org alias or username
        # as --target-org; never the access_token, which is kept exclusively in the export.json
        # orgs block where SFDMU needs it.
        return sfdmu_cli_org(self.org_config, self.options.get("targetusername"))

    # A count query that fails (a timeout, a dropped connection) is retried; one that still fails
    # leaves the object out of the result, never counted as 0 (todo 554).
    COUNT_QUERY_ATTEMPTS = 3
    COUNT_RETRY_DELAY_SECONDS = 5

    def _get_record_counts(self, sobjects: list) -> Dict[str, int]:
        org_alias = self._get_org_for_cli()
        counts = {}
        for sobject in sobjects:
            require_identifier(sobject, "sobject", CommandException)
            for attempt in range(1, self.COUNT_QUERY_ATTEMPTS + 1):
                count, problem = self._count_once(sobject, org_alias)
                if problem is None:
                    counts[sobject] = count
                    break
                self.logger.warning(
                    f"Count query for {sobject} failed (attempt {attempt} of {self.COUNT_QUERY_ATTEMPTS}): {problem}")
                if attempt < self.COUNT_QUERY_ATTEMPTS:
                    time.sleep(self.COUNT_RETRY_DELAY_SECONDS)
        return counts

    def _count_once(self, sobject: str, org_alias: str):
        """(count, None) on success, (None, why) on a failed or unreadable query."""
        try:
            result = subprocess.run(
                ["sf", "data", "query", "-q", f"SELECT COUNT(Id) cnt FROM {sobject}", "-o", org_alias, "--json"],
                capture_output=True,
                text=True,
                timeout=60,
                cwd=self.options.get("dir"),
            )
        except subprocess.TimeoutExpired:
            return None, "timed out"
        if result.returncode != 0:
            return None, sf_error_detail(result)
        try:
            out = json.loads(result.stdout)
            records = out.get("result", {}).get("records") or []
            if not records or "cnt" not in records[0]:
                # A COUNT() query always returns one row, so a reply without one is unreadable, not 0.
                return None, "no count in the reply"
            return int(records[0]["cnt"]), None
        except (json.JSONDecodeError, KeyError, IndexError, TypeError, ValueError, AttributeError):
            return None, "could not parse the count"

    def _run_load_once(self, plan_dir: Optional[str] = None, strict: bool = True) -> None:
        """One load, with the same per-org steps as LoadSFDMUData, in a temp copy, never the plan."""
        plan_dir = plan_dir or self.options.get("pathtoexportjson", "datasets/sfdmu/")
        lookups = sfdmu_id_lookups.load_lookups(plan_dir)
        try:
            conditions = sfdmu_conditional_steps.load_conditions(plan_dir)
        except sfdmu_conditional_steps.ConditionalStepError as exc:
            raise CommandException(str(exc))
        user_name = self._assigned_to_user_name()
        work = copy_plan_to_temp(plan_dir, self.logger.warning)
        try:
            if user_name:
                placeholder = self.options.get("assigned_to_placeholder") or DRO_ASSIGNED_TO_PLACEHOLDER
                replace_assigned_to_placeholder(work, placeholder, user_name, self.logger.info)
            if lookups:
                org = self._get_org_for_cli()
                filled = sfdmu_id_lookups.apply_lookups(
                    work, lambda soql: sf_query_records(org, soql), self.logger.info)
                self.logger.info(f"Resolved parent Ids for {filled} row(s) in a temp copy of {plan_dir}.")
            if conditions:
                org = self._get_org_for_cli()
                try:
                    sfdmu_conditional_steps.apply_conditions(
                        work, lambda soql: sf_query_records(org, soql), self.logger.info)
                except sfdmu_conditional_steps.ConditionalStepError as exc:
                    raise CommandException(str(exc))
            self._run_load_in(work, strict)
        finally:
            # The other plan is the roundtrip's processed extract, itself in a temp folder.
            finish_temp_plan(work, plan_dir, self.logger,
                             plan_stays=plan_dir == self.options.get("pathtoexportjson", "datasets/sfdmu/"))

    def _assigned_to_user_name(self) -> Optional[str]:
        """The target org user's Name when dynamic_assigned_to_user is set (queried once), else None."""
        if not _as_bool(self.options.get("dynamic_assigned_to_user"), "dynamic_assigned_to_user"):
            return None
        if getattr(self, "_assigned_to_name", None) is None:
            # A real username, as LoadSFDMUData uses: the query matches Username = '<x>'.
            self._assigned_to_name = target_org_user_name(
                getattr(self.org_config, "username", None) or self.targetusername)
            self.logger.info(f"Replacing DRO assigned-to placeholder with target org user Name: "
                             f"{self._assigned_to_name}")
        return self._assigned_to_name

    def _run_load_in(self, plan_dir: str, strict: bool) -> None:
        """Run SFDMU in `plan_dir`, a temp copy: this writes the org's access token into its export.json."""
        export_path = os.path.join(plan_dir, EXPORT_JSON_FILENAME)
        with open(export_path, "r", encoding="utf-8") as f:
            export_json = json.load(f)
        org_data = {"name": self._get_org_for_cli(), "accessToken": self.accesstoken, "instanceUrl": self.instanceurl}
        export_json["orgs"] = [org_data]
        with open(export_path, "w") as f:
            json.dump(export_json, f, indent=2)
        trimmed = self.instanceurl.replace("https://", "").replace("http://", "")
        cmd = f"sf sfdmu run --sourceusername CSVFILE --targetusername {self._get_org_for_cli()} -p {plan_dir} --canmodify {trimmed} --noprompt --verbose"
        # No org identifier: a CCI name can be the username, an email address, and the log is kept.
        # The command is not logged, because its arguments name the org.
        self.logger.info(f"Running the SFDMU load for the target org: {plan_dir}")
        result = subprocess.run(
            cmd, shell=True, capture_output=True, text=True, cwd=self.options.get("dir")
        )
        if result.returncode != 0:
            self.logger.error(self._redact(strip_ansi_codes(result.stdout)))
            self.logger.error(self._redact(strip_ansi_codes(result.stderr)))
            raise CommandException(f"SFDMU load failed with exit code {result.returncode}")
        for line in result.stdout.splitlines():
            self.logger.info(self._redact(strip_ansi_codes(line)))
        log_sfdmu_warnings(self, result.stderr)
        # A rerun whose rows are REJECTED instead of matched leaves the counts flat and would
        # read as idempotent (todo 286: a qb-pcm rerun rejects all 234 ProductRelatedComponent
        # rows). So on the second load a rejected INSERT is fatal unless it is listed in
        # ignore_row_errors_for AND the first load's same target file rejected at least as
        # many inserts: that row was never going to insert (qb-pcm's ProrationPolicy
        # duplicates the platform default on both loads), so it can't hide a missed match.
        # Keyed by file, not object: an object declared in two passes has one target file per
        # pass, and a per-object number would let one pass's rejections excuse another's. A rejected
        # update cannot create a record, so known update rejections are tolerated on both
        # loads (SFDMU names each target file after the operation it performed).
        rejected = sfdmu_export.collect_target_row_errors(plan_dir)
        if not strict:
            self._first_load_insert_rejections = {
                i["file"]: i["failed"] for i in rejected if i["operation"].lower() == "insert"}
        if rejected:
            first = getattr(self, "_first_load_insert_rejections", {})
            fatal = [i for i in rejected if strict and i["operation"].lower() == "insert"
                     and not (sfdmu_export.split_known_row_errors([i], self._row_error_ignores)[0]
                              and first.get(i["file"], 0) >= i["failed"])]
            known, unknown = sfdmu_export.split_known_row_errors(
                [i for i in rejected if i not in fatal], self._row_error_ignores)
            if known:
                self.logger.warning("Known row rejections (ignore_row_errors_for):\n"
                                    + sfdmu_export.format_target_row_errors(known))
            rejected = fatal + unknown
        if rejected:
            raise CommandException(
                "SFDMU reported success, but Salesforce rejected rows, so record counts cannot "
                "show idempotency:\n" + sfdmu_export.format_target_row_errors(rejected))

    def _run_extract_once(self, work_dir: str) -> None:
        """Extract from org into work_dir (must contain export.json with orgs injected)."""
        cmd = EXTRACT_COMMAND.format(sourceusername=self._get_org_for_cli(), pathtoexportjson=work_dir)
        # No org identifier: a CCI name can be the username, an email address, and the log is kept.
        # The command is not logged, because its arguments name the org.
        self.logger.info(f"Running the SFDMU extract for the target org: {work_dir}")
        result = subprocess.run(
            cmd, shell=True, capture_output=True, text=True, cwd=self.options.get("dir"),
        )
        if result.returncode != 0:
            self.logger.error(self._redact(strip_ansi_codes(result.stdout)))
            self.logger.error(self._redact(strip_ansi_codes(result.stderr)))
            raise CommandException(f"SFDMU extract failed with exit code {result.returncode}")
        for line in result.stdout.splitlines():
            self.logger.info(self._redact(strip_ansi_codes(line)))
        log_sfdmu_warnings(self, result.stderr)

    def _run_post_load_apex_if_configured(self) -> None:
        """If run_after_each_load_apex is set, run that Apex script against the target org for deduplication only (must not activate records)."""
        apex_path = self.options.get("run_after_each_load_apex")
        if not apex_path:
            return
        base = self.options.get("dir") or os.getcwd()
        path = os.path.join(base, apex_path) if not os.path.isabs(apex_path) else apex_path
        if not os.path.isfile(path):
            raise TaskOptionsError(
                f"Configured run_after_each_load_apex path does not exist: {path}. "
                "Fix the path or remove the option. Silently skipping would produce "
                "misleading test results."
            )
        org = self._get_org_for_cli()
        cmd = ["sf", "apex", "run", "--target-org", org, "--file", path]
        # No org identifier: a CCI name can be the username, an email address, and the log is kept.
        # The command is not logged, because its arguments name the org.
        self.logger.info(f"Running post-load Apex for the target org: {path}")
        try:
            result = subprocess.run(cmd, capture_output=True, text=True, cwd=base, timeout=300)
        except subprocess.TimeoutExpired as e:
            self.logger.error(f"Post-load Apex timed out after 300s: {path}")
            if e.stdout:
                stdout_text = e.stdout.decode() if isinstance(e.stdout, bytes) else e.stdout
                self.logger.error(self._redact(strip_ansi_codes(stdout_text)))
            if e.stderr:
                stderr_text = e.stderr.decode() if isinstance(e.stderr, bytes) else e.stderr
                self.logger.error(self._redact(strip_ansi_codes(stderr_text)))
            raise CommandException(f"Post-load Apex timed out after 300s: {path}") from e
        if result.returncode != 0:
            self.logger.error(self._redact(strip_ansi_codes(result.stdout or "")))
            self.logger.error(self._redact(strip_ansi_codes(result.stderr or "")))
            raise CommandException(f"Post-load Apex failed with exit code {result.returncode}")
        for line in (result.stdout or "").splitlines():
            self.logger.info(self._redact(strip_ansi_codes(line)))

    def _run_task(self) -> None:
        self._load_keychain()
        plan_dir = self.options.get("pathtoexportjson", "datasets/sfdmu/")
        if not os.path.isdir(plan_dir):
            raise FileNotFoundError(f"Plan directory not found: {plan_dir}")
        # Booleans are read before the first load: the roundtrip ones used to be read after it,
        # and `str(v).lower() in {...}` read " true ", "on" and [True] as false.
        use_roundtrip = _as_bool(self.options.get("use_extraction_roundtrip"), "use_extraction_roundtrip")
        persist_output = _as_bool(self.options.get("persist_extraction_output"), "persist_extraction_output")
        _as_bool(self.options.get("dynamic_assigned_to_user"), "dynamic_assigned_to_user")
        if isinstance(self.org_config, ScratchOrgConfig):
            self.targetusername = self.org_config.username
        else:
            self.targetusername = self.options.get("targetusername") or getattr(self.org_config, "username", None)
        self.accesstoken = self.options.get("accesstoken") or self.org_config.access_token
        self.instanceurl = self.options.get("instanceurl") or self.org_config.instance_url
        # No org identifier: a CCI name can be the username, an email address, and the log is kept.
        self.logger.info("Using the target org as source and target")
        if not getattr(self.org_config, "name", None):
            self._get_org_for_cli()  # no usable target fails here, before the plan is read or written
        sobjects = _sobjects_from_export_json(plan_dir)
        if not sobjects:
            raise TaskOptionsError("No sobjects found in export.json")
        self._row_error_ignores = _parse_row_error_ignores(self.options.get("ignore_row_errors_for"))
        self.logger.info("First run: load data into org")
        self._run_load_once(strict=False)
        self._run_post_load_apex_if_configured()
        counts_after_first = self._get_record_counts(sobjects)
        if use_roundtrip:
            self.logger.info("Extraction roundtrip: extract -> post-process -> load from processed (validates v5 re-import)")
            keep_dir = None
            if persist_output:
                from datetime import datetime
                plan_name = os.path.basename(os.path.normpath(plan_dir))
                # Path calculation: dirname(plan_dir) goes up to the locale dir (e.g. en-US),
                # then two ".." steps reach the sfdmu root (e.g. datasets/sfdmu), then
                # "extractions/<plan>" is appended. Example for qb-rating:
                #   plan_dir=datasets/sfdmu/qb/en-US/qb-rating
                #   dirname → datasets/sfdmu/qb/en-US
                #   + ../.. → datasets/sfdmu   (each ".." resolves one level: en-US→qb, qb→sfdmu)
                #   + extractions/qb-rating → datasets/sfdmu/extractions/qb-rating
                # Note: three ".." would overshoot to datasets/extractions/qb-rating (verified).
                base = os.path.normpath(os.path.join(os.path.dirname(plan_dir), "..", "..", "extractions", plan_name))
                timestamp = datetime.now().strftime("%Y-%m-%dT%H%M%S")
                keep_dir = os.path.join(base, timestamp)
            # Never in the checkout, not even to keep the output: the extract needs the access token in export.json.
            work_dir = tempfile.mkdtemp(prefix="sfdmu_idem_extract_")
            try:
                export_src = os.path.join(plan_dir, EXPORT_JSON_FILENAME)
                export_dst = os.path.join(work_dir, EXPORT_JSON_FILENAME)
                shutil.copy2(export_src, export_dst)
                with open(export_dst, "r") as f:
                    export_json = json.load(f)
                export_json["orgs"] = [{"name": self._get_org_for_cli(), "accessToken": self.accesstoken, "instanceUrl": self.instanceurl}]
                lookups = sfdmu_id_lookups.load_lookups(plan_dir)
                export_json = sfdmu_id_lookups.prepare_extraction_export(export_json, lookups)
                with open(export_dst, "w") as f:
                    json.dump(export_json, f, indent=2)
                self._run_extract_once(work_dir)
                if lookups:
                    org = self._get_org_for_cli()
                    sfdmu_id_lookups.restore_parent_keys(
                        work_dir, lookups, lambda soql: sf_query_records(org, soql), self.logger.info)
                    with open(export_src, encoding="utf-8") as f:
                        sfdmu_id_lookups.strip_extraction_ids(
                            work_dir, json.load(f), self.logger.info,
                            keep_csvs=sfdmu_id_lookups.tracked_csv_objects(plan_dir),
                            id_columns=sfdmu_id_lookups.id_columns_of(lookups))
                # Scrub credentials immediately so they are not left on disk if we crash before finally
                export_in_work = os.path.join(work_dir, EXPORT_JSON_FILENAME)
                if os.path.isfile(export_in_work):
                    try:
                        with open(export_in_work, "r") as f:
                            ej = json.load(f)
                        ej["orgs"] = []
                        with open(export_in_work, "w") as f:
                            json.dump(ej, f, indent=2)
                    except Exception as e:
                        self.logger.warning(f"Could not clear credentials from {export_in_work}: {e}")
                processed_dir = os.path.join(work_dir, "processed")
                os.makedirs(processed_dir, exist_ok=True)
                run_post_process_script(
                    work_dir, plan_dir, processed_dir,
                    cwd=self.options.get("dir"), logger=self.logger,
                )
                copy_plan_control_files(plan_dir, processed_dir)
                self.logger.info("Second run: load from post-processed extraction (should not add records)")
                self._run_load_once(processed_dir)
                self._run_post_load_apex_if_configured()
            finally:
                # Always clear credentials from every export.json under work_dir: persist mode keeps
                # a copy of the dir on disk (#666 review).
                if work_dir and os.path.isdir(work_dir):
                    clear_credentials_under(work_dir, self.logger.warning)
                    if keep_dir:
                        try:
                            shutil.copytree(work_dir, keep_dir, dirs_exist_ok=True, ignore=_uncleared_export_json)
                            self.logger.info(f"Kept what the extraction roundtrip wrote in: {keep_dir}")
                        except OSError as e:
                            self.logger.warning(f"Could not keep the extraction output in {keep_dir}: {e}")
                    shutil.rmtree(work_dir, ignore_errors=True)
                    self.logger.info("Removed extraction roundtrip temp directory.")
        else:
            self.logger.info("Second run: idempotent re-run from source (should not add records)")
            self._run_load_once()
            self._run_post_load_apex_if_configured()
        counts_after_second = self._get_record_counts(sobjects)
        failures, unavailable = self._compare_counts(sobjects, counts_after_first, counts_after_second)
        if failures or unavailable:
            self.logger.error("Idempotency check failed:")
            for msg in failures + unavailable:
                self.logger.error(f"  {msg}")
            if failures:
                raise CommandException(
                    "Re-run added records. Ensure composite-key objects have a $$ column in the CSV (SFDMU v5).")
            raise CommandException(
                "A record count could not be read, so idempotency was not checked for: "
                + ", ".join(m.split(":", 1)[0] for m in unavailable) + ". Rerun the test.")
        self.logger.info("Idempotency check passed: no record count increase on second run.")

    def _compare_counts(self, sobjects: list, first: Dict[str, int], second: Dict[str, int]):
        """(increases, unavailable) messages. A count that could not be read is unavailable, never 0:
        reading it as 0 reported a false increase, or hid a real one (todo 554)."""
        failures, unavailable = [], []
        for sobject in sobjects:
            c1, c2 = first.get(sobject), second.get(sobject)
            if c1 is None or c2 is None:
                which = "both loads" if c1 is None and c2 is None else (
                    "the first load" if c1 is None else "the second load")
                unavailable.append(f"{sobject}: count unavailable after {which} (the count query failed)")
            elif c2 > c1:
                failures.append(f"{sobject}: count increased from {c1} to {c2} (not idempotent)")
            else:
                self.logger.info(f"  {sobject}: {c1} -> {c2} (ok)")
        return failures, unavailable


class ExtractSFDMUData(SFDXBaseTask, BaseSalesforceTask):
    """Extract data from a Salesforce org into CSV files using SFDMU.

    Uses the same export.json as LoadSFDMUData but reverses the direction:
    the org becomes the source and CSVFILE becomes the target.  SFDMU writes
    one CSV per queried object into the plan directory (or a separate output
    directory when ``output_dir`` is specified).

    Relationship traversal fields in the SOQL queries (e.g.
    Product.StockKeepingUnit) are resolved during extraction, producing
    portable CSVs with human-readable names/codes instead of raw Salesforce
    Ids.
    """

    keychain_class = BaseProjectKeychain
    task_options: Dict[str, Dict[str, Any]] = {
        "pathtoexportjson": {
            "description": "Directory path containing the export.json to use for extraction",
            "required": True
        },
        "sourceusername": {
            "description": "Username or alias of the org to extract from.  Defaults to the current CCI org.",
            "required": False
        },
        "output_dir": {
            "description": (
                "Directory where extracted CSVs will be written.  "
                "If omitted, SFDMU writes CSVs into the plan directory itself.  "
                "When set, the export.json is copied to a temp working directory "
                "and SFDMU writes its output there, then CSVs are moved to output_dir."
            ),
            "required": False
        },
        "object_sets": {
            "description": "Optional list of 0-based object set indices to extract (e.g. [0] for Pass 1 only).  If omitted, all object sets are extracted.",
            "required": False
        },
        "run_post_process": {
            "description": "If True (default), run post_process_extraction.py after extraction so output is re-import-ready (adds $$ composite key columns, normalizes headers). Processed CSVs are written to <output_dir>/processed/.",
            "required": False
        },
        "extractions_base_dir": {
            "description": (
                "Base directory under which extracted CSVs are written as "
                "<extractions_base_dir>/<plan_name>/<timestamp>/. "
                "Overrides the default two-level-up calculation. "
                "Use this when the plan directory is not 4 levels deep relative to the repo root."
            ),
            "required": False
        },
        "referenceplandir": {
            "description": (
                "Directory of a reference plan whose CSV column schema the processed "
                "output should be aligned to (the 'golden' format, e.g. the qb sibling "
                "of a q3/mfg/ja variant). Makes a freshly-extracted variant plan UNIFORM "
                "with qb instead of inheriting its own (possibly stale) CSV schema. "
                "If omitted, the qb/en-US sibling is auto-derived from the plan path when "
                "it exists and differs from the plan; pass 'none' to disable alignment and "
                "use the plan's own CSV schema. Objects the plan lists in its export.json "
                "'$ownSchemaObjects' keep their own schema either way (a key the reference lacks)."
            ),
            "required": False
        },
        "copy_to_plan": {
            "description": (
                "If true, write the processed extraction back into the plan directory as its "
                "tracked CSV set (processed plan objects + cleaned incidental CSVs + header-only "
                "placeholders for 0-record objects, uniform with the reference plan), completing "
                "the extract->plan-dir loop in one command. Non-destructive: plan CSVs outside the "
                "reference set are left in place and reported. Default false (writes only to "
                "<output_dir>/processed/)."
            ),
            "required": False
        }
    }

    def _init_options(self, kwargs: Dict[str, Any]) -> None:
        super(ExtractSFDMUData, self)._init_options(kwargs)
        self.env = self._get_env()
        self.keychain: Optional[BaseProjectKeychain] = None

    def _redact(self, text) -> str:
        return redact_task_secrets(self, text)

    @property
    def keychain_cls(self):
        return self.get_keychain_class() or self.keychain_class

    @abstractmethod
    def get_keychain_class(self):
        return None

    @property
    def keychain_key(self):
        return self.get_keychain_key()

    @abstractmethod
    def get_keychain_key(self):
        return None

    def _load_keychain(self) -> None:
        if self.keychain is not None:
            return
        keychain_key = self.keychain_key if self.keychain_cls.encrypted else None
        if self.project_config is None:
            self.keychain = self.keychain_cls(self.universal_config, keychain_key)
        else:
            self.keychain = self.keychain_cls(self.project_config, keychain_key)
            self.project_config.keychain = self.keychain

    def _prepare_working_dir(self) -> str:
        """Create a temporary working directory with a copy of the export.json.

        SFDMU writes extracted CSVs into the directory that contains
        export.json.  To avoid clobbering the version-controlled plan CSVs we
        copy only the export.json to a temp dir and point SFDMU there.
        This dir is only extracted into, never loaded, so it needs no
        parent_id_lookups.json; the loadable processed/ dir gets one from
        copy_plan_control_files.
        """
        plan_dir = self.options.get("pathtoexportjson", "datasets/sfdmu/")
        export_json_path = os.path.join(plan_dir, EXPORT_JSON_FILENAME)
        if not os.path.isfile(export_json_path):
            raise FileNotFoundError(f"export.json not found: {export_json_path}")

        work_dir = tempfile.mkdtemp(prefix="sfdmu_extract_")
        shutil.copy2(export_json_path, os.path.join(work_dir, EXPORT_JSON_FILENAME))
        self.logger.info(f"Created extraction working directory: {work_dir}")
        return work_dir

    def _prepare_export_json(self, work_dir: str) -> None:
        """Inject org credentials and optional object_sets filter."""
        export_json_path = os.path.join(work_dir, EXPORT_JSON_FILENAME)
        with open(export_json_path, "r") as f:
            export_json = json.load(f)

        object_sets = self.options.get("object_sets")
        if object_sets is not None:
            if isinstance(object_sets, str):
                object_sets = json.loads(object_sets)
            object_sets = [int(i) for i in object_sets]
            all_sets = export_json.get("objectSets", [])
            filtered = [all_sets[i] for i in object_sets if 0 <= i < len(all_sets)]
            if len(filtered) < len(object_sets):
                raise TaskOptionsError(
                    f"object_sets {object_sets} out of range for {len(all_sets)} object sets"
                )
            export_json["objectSets"] = filtered
            self.logger.info(f"Extracting only object sets (0-based): {object_sets}")

        plan_dir = self.options.get("pathtoexportjson", "datasets/sfdmu/")
        export_json = sfdmu_id_lookups.prepare_extraction_export(
            export_json, sfdmu_id_lookups.load_lookups(plan_dir))

        # For extraction the source is the org; inject auth so SFDMU can connect
        org_data = {
            "name": self.sourceusername,
            "accessToken": self.accesstoken,
            "instanceUrl": self.instanceurl,
        }
        export_json["orgs"] = [org_data]

        with open(export_json_path, "w") as f:
            json.dump(export_json, f, indent=2)

        self.logger.info(f"Prepared export.json for extraction in {work_dir}")

    def _collect_output(self, work_dir: str) -> str:
        """Move extracted CSVs from work_dir to the output_dir (or plan dir).

        Returns the final output directory path.
        """
        output_dir = self.options.get("output_dir")
        plan_dir = self.options.get("pathtoexportjson", "datasets/sfdmu/")
        if not output_dir:
            # Default: timestamped subdirectory under <extractions_base_dir>/<plan_name>/
            plan_name = os.path.basename(os.path.normpath(plan_dir))
            from datetime import datetime
            timestamp = datetime.now().strftime("%Y-%m-%dT%H%M%S")
            extractions_base_dir = self.options.get("extractions_base_dir")
            if extractions_base_dir:
                base = extractions_base_dir
            else:
                base = os.path.join(os.path.dirname(plan_dir), "..", "..", "extractions")
            output_dir = os.path.join(base, plan_name, timestamp)
            output_dir = os.path.normpath(output_dir)

        os.makedirs(output_dir, exist_ok=True)

        csv_count = 0
        for fname in os.listdir(work_dir):
            if fname.endswith(".csv"):
                src = os.path.join(work_dir, fname)
                dst = os.path.join(output_dir, fname)
                shutil.move(src, dst)
                csv_count += 1
                self.logger.info(f"  {fname}")

        self.logger.info(f"Collected {csv_count} CSV files to {output_dir}")
        return output_dir

    def _cli_org(self) -> Optional[str]:
        """CLI-safe org identifier for `sf` commands (alias or username).

        The SFDMU extract may use the access_token (SFDMU keeps it in the orgs block),
        so ``self.sourceusername`` can be an access_token for a non-scratch org with no
        explicit sourceusername. ``sf data query --target-org`` requires a locally
        authorized alias/username and rejects a bearer token (failing CLI auth and
        leaking the secret), so resolve a real alias/username here: the explicit
        sourceusername option, else org_config.username. Never the access_token.
        """
        try:
            return sfdmu_cli_org(self.org_config, self.options.get("sourceusername"))
        except TaskOptionsError:
            return None

    def _sf_query_records(self, soql: str) -> List[dict]:
        """Run a read-only SOQL query against the source org and return records.

        Returns [] on any error (the backfill is best-effort: a failed map query
        simply leaves the affected code components blank, the prior behaviour).
        """
        org = self._cli_org()
        if not org:
            self.logger.warning("No CLI-safe org alias/username for code-map query; skipping backfill")
            return []
        cmd = ["sf", "data", "query", "--target-org", org, "-q", soql, "--json"]
        try:
            res = subprocess.run(cmd, capture_output=True, text=True)
        except Exception as e:  # pragma: no cover - subprocess failure
            self.logger.warning(f"Code-map query error: {e}")
            return []
        if res.returncode != 0:
            self.logger.warning(
                f"Code-map query failed ({soql}): {sf_error_detail(res, limit=200)}"
            )
            return []
        try:
            return json.loads(res.stdout).get("result", {}).get("records", []) or []
        except (ValueError, AttributeError) as e:
            self.logger.warning(f"Code-map parse failed: {e}")
            return []

    def _extracted_column_all_blank(self, output_dir: str, objname: str, col: str) -> bool:
        """True iff the extracted CSV for objname has column col present with rows,
        and every value is empty or SFDMU's #N/A null marker (i.e. needs backfill)."""
        path = os.path.join(output_dir, f"{objname}.csv")
        if not os.path.isfile(path):
            return False
        import csv as _csv
        with open(path, newline="", encoding="utf-8-sig") as f:
            reader = _csv.reader(f)
            header = next(reader, None)
            if not header:
                return False
            header = [h.strip().lstrip("﻿").strip().strip('"') for h in header]
            if col not in header:
                return False
            ci = header.index(col)
            saw_row = False
            for row in reader:
                saw_row = True
                val = row[ci] if ci < len(row) else ""
                if val not in ("", "#N/A"):
                    return False
            return saw_row

    def _build_code_backfill_map(self, plan_dir: str, output_dir: str) -> dict:
        """Query the source org for Name->Code maps to fill externalId code
        components that SFDMU blanks to #N/A during extraction.

        For each plan object, each single-hop externalId component ``Rel.Field``
        (Field != Name) whose extracted column came back entirely #N/A is resolved
        via ``SELECT Rel.Name, Rel.Field FROM Object`` on the source org.  Returns
        ``{Object: {"Rel.Field": {Name: Code}}}``; empty when nothing needs it.
        """
        try:
            with open(os.path.join(plan_dir, EXPORT_JSON_FILENAME), "r", encoding="utf-8") as f:
                export_json = json.load(f)
        except (OSError, ValueError):
            return {}

        object_sets = sfdmu_export.normalize_object_sets(export_json)
        code_map: Dict[str, Dict[str, dict]] = {}
        seen = set()
        for oset in object_sets:
            for obj in oset.get("objects", []):
                # JS truthiness: `excluded: []`/`{}` is skipped by SFDMU (see
                # _sobjects_from_export_json).
                if sfdmu_export.is_js_truthy(obj.get("excluded")):
                    continue
                # Shared parser: case-insensitive, subquery-aware, "" on non-string/malformed
                # (the normalized top-level pass, pack 168, must map without aborting extraction).
                objname = sfdmu_export.extract_object_name(obj.get("query", ""))
                external_id = obj.get("externalId", "")
                # A non-string externalId (a hand-edited list/dict now reachable via the
                # top-level pass) must not reach `.split(";")` and raise — skip it.
                if not objname or not isinstance(external_id, str) or not external_id:
                    continue
                for comp in external_id.split(";"):
                    comp = comp.strip()
                    if comp.count(".") != 1:
                        continue  # only single-hop Rel.Field; nested resolve via fallback
                    rel, field = comp.split(".")
                    if field == "Name":
                        continue
                    key = (objname, comp)
                    if key in seen:
                        continue
                    seen.add(key)
                    if not self._extracted_column_all_blank(output_dir, objname, comp):
                        continue  # SFDMU resolved it (or target is a plan object)
                    try:
                        for ident in (objname, rel, field):
                            require_identifier(ident, "relationship lookup", CommandException)
                    except CommandException as exc:
                        self.logger.warning(f"Skipping code backfill for {objname}.{comp}: {exc}")
                        continue
                    recs = self._sf_query_records(
                        f"SELECT {rel}.Name, {rel}.{field} FROM {objname} WHERE {rel}.{field} != null"
                    )
                    mapping: Dict[str, str] = {}
                    ambiguous = set()
                    for r in recs:
                        nested = r.get(rel) or {}
                        name_val = nested.get("Name")
                        code_val = nested.get(field)
                        if name_val is None or code_val is None:
                            continue
                        if name_val in mapping and mapping[name_val] != code_val:
                            ambiguous.add(name_val)
                        else:
                            mapping[name_val] = code_val
                    for a in ambiguous:
                        mapping.pop(a, None)  # don't guess when a Name maps to >1 Code
                    if mapping:
                        code_map.setdefault(objname, {})[comp] = mapping
                        self.logger.info(
                            f"Code-map: {objname}.{comp} <- {len(mapping)} {rel}.Name->{field} entries"
                        )
        return code_map

    def _resolve_reference_plan_dir(self, plan_dir: str) -> Optional[str]:
        """Resolve the reference plan dir used for golden-schema alignment.

        Precedence: an explicit ``referenceplandir`` option wins ('none'/'false'
        disables alignment); otherwise the qb/en-US sibling is auto-derived.
        Logs the decision so the chosen schema source is visible in the run log.
        """
        opt = self.options.get("referenceplandir")
        if opt is not None:
            opt = str(opt).strip()
            if opt.lower() in {"none", "false", ""}:
                self.logger.info(
                    "Reference-schema alignment disabled (referenceplandir=none); "
                    "aligning to the plan's own CSVs."
                )
                return None
            if not os.path.isdir(opt):
                raise TaskOptionsError(f"referenceplandir not found: {opt}")
            self.logger.info(f"Aligning processed CSVs to reference schema: {opt}")
            return opt
        derived = derive_qb_reference_plan_dir(plan_dir)
        if derived:
            self.logger.info(
                f"Aligning processed CSVs to auto-derived qb reference schema: {derived}"
            )
        else:
            self.logger.info(
                "No qb reference sibling found; aligning to the plan's own CSVs."
            )
        return derived

    def _run_task(self) -> None:
        work_dir = None
        try:
            # Resolve org credentials
            self._load_keychain()

            plan_dir = self.options.get("pathtoexportjson", "datasets/sfdmu/")
            if not os.path.isdir(plan_dir):
                raise FileNotFoundError(f"Plan directory not found: {plan_dir}")

            if isinstance(self.org_config, ScratchOrgConfig):
                self.sourceusername = self.org_config.username
            else:
                self.sourceusername = self.options.get("sourceusername") or self.org_config.access_token

            self.accesstoken = self.org_config.access_token
            self.instanceurl = self.org_config.instance_url

            # Before the extract. None, blank or whitespace is the default (post-process; copy_to_plan
            # off); "off", "n" and a list used to read as true, "maybe" too.
            run_post_process = _as_bool(self.options.get("run_post_process"), "run_post_process", default=True)
            copy_to_plan = _as_bool(self.options.get("copy_to_plan"), "copy_to_plan")
            # Once, before the extract: a bad referenceplandir fails fast, and only when used.
            reference_plan_dir = self._resolve_reference_plan_dir(plan_dir) if run_post_process else None

            # Prepare isolated working directory
            work_dir = self._prepare_working_dir()
            self._prepare_export_json(work_dir)

            # Build and run SFDMU extract command
            cmd = EXTRACT_COMMAND.format(
                sourceusername=self.sourceusername,
                pathtoexportjson=work_dir,
            )
            # No org identifier: a CCI name can be the username, an email address, and the log is kept.
            # The command is not logged, because its arguments name the org.
            self.logger.info(f"Running the SFDMU extract for the target org: {work_dir}")
            result = subprocess.run(
                cmd, shell=True, capture_output=True, text=True,
                cwd=self.options.get("dir"),
            )

            for line in result.stdout.splitlines():
                self.logger.info(self._redact(strip_ansi_codes(line)))

            if result.returncode != 0:
                self.logger.error(f"SFDMU extraction failed (exit {result.returncode})")
                self.logger.error(f"STDERR: {self._redact(strip_ansi_codes(result.stderr))}")
                raise CommandException(
                    f"SFDMU extraction failed with exit code {result.returncode}"
                )
            log_sfdmu_warnings(self, result.stderr)

            # Move CSVs to final destination
            output_dir = self._collect_output(work_dir)
            lookups = sfdmu_id_lookups.load_lookups(plan_dir)
            if lookups:
                org = sfdmu_cli_org(self.org_config, self.options.get("sourceusername"))
                sfdmu_id_lookups.restore_parent_keys(
                    output_dir, lookups, lambda soql: sf_query_records(org, soql), self.logger.info)
                with open(os.path.join(plan_dir, EXPORT_JSON_FILENAME), encoding="utf-8") as f:
                    sfdmu_id_lookups.strip_extraction_ids(
                        output_dir, json.load(f), self.logger.info,
                        keep_csvs=sfdmu_id_lookups.tracked_csv_objects(plan_dir, reference_plan_dir),
                        id_columns=sfdmu_id_lookups.id_columns_of(lookups))
            self.logger.info(f"Extraction complete. Output: {output_dir}")
            self.return_values = {"output_dir": output_dir}

            # Optionally run post-process so output is re-import-ready ($$ columns, header normalization)
            if run_post_process:
                processed_dir = os.path.join(output_dir, "processed")
                os.makedirs(processed_dir, exist_ok=True)
                # Build an org-derived Name->Code map to restore externalId code
                # components that SFDMU blanks to #N/A (cross-object .Code/.UnitCode).
                code_map_file = None
                code_map = self._build_code_backfill_map(plan_dir, output_dir)
                if code_map:
                    code_map_file = os.path.join(output_dir, "code_map.json")
                    with open(code_map_file, "w", encoding="utf-8") as f:
                        json.dump(code_map, f, indent=2, ensure_ascii=False)
                    self.logger.info(f"Wrote code backfill map: {code_map_file}")
                run_post_process_script(
                    output_dir, plan_dir, processed_dir,
                    cwd=self.options.get("dir"), logger=self.logger,
                    reference_plan_dir=reference_plan_dir,
                    code_map_file=code_map_file,
                    copy_to_plan=copy_to_plan,
                )
                if copy_to_plan:
                    self.logger.info(f"Synced processed extraction into plan dir: {plan_dir}")
                copy_plan_control_files(plan_dir, processed_dir)
                self.return_values["processed_dir"] = processed_dir
                self.logger.info(f"Post-process complete. Re-import-ready CSVs: {processed_dir}")

        except Exception as e:
            self.logger.error(f"Extraction error: {self._redact(e)}")
            raise
        finally:
            if work_dir and os.path.isdir(work_dir):
                shutil.rmtree(work_dir, ignore_errors=True)
                self.logger.info("Cleaned up extraction working directory.")