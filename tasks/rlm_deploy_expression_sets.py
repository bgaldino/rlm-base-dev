"""
Deploy the repo's expression sets, then read back which version each one executes.

``activate_and_deploy_expression_sets`` deploys ``force-app/.../expressionSetDefinition``
with the tracked Draft versions flipped to Active. A successful deploy does not prove
the deployed version is the one pricing runs:

- **A version chain.** An org can hold several versions of one definition, several of
  them active. The runtime runs one of them: the highest ``Rank`` among enabled
  versions whose date windows overlap, and among null Ranks the earliest created
  (``expression_sets._guards.executing_version`` of the expression-sets skill, measured on 264). In an
  upgraded org (v1 to v4, three active) the repo's
  ``_V1`` deploys and changes no price (todo packs 172, 175).
- **A VersionNumber mismatch.** The Metadata API deploy handler matches payload
  versions to org versions by VersionNumber, and its code path suggests a payload
  version whose DeveloperName exists in the org under another VersionNumber can be
  skipped silently [Platform behaviour, traced]. The one construction measured (264,
  2026-11-24: the lower version deleted, ``_V1`` redeployed at the freed number)
  failed the deploy loudly instead ("We couldn't find a record with the ID …
  (ExpressionSetDefinitionVersion)").

So after the deploy this task reads every deployed procedure's ExpressionSetVersion
rows and checks, for each version the deploy sent:

- a version with that ApiName exists, under the deployed VersionNumber (reports any
  VersionNumber mismatch, silent or not);
- when the deploy activates it, it is active and it is the executing version
  (catches the version chain).

**What "deployed" means.** The expected versions are read from the package this task
actually built and sent — after ``sf project convert source`` (which honours
``.forceignore``: ``Salesforce_Pricing_Discovery_Procedure`` is in the repo but
ignored, so it is never deployed) and after the task's ``transforms`` (which flip
Draft to Active). Nothing here re-implements either.

``version_check`` decides what a finding does. ``fail`` (the default) fails the task:
a deployed change that pricing does not run produces plausible prices with no other
signal, so the build is stopped at the step that found it. The deploy has already
been applied by then, and re-running this step on a built org is refused by the
platform (measured), so the remedy is to run the build's remaining steps after this one,
in order (``cci flow info prepare_rlm_org`` lists them; a build-harness ``resume``
restarts at the failed step, so it would re-run it) and, if
the wrong version executes, edit or re-rank the executing version
(the expression-sets skill's ``set_step_formula.py`` for formulas). ``warn`` logs the same
findings and lets the build go on; set it for future builds on an org whose version
chain is known and accepted.

**Overlay.** ``overlay_file`` names a declarative overlay (``datasets/expression_set_overlays``)
whose steps and variables are merged into the package before it is sent, when
``apply_overlay`` is true. ``prepare_rlm_org`` uses it to put the approval steps into the
default pricing procedure before its first activation, so the build needs no Connect
PATCH, label restore or second activation. The deployed form carries each step's label,
which the Connect form cannot. After the deploy the stored steps and variables of that
version are read back and compared with the package; a difference is a ``version_check``
finding. No later build step repairs one: add what is missing with
``apply_expression_set_overlay`` before running the remaining steps. Only ``addSteps`` and ``addVariables`` are supported, and only for steps the
source does not have. To change a built org use ``apply_expression_set_overlay``.
"""
import base64
import html
import io
import json
import sys
import time
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path
from typing import Dict, List, Optional

# Import repo `tasks.*` before cumulusci: its project_config empties tasks.__path__, so a later `tasks.soql_utils` import fails.
from tasks.soql_utils import option_flag, project_api_version, soql_quote
from tasks.rlm_configure_product_discovery_settings import read_settings

try:
    from cumulusci.tasks.salesforce import Deploy
    from cumulusci.core.exceptions import CumulusCIFailure, TaskOptionsError
    from simple_salesforce import Salesforce
except ImportError:
    Deploy = object
    Salesforce = None

    class CumulusCIFailure(Exception):
        pass

    class TaskOptionsError(Exception):
        pass

# The stdlib-only modules shared with the expression-sets skill's commands.
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills" / "expression-sets" / "scripts"))
from expression_sets._guards import (  # noqa: E402
    VERSION_FIELDS,
    executing_version,
    rank_order_warning,
    script_path,
    version_rows,
)
from expression_sets._overlay import add_steps, add_variables  # noqa: E402
from expression_sets._schema import OVERLAY_OPS, validate_overlay  # noqa: E402

# The last line of every read-back failure. The build harness classifies a failed
# step by one line of its output (scripts/build_harness/harness/failure.py: the
# last line with an error keyword) and retries "transient" and "unknown" ones,
# which here would re-run a deploy the platform refuses on a built org. This line
# has a deterministic token ("validation error") and no transient one, and is short
# enough not to wrap, so the step is never retried whatever the message above it
# says (a read-back error can quote "timed out" or "503").
READBACK_FAILURE_SIGNATURE = "Expression set read-back failed: validation error."

# What the on-demand prepare_promotions_default flow (tasks/rlm_promotions*.py) leaves on an org.
PRICING_PROCEDURE = "RLM_DefaultPricingProcedure"
PROMOTIONS_LIBRARY = "RLM_SalesTransactionPromotions"
DEFAULT_LIBRARY_FIELD = "promoRuleLibraryNameOrgValue"
PROMOTIONS_STEP_GONE = (
    f"This org's default promotions library is {PROMOTIONS_LIBRARY}, and {PRICING_PROCEDURE} was just deployed "
    "without the Promotion Execution step. If pricing uses it, promotions no longer reach prices; and while "
    "Promotions for Transactions is on, the Revenue Settings page refuses to save it as the default. When the build "
    "has ended (or stopped at configure_revenue_settings, below), run: cci flow run prepare_promotions_default --org <org>. On an org that selected a pricing procedure "
    "of its own, configure_revenue_settings saves this one as the default later in the build; the page refuses that "
    "save, so that task fails and leaves no procedure selected, and quotes do not price. Then, with no procedure "
    "selected, run that flow, which adds the step to this procedure, "
    "resume the build, and select your own procedure again on the Revenue Settings page; it still has its step.")

# The read-back's read-only queries are retried on a transient error (HTTP 5xx,
# a connection reset, a timeout), waiting 2 then 4 seconds; an auth or SOQL error
# fails at once.
READBACK_QUERY_ATTEMPTS = 3
_TRANSIENT_ERROR_TYPES = {
    "ConnectionError", "ConnectionResetError", "ConnectionAbortedError",
    "Timeout", "TimeoutError", "ConnectTimeout", "ReadTimeout",
    "ChunkedEncodingError", "ProtocolError", "RemoteDisconnected",
}


def is_transient_query_error(exc: BaseException) -> bool:
    """True for a failure worth retrying a read-only query: an HTTP 5xx response
    (``status`` on simple_salesforce errors), or a connection reset or timeout
    (``requests``, ``urllib3`` and builtin types, matched by class name so this
    module needs neither). Auth (401/403) and SOQL (400) errors are not."""
    status = getattr(exc, "status", None)
    if isinstance(status, int):
        return status >= 500
    return any(cls.__name__ in _TRANSIENT_ERROR_TYPES for cls in type(exc).__mro__)


MDAPI_SUFFIX = ".expressionSetDefinition"
_MD_NS = "{http://soap.sforce.com/2006/04/metadata}"
VERSION_CHECK_MODES = ("fail", "warn")
_ACTIVE = "Active"


def version_check_mode(value) -> str:
    """Parse the ``version_check`` option: ``fail`` (default) or ``warn``."""
    mode = str(value or "fail").strip().lower()
    if mode not in VERSION_CHECK_MODES:
        raise TaskOptionsError(
            f"version_check must be one of {', '.join(VERSION_CHECK_MODES)}; got {value!r}."
        )
    return mode


def versions_from_xml(definition: str, xml_bytes: bytes) -> List[Dict]:
    """One dict per ``<versions>`` entry of an expressionSetDefinition XML:
    ``{"definition", "apiName", "versionNumber", "status"}``. Raises ValueError on
    XML it cannot parse."""
    try:
        root = ET.fromstring(xml_bytes)
    except ET.ParseError as exc:
        raise ValueError(f"Could not parse {definition}: {exc}") from exc
    out = []
    for version in root.findall(f"{_MD_NS}versions"):
        number = (version.findtext(f"{_MD_NS}versionNumber") or "").strip()
        out.append({
            "definition": definition,
            "apiName": version.findtext(f"{_MD_NS}fullName"),
            "versionNumber": int(number) if number.isdigit() else None,
            "status": (version.findtext(f"{_MD_NS}status") or "").strip(),
        })
    return out


def deployed_versions(package_zip_b64: Optional[str]) -> List[Dict]:
    """The expression set versions in the package the deploy sent.

    ``package_zip_b64`` is the base64 Metadata API zip ``Deploy._get_package_zip``
    built, already converted from source format (``.forceignore`` applied) and
    transformed. Each ``expressionSetDefinitions/<Name>.expressionSetDefinition``
    member contributes its ``<versions>``; the status is the deployed one.
    """
    if not package_zip_b64:
        return []
    out: List[Dict] = []
    with zipfile.ZipFile(io.BytesIO(base64.b64decode(package_zip_b64))) as zf:
        for name in sorted(zf.namelist()):
            leaf = name.rsplit("/", 1)[-1]
            if not leaf.endswith(MDAPI_SUFFIX):
                continue
            definition = leaf[: -len(MDAPI_SUFFIX)]
            out.extend(v for v in versions_from_xml(definition, zf.read(name))
                       if v.get("apiName"))
    return out


# ---------------------------------------------------------------------------
# Overlay merge: the package's metadata form of a declarative overlay
# ---------------------------------------------------------------------------

_PACKAGE_OVERLAY_OPS = {"addSteps", "addVariables"}
# The Metadata API spells this field without the second "e"; Connect, and so an overlay, with it.
_METADATA_FIELD_NAMES = {"shouldExposeExecPathMsgOnly": "shouldExposExecPathMsgOnly"}


def load_overlay(path) -> Dict:
    """Read and check an overlay a package can carry. Raises TaskOptionsError."""
    try:
        overlay = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise TaskOptionsError(f"Could not read overlay_file {path}: {exc}") from exc
    errors = [f"{i.location}: {i.message}" for i in validate_overlay(overlay).errors]
    if not errors:
        errors += [f"{key} is required" for key in ("expressionSetApiName", "versionApiName")
                   if not overlay.get(key)]
        errors += [f"{key} is not supported in a deploy, only addSteps and addVariables"
                   for key in sorted((OVERLAY_OPS - _PACKAGE_OVERLAY_OPS) & overlay.keys())]
    if errors:
        raise TaskOptionsError(f"overlay_file {path}: " + "; ".join(errors))
    return overlay


def _append_fields(parent: ET.Element, fields: Dict) -> None:
    """Add ``fields`` under ``parent`` as Metadata API XML, in name order as the source
    files have them. An empty value is left out: the platform stores null for it."""
    for key in sorted(fields):
        value = fields[key]
        for item in value if isinstance(value, list) else [value]:
            if item is None or item == "":
                continue
            child = ET.SubElement(parent, f"{_MD_NS}{key}")
            if isinstance(item, dict):
                _append_fields(child, item)
            else:
                child.text = str(item).lower() if isinstance(item, bool) else str(item)


def _insert_after_last(version: ET.Element, tag: str, items: List[Dict]) -> None:
    """Add one ``<tag>`` per item after the version's last ``<tag>``."""
    position = max((i for i, child in enumerate(version) if child.tag == f"{_MD_NS}{tag}"),
                   default=len(version) - 1)
    for offset, item in enumerate(items, start=1):
        element = ET.Element(f"{_MD_NS}{tag}")
        _append_fields(element, item)
        version.insert(position + offset, element)


def _named_version(root: ET.Element, api_name: str) -> Optional[ET.Element]:
    return next((v for v in root.findall(f"{_MD_NS}versions")
                 if v.findtext(f"{_MD_NS}fullName") == api_name), None)


def overlay_xml(xml_bytes: bytes, overlay: Dict) -> bytes:
    """``xml_bytes`` (an expressionSetDefinition) with the overlay's steps and variables.

    Placement and renumbering come from the shared overlay merge (``_overlay.add_steps``),
    so the sequence numbers are the ones ``apply_expression_set_overlay`` gives. Pure.
    """
    root = ET.fromstring(xml_bytes)
    api_name = overlay["versionApiName"]
    version = _named_version(root, api_name)
    if version is None:
        raise TaskOptionsError(f"The deployed package has no version {api_name} for the overlay.")

    elements = {e.findtext(f"{_MD_NS}name"): e for e in version.findall(f"{_MD_NS}steps")}
    variables = {e.findtext(f"{_MD_NS}name") for e in version.findall(f"{_MD_NS}variables")}
    new_steps, new_variables = overlay.get("addSteps") or [], overlay.get("addVariables") or []
    clash = sorted(({s["name"] for s in new_steps} & elements.keys())
                   | ({v["name"] for v in new_variables} & variables))
    if clash:
        raise TaskOptionsError(
            f"{api_name} already has {', '.join(clash)}, which the overlay adds. Keep them in "
            "the source file or in the overlay, not both.")

    steps = [{"name": name, "parentStep": e.findtext(f"{_MD_NS}parentStep"),
              "sequenceNumber": int(e.findtext(f"{_MD_NS}sequenceNumber"))}
             for name, e in elements.items()]
    labels = {s["name"]: s.get("label") or (overlay.get("labels") or {}).get(s["name"]) or s["name"]
              for s in new_steps}
    added = []
    for step in add_steps(steps, new_steps, error_cls=TaskOptionsError):
        element = elements.get(step["name"])
        if element is None:
            added.append({**{_METADATA_FIELD_NAMES.get(k, k): v for k, v in step.items()},
                          "label": labels[step["name"]]})
        else:
            element.find(f"{_MD_NS}sequenceNumber").text = str(step["sequenceNumber"])
    _insert_after_last(version, "steps", added)
    _insert_after_last(version, "variables", add_variables([], new_variables))
    return ET.tostring(root, encoding="UTF-8", xml_declaration=True,
                       default_namespace=_MD_NS.strip("{}"))


def package_member(package_zip_b64: str, definition: str) -> bytes:
    """The XML of one expression set definition in a base64 package."""
    with zipfile.ZipFile(io.BytesIO(base64.b64decode(package_zip_b64))) as zf:
        return zf.read(next(n for n in zf.namelist()
                            if n.rsplit("/", 1)[-1] == definition + MDAPI_SUFFIX))


def overlay_package(package_zip_b64: str, overlay: Dict) -> str:
    """The base64 package with ``overlay`` merged into its expression set definition."""
    member = overlay["expressionSetApiName"] + MDAPI_SUFFIX
    out, merged = io.BytesIO(), False
    with zipfile.ZipFile(io.BytesIO(base64.b64decode(package_zip_b64))) as source, \
            zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as target:
        for info in source.infolist():
            content = source.read(info)
            if info.filename.rsplit("/", 1)[-1] == member:
                content, merged = overlay_xml(content, overlay), True
            target.writestr(info, content)
    if not merged:
        raise TaskOptionsError(f"The deployed package has no {member} for the overlay.")
    return base64.b64encode(out.getvalue()).decode("utf-8")


def _by_name(items: List) -> List:
    """``items`` in name order when each is named (step parameters): their stored order
    is not content, as in ``_schema.step_content_differences``. Execution order is
    ``sequenceNumber``, which is compared."""
    if all(isinstance(i, dict) and i.get("name") for i in items):
        return sorted(items, key=lambda i: i["name"])
    return items


def _xml_fields(element: ET.Element):
    """An XML element as ``{name: [values]}``, or its text when it has no children. HTML
    entities inside the text are transport encoding, so both sides are unescaped."""
    if not len(element):
        return html.unescape(element.text or "")
    out: Dict = {}
    for child in element:
        value = _xml_fields(child)
        if value != "":
            out.setdefault(child.tag.replace(_MD_NS, ""), []).append(value)
    return {key: _by_name(items) for key, items in out.items()}


def _stored_fields(value):
    """A Tooling ``Metadata`` value in the shape ``_xml_fields`` gives, without nulls."""
    if isinstance(value, dict):
        out = {}
        for key, item in value.items():
            items = [_stored_fields(i) for i in (item if isinstance(item, list) else [item])
                     if i is not None and i != ""]
            if items:
                out[key] = _by_name(items)
        return out
    return str(value).lower() if isinstance(value, bool) else html.unescape(str(value))


def stored_content_findings(xml_bytes: bytes, api_name: str, stored: Dict) -> List[str]:
    """Compare a sent version's steps and variables with the ``Metadata`` the org stored.
    One message per kind (steps, variables) that differs. Pure."""
    version = _named_version(ET.fromstring(xml_bytes), api_name)
    findings = []
    for kind in ("steps", "variables"):
        sent = {f["name"][0]: f for f in map(_xml_fields, version.findall(f"{_MD_NS}{kind}"))}
        org = {f["name"][0]: f for f in map(_stored_fields, stored.get(kind) or [])}
        problems = []
        for name in sorted(sent.keys() | org.keys()):
            a, b = sent.get(name), org.get(name)
            if a == b:
                continue
            if a is None or b is None:
                problems.append(f"{name} ({'unexpected' if a is None else 'missing'})")
            else:
                fields = sorted(k for k in a.keys() | b.keys() if a.get(k) != b.get(k))
                problems.append(f"{name} (different {', '.join(fields)})")
        if problems:
            findings.append(f"{api_name}: {len(problems)} stored {kind} differ from the deployed "
                            f"package: {'; '.join(problems)}.")
    return findings


def version_findings(expected: List[Dict], org_versions: Dict[str, List[Dict]],
                     now=None, target_org: Optional[str] = None) -> List[str]:
    """Compare what the deploy sent with the org's ExpressionSetVersion rows.

    ``org_versions`` maps a definition DeveloperName to its rows (the
    ``_guards.VERSION_FIELDS``). Returns one message per problem; an empty list means
    every deployed version exists under its VersionNumber and every version the
    deploy activated is the executing one. ``target_org`` (the org's username) lets a
    finding print a complete read-only inspect command. Pure.
    """
    findings: List[str] = []
    for version in expected:
        definition, api_name = version["definition"], version["apiName"]
        rows = org_versions.get(definition) or []
        table = version_rows(rows) or "(none)"
        match = [r for r in rows if r.get("ApiName") == api_name]
        if not match:
            findings.append(
                f"{definition}: no ExpressionSetVersion named {api_name} after the deploy. "
                f"Versions in the org: {table}."
            )
            continue
        row = match[0]
        if version.get("versionNumber") is not None and \
                row.get("VersionNumber") != version["versionNumber"]:
            findings.append(
                f"{definition}: {api_name} is VersionNumber {row.get('VersionNumber')} in "
                f"the org but {version['versionNumber']} in the deployed package; the "
                "deploy matches versions by VersionNumber, so the repo's change may not "
                f"have reached this version. Versions in the org: {table}."
            )
            continue
        if version.get("status") != _ACTIVE:
            continue
        if not row.get("IsActive"):
            findings.append(
                f"{definition}: {api_name} was deployed Active but is inactive. "
                f"Versions in the org: {table}."
            )
            continue
        running = executing_version(rows, now)
        if running is None or running.get("ApiName") != api_name:
            runs = (f"{running.get('ApiName')} (v{running.get('VersionNumber')}) is the "
                    "executing version (highest Rank among active versions in their "
                    "date window; earliest created among null Ranks)" if running else
                    f"{api_name}'s date window does not cover now, so it is not running")
            # A complete read-only command only when every value is known; the step
            # a formula edit needs is not, so set_step_formula.py is named in words.
            inspect = (
                f" Inspect it with python3 {script_path('describe_expression_set.py')} "
                f"--target-org {target_org} --developer-name {definition} --version "
                f"{running['ApiName']} --labels"
                if running and running.get("ApiName") and target_org else ""
            )
            findings.append(
                f"{definition}: the deployed {api_name} is active but does not execute; "
                f"{runs}, so pricing runs it and the repo change has no effect. "
                f"Versions in the org: {table}. Edit or re-rank the executing version "
                f"({script_path('set_step_formula.py')} for formulas, naming the "
                f"step).{inspect}"
            )
    return findings


class DeployExpressionSets(Deploy):
    """Deploy expression sets, then fail (or warn) when a deployed version is not the one that executes."""

    task_options = {
        **getattr(Deploy, "task_options", {}),
        "version_check": {
            "description": (
                "What a post-deploy version finding does: 'fail' (default) fails the "
                "task, 'warn' logs it and continues. A finding is a deployed version "
                "that is missing, under a different VersionNumber than deployed, "
                "inactive when the deploy activates it, or not the version that "
                "executes (highest Rank among active versions in their date window; "
                "earliest created among null Ranks), or, with an overlay, a stored step or "
                "variable that differs from the deployed package. Set warn for future builds on an "
                "org whose version chain is known and accepted."
            ),
            "required": False,
        },
        "overlay_file": {
            "description": (
                "Overlay JSON (addSteps and addVariables only) to merge into the package "
                "before the deploy, so the version is activated once with those steps. The "
                "context tags the steps write must exist first."
            ),
            "required": False,
        },
        "apply_overlay": {
            "description": "Merge overlay_file (default: true). False deploys the source as it is.",
            "required": False,
        },
    }

    def _init_options(self, kwargs):
        super()._init_options(kwargs)
        self.version_check = version_check_mode(self.options.get("version_check"))
        path = self.options.get("overlay_file")
        wanted = option_flag(self.options.get("apply_overlay"), "apply_overlay",
                             TaskOptionsError, True)
        # Read before the deploy, so a bad file fails with nothing sent. CumulusCI changes to
        # the repo root only when it runs a task, after this, so a relative path is resolved here.
        self.overlay = (load_overlay(Path(self.project_config.repo_root) / path)
                        if path and wanted else None)

    def _get_package_zip(self, path):
        # Keep the exact package sent (converted with .forceignore applied, then
        # transformed), so the read-back expects only what was deployed.
        package_zip = super()._get_package_zip(path)
        if self.overlay and isinstance(package_zip, str):
            package_zip = overlay_package(package_zip, self.overlay)
            self.logger.info(
                f"Merged overlay {self.options['overlay_file']} into "
                f"{self.overlay['versionApiName']}: {len(self.overlay.get('addSteps') or [])} "
                f"step(s), {len(self.overlay.get('addVariables') or [])} variable(s).")
        self._deployed_package = package_zip if isinstance(package_zip, str) else None
        return package_zip

    def _run_task(self):
        self._deployed_package = None
        result = super()._run_task()
        if getattr(self, "check_only", False):
            self.logger.info("check_only deploy; skipping the version read-back.")
            return result
        self._warn_promotions_step_gone()
        self._check_versions()
        return result

    def _warn_promotions_step_gone(self) -> None:
        """One warning when the org has the prepare_promotions_default library as its default and this deploy sent
        the pricing procedure without the step. One settings read, no write, and never a failure: a stop here
        would leave the build half way."""
        try:
            package = self._deployed_package
            if not package or PRICING_PROCEDURE not in {v["definition"] for v in deployed_versions(package)} \
                    or b"PromotionExecution" in package_member(package, PRICING_PROCEDURE):
                return
            settings = read_settings(self.org_config.username, str(self.project_config.repo_root))
            if settings.get(DEFAULT_LIBRARY_FIELD) == PROMOTIONS_LIBRARY:
                self.logger.warning(PROMOTIONS_STEP_GONE)
        except Exception as exc:  # noqa: BLE001 -- a look, never a reason to stop
            self.logger.info(f"Did not check for the promotions pricing step: {exc}")

    def _check_versions(self):
        expected = deployed_versions(getattr(self, "_deployed_package", None))
        if not expected:
            self.logger.info("No expression set versions were deployed; nothing to read back.")
            return
        definitions = sorted({v["definition"] for v in expected})
        try:
            org_versions = self._org_versions(definitions)
            findings = version_findings(
                expected, org_versions,
                target_org=getattr(getattr(self, "org_config", None), "username", None))
            notes = {d: rank_order_warning(org_versions.get(d) or []) for d in definitions}
        except Exception as exc:  # noqa: BLE001 — a query or an unreadable version date
            # The read-back could not run (a persisting transient error after the
            # retries, or any other error at once): same fail/warn decision as a
            # finding, so warn mode never fails the build on the check itself.
            self._conclude([f"Version read-back could not run: {exc}"],
                           "The deploy succeeded, but the version read-back could not "
                           "run, so the deployed change is unverified.")
            return
        try:
            findings += self._overlay_findings()
        except Exception as exc:  # noqa: BLE001 — must not hide the version findings above
            findings.append(f"The stored-step read-back could not run, so the overlay's steps "
                            f"are unverified: {exc}")
        for definition, note in notes.items():
            if note:
                self.logger.warning(f"{definition}: {note}")
        if not findings:
            self.logger.info(
                f"Version read-back: all {len(expected)} deployed version(s) exist under "
                "their deployed VersionNumber, and each one the deploy activated is the "
                "version that executes."
                + (" The overlaid version's stored steps and variables match the package."
                   if getattr(self, "overlay", None) else "")
            )
            return
        self._conclude(findings, (
            f"{len(findings)} expression set version finding(s) after the deploy; the "
            "deployed change may not be what pricing runs."
        ))

    def _overlay_findings(self) -> List[str]:
        """Differences between the overlaid version as sent and as stored; none without
        an overlay."""
        overlay = getattr(self, "overlay", None)
        if not overlay:
            return []
        definition, api_name = overlay["expressionSetApiName"], overlay["versionApiName"]
        sent = package_member(self._deployed_package, definition)
        number = next(v["versionNumber"] for v in versions_from_xml(definition, sent)
                      if v["apiName"] == api_name)
        # By definition and VersionNumber: a Connect PATCH can rewrite the DeveloperName.
        rows = self._query_all(
            "SELECT Metadata FROM ExpressionSetDefinitionVersion WHERE "
            f"ExpressionSetDefinition.DeveloperName = {soql_quote(definition)} "
            f"AND VersionNumber = {number}", tooling=True).get("records", [])
        if not rows:
            return [f"{definition}: no stored definition for {api_name} to compare."]
        findings = stored_content_findings(sent, api_name, rows[0].get("Metadata") or {})
        if findings:
            findings[-1] += (
                " Later build steps do not repair this. For missing overlay steps or variables, "
                f"run apply_expression_set_overlay with overlay_file {self.options['overlay_file']} "
                "before the remaining steps. A step that is stored but different needs an "
                "updateSteps overlay; a variable, its name in removeVariables and its "
                "definition in addVariables.")
        return findings

    def _conclude(self, findings: List[str], message: str) -> None:
        """Log ``findings``, then fail (``version_check: fail``) or warn and go on."""
        log = self.logger.error if self.version_check == "fail" else self.logger.warning
        for finding in findings:
            log(finding)
        if self.version_check == "fail":
            # No run command is printed: re-running this step on this org is refused,
            # and the warn option belongs to a new build, not this one.
            raise CumulusCIFailure(
                message + " The deploy has already been applied, and re-running this "
                "step on a built org is refused by the platform, so do not re-run it "
                "(a build-harness resume restarts at the failed step, so it would re-run "
                "it too): for this org, first repair any overlay step or variable reported "
                "above, then run the prepare_rlm_org steps after this one, in "
                "order (cci flow info prepare_rlm_org lists them), and if the wrong "
                "version executes, edit or re-rank the executing version "
                f"({script_path('set_step_formula.py')} for formulas). On a new "
                "build of an org whose version chain is known and accepted, set "
                "version_check to warn: the task option -o version_check warn, or the "
                "flow option -o activate_and_deploy_expression_sets__version_check "
                "warn.\n"
                + READBACK_FAILURE_SIGNATURE
            )
        self.logger.warning(message + " Continuing (version_check: warn).")

    def _query_all(self, soql: str, tooling: bool = False) -> Dict:
        """``query_all``, or one Tooling API query with ``tooling``, retried on a transient
        error (``is_transient_query_error``) up to ``READBACK_QUERY_ATTEMPTS`` times, waiting
        2 then 4 seconds. The sleep is ``self._sleep`` when set (tests), else ``time.sleep``
        looked up at call time."""
        for attempt in range(1, READBACK_QUERY_ATTEMPTS + 1):
            try:
                if tooling:
                    return self._sf.toolingexecute("query", params={"q": soql})
                return self._sf.query_all(soql)
            except Exception as exc:  # noqa: BLE001 -- classified, then re-raised
                if attempt == READBACK_QUERY_ATTEMPTS or not is_transient_query_error(exc):
                    raise
                wait = 2 * attempt
                self.logger.warning(
                    f"Version read-back query failed ({exc}); retrying in {wait}s "
                    f"(attempt {attempt}/{READBACK_QUERY_ATTEMPTS}).")
                (getattr(self, "_sleep", None) or time.sleep)(wait)
        raise AssertionError("unreachable")  # pragma: no cover

    def _org_versions(self, definitions: List[str]) -> Dict[str, List[Dict]]:
        """``{definition DeveloperName: [ExpressionSetVersion rows]}``, two queries."""
        names = ", ".join(soql_quote(d) for d in definitions)
        sets = self._query_all(
            "SELECT Id, ExpressionSetDefinition.DeveloperName FROM ExpressionSet "
            f"WHERE ExpressionSetDefinition.DeveloperName IN ({names})"
        ).get("records", [])
        by_set = {
            r["Id"]: (r.get("ExpressionSetDefinition") or {}).get("DeveloperName")
            for r in sets
        }
        out: Dict[str, List[Dict]] = {d: [] for d in definitions}
        if not by_set:
            return out
        ids = ", ".join(soql_quote(i) for i in by_set)
        rows = self._query_all(
            f"SELECT {VERSION_FIELDS}, ExpressionSetId "
            f"FROM ExpressionSetVersion WHERE ExpressionSetId IN ({ids})"
        ).get("records", [])
        for row in rows:
            definition = by_set.get(row.get("ExpressionSetId"))
            if definition in out:
                out[definition].append(row)
        return out

    @property
    def _sf(self):
        """A Salesforce client on the project's API version, built once per run.

        ``org_config.salesforce_client`` follows the org's newest API version, which
        drifts once an org is upgraded ahead of the project (same as
        DeactivateChangedDecisionTables._sf).
        """
        if getattr(self, "_sf_client", None) is None:
            api_version = project_api_version(self.project_config, default="")
            if not api_version or Salesforce is None:
                self._sf_client = self.org_config.salesforce_client
            else:
                self._sf_client = Salesforce(
                    instance=self.org_config.instance_url.replace("https://", ""),
                    session_id=self.org_config.access_token,
                    version=api_version,
                )
        return self._sf_client
