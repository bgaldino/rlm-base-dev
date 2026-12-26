"""Deploy a Data Processing Engine (DPE) definition over the one an org already has.

The platform's rule, measured on 264 (2026-12-26): an Active definition takes only a change of status.
A deploy that sends anything as Active over it is refused, even the same content ("You can't edit an active
Data Processing Engine definition"). A deploy that sends a changed body as Inactive succeeds and deactivates it,
but the changed body is dropped without a word: only the next deploy stores it. So the steps are: deactivate with
the org's own content, then deploy the new body as Active.

`DpeDefinitionTask` holds the retrieve, deploy and restore that every such task needs.
`DeployDpeBundle` deploys a repo bundle with one definition. `rlm_patch_liable_summary_dpe` patches one that the
platform ships.
"""
import re
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from collections import Counter
from pathlib import Path
from xml.sax.saxutils import escape

# Import before CumulusCI: cumulusci's project_config does sys.modules.setdefault("tasks", <synthetic>) and then
# sets tasks.__path__ = [], which empties the repo package's path, so a later `tasks.soql_utils` import fails.
from tasks.soql_utils import project_api_version
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from sf_errors import sf_error_detail  # noqa: E402

try:
    from cumulusci.tasks.salesforce import BaseSalesforceTask
    from cumulusci.core.exceptions import CommandException, TaskOptionsError
except ImportError:
    BaseSalesforceTask = object
    CommandException = RuntimeError
    TaskOptionsError = ValueError

_STATUS = re.compile(r"<status>(\w+)</status>")
DEFINITION_FOLDER = "batchCalcJobDefinitions"
# The folders a bundle may hold, and the metadata type of each.
FOLDER_TYPES = {DEFINITION_FOLDER: "BatchCalcJobDefinition", "ObjectHierarchyRelationship": "ObjectHierarchyRelationship"}
# What an org adds to a definition whose file leaves it out, and the value it adds (None: any value).
ORG_ADDS = {"apiVersion": None, "definitionType": "Calcservice", "hasLookUpMultipleValues": "false",
            "displayOrder": None, "shouldMngRowLockForGroupedRec": "false", "writebackUser": None}


def definition_status(name: str, text: str) -> str:
    found = _STATUS.findall(text)
    if len(found) != 1:
        raise CommandException(f"{name}: expected one <status> element, found {len(found)}.")
    return found[0]


def with_status(name: str, text: str, status: str) -> str:
    """`text` with its one status element set to `status`, and nothing else changed."""
    return text.replace(f"<status>{definition_status(name, text)}</status>", f"<status>{status}</status>")


def _tree(node, left_out=frozenset()) -> tuple:
    """(tag, text, children in a fixed order): the org returns the elements in another order than the file."""
    tag = node.tag.rsplit("}", 1)[-1]
    children = sorted(_tree(child, left_out) for child in node if not _org_added(child, left_out))
    return tag, "" if len(node) else (node.text or "").strip(), tuple(children)


def _org_added(node, left_out) -> bool:
    tag = node.tag.rsplit("}", 1)[-1]
    return tag in left_out and ORG_ADDS[tag] in (None, (node.text or "").strip())


def _values(tree: tuple, path: str = "") -> Counter:
    tag, text, children = tree
    here = f"{path}/{tag}" if path else tag
    return sum((_values(child, here) for child in children), Counter()) if children else Counter([(here, text)])


def definition_differences(file_text: str, org_text: str) -> list:
    """What differs between a definition file and the org's copy, as lines to log; empty when nothing does.

    An element that the org adds by itself (`ORG_ADDS`) is no difference when the file leaves it out everywhere.
    """
    file_root, org_root = (ET.fromstring(text.encode("utf-8")) for text in (file_text, org_text))
    in_file = {node.tag.rsplit("}", 1)[-1] for node in file_root.iter()}
    ours, theirs = _tree(file_root), _tree(org_root, frozenset(ORG_ADDS) - in_file)
    if ours == theirs:
        return []
    ours, theirs = _values(ours), _values(theirs)
    lines = [f"only in {where}: {path} = {text or 'blank'}" for where, rest in
             (("the file", ours - theirs), ("the org", theirs - ours)) for path, text in sorted(rest.elements())]
    return lines or ["the same values, grouped in another way"]


class DpeDefinitionTask(BaseSalesforceTask):
    """Retrieve, deploy and restore one definition with the `sf` CLI. Subclasses set `definition`."""

    definition = ""
    # What stays broken while the definition is Inactive, for the error log.
    while_inactive = "Nothing that uses it will run until it is activated again."

    def _require_username(self):
        self._username = getattr(self.org_config, "username", None)
        if not self._username:
            raise TaskOptionsError("No target org username available for the retrieve and deploy.")

    def _sf(self, args):
        return subprocess.run(["sf", *args, "--target-org", self._username, "--json"],
                              capture_output=True, text=True)

    def _definition_file(self, bundle: Path) -> Path:
        return bundle / DEFINITION_FOLDER / f"{self.definition}.batchCalcJobDefinition"

    def _status(self, text: str) -> str:
        return definition_status(self.definition, text)

    def _retrieve(self, target: Path):
        """The retrieved bundle directory (holding package.xml), or None when the org has no such definition."""
        result = self._sf(["project", "retrieve", "start", "--metadata", f"BatchCalcJobDefinition:{self.definition}",
                           "--target-metadata-dir", str(target), "--unzip", "--wait", "10"])
        if result.returncode != 0:
            raise CommandException(f"Retrieving {self.definition} failed: {sf_error_detail(result)}")
        # A missing component is not a failure: sf exits 0 and writes only package.xml, with a
        # "cannot be found" message [Measured: 2026-12-07, sf 2.160, 264 scratch org].
        files = list(target.rglob(f"{self.definition}.batchCalcJobDefinition"))
        return files[0].parent.parent if files else None

    def _deploy(self, bundle: Path, source: Path, text: str, step: str):
        source.write_text(text, encoding="utf-8")
        self._deploy_bundle(bundle, f"{self.definition} {step}")

    def _deploy_bundle(self, bundle: Path, what: str):
        result = self._sf(["project", "deploy", "start", "--metadata-dir", str(bundle), "--wait", "10"])
        if result.returncode != 0:
            raise CommandException(f"{what} deploy failed: {sf_error_detail(result)}")


class DeployDpeBundle(DpeDefinitionTask):
    task_docs = """
    Deploy a bundle that holds one Data Processing Engine definition, which its file declares Active.

    The other components of the bundle are deployed first, on every run. Then the definition: created when the org
    has none; left alone, and so never deactivated, when the org's copy is Active and equal to the file; and
    otherwise replaced by the file, an edit made in the org included. If replacing an Active one fails, the org's
    own copy is put back Active. The result is read back, and a failure says what the org holds.
    """
    task_options = {
        "path": {"description": "The bundle's folder, in source format.", "required": True},
    }

    def _run_task(self):
        self._require_username()
        folder = Path(self.options["path"])
        found = sorted(folder.glob(f"{DEFINITION_FOLDER}/*.batchCalcJobDefinition-meta.xml"))
        if len(found) != 1:
            raise TaskOptionsError(f"{folder} must hold one Data Processing Engine definition, found {len(found)}.")
        self.definition = found[0].name.split(".")[0]
        wanted = found[0].read_text(encoding="utf-8")
        if self._status(wanted) != "Active":
            raise TaskOptionsError(f"{found[0]} must declare the definition Active.")
        with tempfile.TemporaryDirectory(prefix="dpe-") as tmp:
            tmp = Path(tmp)
            others = [path for path in sorted(folder.glob("*/*-meta.xml")) if path != found[0]]
            if others:
                self._deploy_bundle(self._bundle(tmp / "others", others), f"{folder.name}: the other components'")
                self.logger.info(f"Deployed {len(others)} other component(s) of {folder.name}.")
            self._put_definition(tmp, found[0], wanted)

    def _put_definition(self, tmp: Path, path: Path, wanted: str):
        name = self.definition
        held = self._held(tmp / "before")
        differences = [] if held is None else definition_differences(wanted, held)
        if held is not None and not differences:
            self.logger.info(f"{name} is on the org, Active and equal to the file: left alone, not deactivated.")
            return
        bundle = self._bundle(tmp / "definition", [path])
        source = self._definition_file(bundle)
        if held is None:
            self.logger.info(f"{name} is not on the org: creating it.")
            self._deploy_checked(tmp, bundle, source, wanted, "create")
        else:
            self.logger.info("\n".join([f"{name} on the org differs from the file and is replaced by it:",
                                        *(f"  {line}" for line in differences[:10]),
                                        *([f"  and {len(differences) - 10} more"] if len(differences) > 10 else [])]))
            if self._status(held) != "Active":
                # Nothing to put back: it was not running before.
                self._deploy_checked(tmp, bundle, source, wanted, "replace")
            else:
                self._replace_active(tmp, bundle, source, held, wanted)
        self.logger.info(f"{name}: read back Active and equal to the file.")

    def _deploy_checked(self, tmp: Path, bundle: Path, source: Path, wanted: str, step: str):
        """Deploy where no Active definition is at stake; a failure says what the org is left with."""
        try:
            self._deploy(bundle, source, wanted, step)
            self._check(tmp / "after", wanted)
        except Exception as exc:
            try:
                state = f"On the org {self.definition} is now {self._state(self._held(tmp / 'end'))}"
            except Exception as unread:  # noqa: BLE001 - the first failure is the one to raise
                state = f"What the org holds now is unknown, because it could not be read back ({unread})."
            raise CommandException(f"{exc}\n{state}") from exc

    def _state(self, text) -> str:
        """What the org holds, as the end of a sentence. `text` is its copy, or None."""
        if text is None:
            return "missing. Run this task again."
        if self._status(text) == "Active":
            return "Active, with content that this run did not mean to leave. Run this task again."
        return f"{self._status(text)}. {self.while_inactive}"

    def _replace_active(self, tmp: Path, bundle: Path, source: Path, held: str, wanted: str):
        try:
            self._deploy(bundle, source, with_status(self.definition, held, "Inactive"), "deactivate")
            self._deploy(bundle, source, wanted, "replace")
            self._check(tmp / "after", wanted)
        except Exception as exc:
            raise CommandException(f"{exc}\n{self._put_back(tmp, bundle, source, held)}") from exc

    def _put_back(self, tmp: Path, bundle: Path, source: Path, held: str) -> str:
        """Leave the org's own copy Active again, and say what the org holds. Never raises."""
        name, problem = self.definition, None
        try:
            now = self._held(tmp / "failed")
            if now is None or definition_differences(held, now):
                if now is not None and self._status(now) == "Active":  # the new body landed: it takes no edit
                    self._deploy(bundle, source, with_status(name, now, "Inactive"), "deactivate")
                self._deploy(bundle, source, held, "restore")
        except Exception as exc:  # noqa: BLE001 - the first failure is the one to raise
            problem = exc
        try:
            now = self._held(tmp / "end")
        except Exception as exc:  # noqa: BLE001
            return (f"What the org holds now is unknown, because it could not be read back ({exc}). {name} may be "
                    f"Inactive. {self.while_inactive}")
        if now is not None and not definition_differences(held, now):
            return f"The org holds {name} as it was before this run, Active (read back)."
        return f"{name} could not be put back{f' ({problem})' if problem else ''}: it is now {self._state(now)}"

    def _held(self, target: Path):
        """The org's copy of the definition, or None."""
        bundle = self._retrieve(target)
        return self._definition_file(bundle).read_text(encoding="utf-8") if bundle else None

    def _check(self, target: Path, wanted: str):
        held = self._held(target)
        differences = ["it is not on the org"] if held is None else definition_differences(wanted, held)
        if differences:
            raise CommandException("\n".join([f"{self.definition} was deployed, but does not read back as the file:",
                                              *(f"  {line}" for line in differences[:10])]))

    def _bundle(self, target: Path, files: list) -> Path:
        """A metadata-format copy of source-format files that each are one component, with its package.xml."""
        members = {}
        for path in files:
            if path.parent.name not in FOLDER_TYPES:
                raise TaskOptionsError(f"{path}: this task deploys only {', '.join(sorted(FOLDER_TYPES))}.")
            copy = target / path.parent.name / path.name.removesuffix("-meta.xml")
            copy.parent.mkdir(parents=True, exist_ok=True)
            copy.write_text(path.read_text(encoding="utf-8"), encoding="utf-8")
            members.setdefault(FOLDER_TYPES[path.parent.name], []).append(copy.name.split(".")[0])
        types = "".join(f"<types>{''.join(f'<members>{escape(m)}</members>' for m in names)}<name>{kind}</name></types>"
                        for kind, names in sorted(members.items()))
        (target / "package.xml").write_text(
            '<?xml version="1.0" encoding="UTF-8"?>\n<Package xmlns="http://soap.sforce.com/2006/04/metadata">'
            f"{types}<version>{project_api_version(self.project_config, TaskOptionsError)}</version></Package>\n",
            encoding="utf-8")
        return target
