"""Deploy a Data Processing Engine (DPE) definition over the one an org already has.

The platform's rule, measured on 264 (2026-12-26): an Active definition takes only a change of status.
A deploy that sends anything as Active over it is refused, even the same content ("You can't edit an active
Data Processing Engine definition"). A deploy that sends a changed body as Inactive succeeds and deactivates it,
but the changed body is dropped without a word: only the next deploy stores it. So the steps are: deactivate with
the org's own content, then deploy the new body as Active.

`DpeDefinitionTask` holds the retrieve and the deploy that every such task needs; `rlm_patch_liable_summary_dpe`
patches a definition that the platform ships. `DeployDpeBundle` deploys a repo bundle with one definition.
"""
import json
import re
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from decimal import Decimal
from os.path import commonprefix
from pathlib import Path
from xml.sax.saxutils import escape

# Import before CumulusCI: cumulusci's project_config does sys.modules.setdefault("tasks", <synthetic>) and then
# sets tasks.__path__ = [], which empties the repo package's path, so a later `tasks.soql_utils` import fails.
from tasks.soql_utils import option_flag, project_api_version, soql_quote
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
FOLDER_TYPES = {DEFINITION_FOLDER: "BatchCalcJobDefinition",
                "ObjectHierarchyRelationship": "ObjectHierarchyRelationship"}
# A number as XML writes one. A leading zero makes it a code, not a number.
_NUMBER = re.compile(r"-?(0|[1-9]\d*)(\.\d+)?")
_MAY_CHANGE = "A deploy may still be running on the org and change this: look again in some minutes."
_RERUN = ("Without replace_when_different true, another run of this task leaves a definition that is on the org as it "
          "is, and warns if it differs from the file.")
_WRITEBACK_USER = re.compile(r"<writebackUser>[^<]*</writebackUser>")


def definition_status(name: str, text: str) -> str:
    found = _STATUS.findall(text)
    if len(found) != 1:
        raise CommandException(f"{name}: expected one <status> element, found {len(found)}.")
    return found[0]


def with_status(name: str, text: str, status: str) -> str:
    """`text` with its one status element set to `status`, and nothing else changed."""
    return text.replace(f"<status>{definition_status(name, text)}</status>", f"<status>{status}</status>")


def _tag(node) -> str:
    return node.tag.rsplit("}", 1)[-1]


def _value(text) -> str:
    """The text in the form to compare: `True` is `true` and `1.0` is `1`."""
    text = (text or "").strip()
    if text.lower() in ("true", "false"):
        return text.lower()
    return format(Decimal(text).normalize() + 0, "f") if _NUMBER.fullmatch(text) else text


def _excerpts(*texts) -> list:
    """Each text as it is, or when it is long, 80 characters that show where the texts part."""
    start = max(0, len(commonprefix(texts)) - 20)
    return [(text if len(text) <= 80 else f"{'...' * bool(start)}{text[start:start + 80]}... ({len(text)} characters)")
            or "nothing" for text in texts]


def _listed(first: str, lines: list) -> str:
    return "\n  ".join([f"{first} ({len(lines)} in all):", *lines[:10]])


def _by_name(node) -> dict:
    """The children of `node` by name, without those that are empty."""
    found = {}
    for child in node:
        found.setdefault(_tag(child), []).extend([child] if "".join(child.itertext()).strip() else [])
    return found


def _pair(ours: list, theirs: list, path: str) -> tuple:
    """`(ours, theirs)` that stay over once as many as possible are paired, whatever their order."""
    fits = [[n for n, other in enumerate(theirs) if not _differences(one, other, path)] for one in ours]
    taken = {}

    def place(one, tried):
        for n in fits[one]:
            if n not in tried:
                tried.add(n)
                if n not in taken or place(taken[n], tried):
                    taken[n] = one
                    return True
        return False

    left = [one for n, one in enumerate(ours) if not place(n, set())]
    return left, [other for n, other in enumerate(theirs) if n not in taken]


def _differences(ours, theirs, path: str) -> list:
    if not len(ours):
        mine, held = _value(ours.text), _value(theirs.text)
        return [] if mine == held else ["{}: the file has {}, the org {}".format(path, *_excerpts(mine, held))]
    lines, org = [], _by_name(theirs)
    for name, mine in _by_name(ours).items():
        here = f"{path}/{name}"
        left, extra = _pair(mine, org.get(name, []), here)
        if len(left) == len(extra) == 1:
            lines += _differences(left[0], extra[0], here)
            continue
        if not org.get(name):
            left = [one for one in left if _value(one.text) != "false"]  # a default that the org did not return
        for where, nodes in (("the file", left), ("the org", extra)):
            lines += [f"{here}: only in {where}: {' '.join(''.join(node.itertext()).split())[:80]}" for node in nodes]
    return lines


def definition_differences(file_text: str, org_text: str) -> list:
    """Where the org's copy does not hold the definition file, as lines to log; empty when it does.

    Each element of the file must be in the org's copy with the same value, and as often. A child whose name the
    file's own element does not have is the platform's, and is ignored. Order does not count, an empty element is the
    same as none, and so is a missing one where the file says `false`.
    """
    ours, theirs = (ET.fromstring(text.encode("utf-8")) for text in (file_text, org_text))
    return _differences(ours, theirs, _tag(ours))


class DpeDefinitionTask(BaseSalesforceTask):
    """Retrieve and deploy one definition with the `sf` CLI. Subclasses set `definition`."""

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

    The org's copy is read first; when that fails, nothing is deployed. The other components of the bundle are deployed
    on every run. Then the definition, created Active when the org has none. One that is there is left as it is, with a
    warning when it differs from the file or is Inactive. With `replace_when_different` true, the file replaces it, an
    edit made in the org included. That deactivates an Active one for a moment. If it fails or is interrupted, the org's
    own copy is deployed again and the task says what the org then holds.
    """
    task_options = {
        "path": {"description": "The bundle's folder, in source format.", "required": True},
        "replace_when_different": {
            "description": "true: replace a definition on the org that differs from the file or is Inactive. That "
                           "deactivates an Active one for a moment; if it fails, the org's own is put back. "
                           "Default false: leave it, and warn."},
    }
    _unsure = False  # a deploy of this run was refused, cut short or not finished

    def _run_task(self):
        self._require_username()
        folder = Path(self.options["path"])
        replace = option_flag(self.options.get("replace_when_different"), "replace_when_different", TaskOptionsError)
        found = sorted(folder.glob(f"{DEFINITION_FOLDER}/*.batchCalcJobDefinition-meta.xml"))
        if len(found) != 1:
            raise TaskOptionsError(f"{folder} must hold one Data Processing Engine definition, found {len(found)}.")
        self.definition = found[0].name.split(".")[0]
        wanted = found[0].read_text(encoding="utf-8")
        if self._status(wanted) != "Active":
            raise TaskOptionsError(f"{found[0]} must declare the definition Active.")
        with tempfile.TemporaryDirectory(prefix="dpe-") as tmp:
            tmp = Path(tmp)
            try:
                held = self._held(tmp / "before")
                if held is not None and replace:
                    self._status(held)  # the steps depend on it
            except Exception as exc:
                raise CommandException(f"Reading {self.definition} from the org failed: {exc}\n"
                                       "Nothing was deployed.") from exc
            others = [path for path in sorted(folder.glob("*/*-meta.xml")) if path != found[0]]
            if others:
                try:
                    self._deploy_bundle(self._bundle(tmp / "others", others), f"{folder.name}: the other components'")
                except CommandException as exc:
                    raise CommandException(f"{exc}\n{self.definition} was not touched. A deploy may "
                                           "still be running on the org: run this task again in some minutes.") from exc
                self.logger.info(f"Deployed {len(others)} other component(s) of {folder.name}.")
            if self._needs_deploy(wanted, held, replace):
                self._put(tmp, self._bundle(tmp / "definition", [found[0]]), wanted, held)

    def _needs_deploy(self, wanted: str, held, replace: bool) -> bool:
        if held is None:
            self.logger.info(f"{self.definition} is not on the org: creating it.")
            return True
        differences = definition_differences(wanted, held)
        if not differences:
            self.logger.info(f"{self.definition} is on the org, Active and equal to the file: left alone.")
            return False
        listed = _listed(f"{self.definition} on the org differs from the file", differences)
        if replace:
            self.logger.info(f"{listed}\nThe file replaces it. An Active one is deactivated for a moment.")
        else:
            self.logger.warning(f"{listed}\nIt was left as it is. To replace it with the file, "
                                f"{self._replace_command()}\n"
                                "That deactivates an Active one for a moment; if it fails, the task puts the org's own "
                                "back and says what the org holds.")
        return replace

    def _replace_command(self) -> str:
        """The command, when a task of the project deploys this bundle; `cci task run` does not tell a task its name."""
        for name, task in (self.project_config.tasks or {}).items():
            path = (task.get("options") or {}).get("path")
            if str(task.get("class_path")).endswith(f".{type(self).__name__}") and path == str(self.options["path"]):
                # No org identifier: a CCI name can be the username, an email address, and the log is kept.
                return f"run:\ncci task run {name} --org <cci_alias> -o replace_when_different true"
        return "run this task again with the same options and replace_when_different true."

    def _deploy_bundle(self, bundle: Path, what: str):
        before, self._unsure = self._unsure, True
        super()._deploy_bundle(bundle, what)
        self._unsure = before

    def _put(self, tmp: Path, bundle: Path, wanted: str, held):
        """Deploy the file. When that fails and the org's own copy was Active, deploy that again."""
        name, source = self.definition, self._definition_file(bundle)
        own = held if held is not None and self._status(held) == "Active" else None
        try:
            if own:
                self._deploy(bundle, source, with_status(name, own, "Inactive"), "deactivate")
            self._deploy(bundle, source, wanted, "replace" if held else "create")
            try:
                now = self._held(tmp / "after")
            except Exception:  # noqa: BLE001 - one failed read is no reason to undo a good deploy
                now = self._held(tmp / "again")
            differences = ["it is not on the org"] if now is None else definition_differences(wanted, now)
            if differences:
                raise CommandException(_listed(f"{name} was deployed, but reads back different", differences))
        except BaseException as exc:  # an interrupt too: it can leave the definition Inactive
            state = self._put_back(tmp, bundle, source, wanted, own)
            if isinstance(exc, Exception):
                raise CommandException(f"{exc}\n{state}") from exc
            self.logger.error(state)
            raise
        self.logger.info(f"{name}: read back Active and equal to the file.")

    def _put_back(self, tmp: Path, bundle: Path, source: Path, wanted: str, own) -> str:
        """Deploy the org's own copy, if it was Active, as Inactive and then as Active, and return what the org holds.

        That works whatever the org holds and while a deploy is still running, because the org runs them in turn."""
        name, said = self.definition, []
        if own:
            self.logger.error(f"Replacing {name} did not succeed. Putting the org's own copy back: until this task "
                              "says that it is back, it may be Inactive.")
            for text, step in ((with_status(name, own, "Inactive"), "deactivate"), (own, "restore")):
                try:
                    self._deploy(bundle, source, text, step)
                except Exception as exc:  # noqa: BLE001 - the first failure is the one to raise
                    said.append(f"Putting it back: {exc}")
        try:
            said.append(self._state(self._held(tmp / "end"), wanted, own))
        except Exception as exc:  # noqa: BLE001
            said.append(f"{name} may be Inactive: the org could not be read ({exc}). {self.while_inactive}")
        if self._unsure:
            said.append(_MAY_CHANGE)
        said.append(_RERUN)
        return "\n".join(said)

    def _state(self, now, wanted: str, own) -> str:
        name = self.definition
        if now is None:
            return f"{name} is now missing on the org."
        before, after = (_WRITEBACK_USER.sub("", text or "") for text in (own, now))
        if own and not definition_differences(before, after) + definition_differences(after, before):
            return f"The org holds {name} as it was before this run, Active (read back)."
        if self._status(now) != "Active":
            return f"{name} is now {self._status(now)}. {self.while_inactive}"
        if not definition_differences(wanted, now):
            return f"{name} is now Active, equal to the file."
        return f"{name} is now Active, with other content than the file{' and than before this run' if own else ''}."

    def _held(self, target: Path):
        """The org's copy, or None when a query finds none either: a retrieve without a file is not proof.

        A copy that does not parse and an answer without a list of records are failed reads."""
        bundle = self._retrieve(target)
        if bundle:
            text = self._definition_file(bundle).read_text(encoding="utf-8")
            try:
                ET.fromstring(text.encode("utf-8"))
            except ET.ParseError as exc:
                raise CommandException(f"the org's copy of {self.definition} is not valid XML: {exc}") from exc
            return text
        result = self._sf(["data", "query", "--query",
                           f"SELECT Id FROM BatchCalcJobDefinition WHERE DeveloperName = {soql_quote(self.definition)}"])
        if result.returncode != 0:
            raise CommandException(f"the retrieve returned no file, and the query failed: {sf_error_detail(result)}")
        try:
            records = json.loads(result.stdout)["result"]["records"]
        except (ValueError, KeyError, TypeError):
            records = None
        if not isinstance(records, list):
            raise CommandException(f"the retrieve returned no file for {self.definition}, and the answer to the query "
                                   "for it could not be read.")
        if records:
            raise CommandException(f"{self.definition} is on the org, but the retrieve returned no file for it.")
        return None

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
