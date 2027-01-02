"""tasks/rlm_configure_product_discovery_settings.py sets the Default Catalog by deploy and reads it back.

No org and no browser: `sf` and Robot are stubbed. The stubbed org keeps its settings between calls, so
what a read finds is what the last deploy left.

Run:  python tests/cci_tasks/test_configure_product_discovery_settings.py
"""

import json
import logging
import os
import pathlib
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from types import SimpleNamespace
from unittest import mock

REPO = pathlib.Path(__file__).resolve().parent.parent.parent
# tests/ itself, for the shared harness (_harness.py).
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.realpath(__file__))))
sys.path.insert(0, str(REPO))

import tasks.robot_utils, tasks.soql_utils  # noqa: E402,F401  (load before cumulusci shadows the tasks namespace)
import tasks.rlm_configure_product_discovery_settings as pd  # noqa: E402
from scripts.build_harness.harness.failure import classify_signature, infer_failure_signature  # noqa: E402
from _harness import Harness  # noqa: E402  (tests/ is on sys.path when run directly)

harness = Harness("configure product discovery settings")
check = harness.equal
FLOW = "discoverProductsFlowNameOrgValue"
SOFTWARE, HARDWARE = "0ZS000000000001AAA", "0ZS000000000002AAA"
CATALOGS = [(SOFTWARE, "QuantumBit Software"), (HARDWARE, "QuantumBit Hardware")]


class Org:
    """Answers `sf` and Robot. ``fail``: the call (by its place, from 1) that fails, with ``message``."""

    def __init__(self, catalog="", catalogs=CATALOGS, fail=None, message="no such org", robot_rc=0,
                 on_deploy=None, on_robot=None, status="Succeeded", no_file=False, lands=False):
        self.settings = {FLOW: "RLM_DiscoverProducts", "enableGuidedSelling": "true"}
        if catalog:
            self.settings[pd.CATALOG_FIELD] = catalog
        self.catalogs, self.fail, self.message, self.robot_rc = catalogs, fail, message, robot_rc
        self.on_deploy, self.status, self.no_file, self.lands = on_deploy, status, no_file, lands
        self.on_robot, self.query = on_robot, ""
        self.calls, self.deployed, self.robot, self.package = [], [], None, ""

    def __call__(self, cmd, **kwargs):
        if cmd[0] != "sf":
            self.calls.append("robot")
            self.robot = cmd
            if self.on_robot:
                self.on_robot(self.settings)
            return subprocess.CompletedProcess(cmd, self.robot_rc, "", "No module named robot" if self.robot_rc else "")
        if cmd[cmd.index("--target-org") + 1:][:1] != ["user@example.com"]:
            raise AssertionError(f"not sent to the task's org: {cmd}")
        self.calls.append({"retrieve": "read", "query": "find", "deploy": "deploy"}[cmd[2]])
        if len(self.calls) == self.fail:
            if self.lands:
                self._deploy(cmd)
            return subprocess.CompletedProcess(cmd, 1, json.dumps({"status": 1, "message": self.message}), "")
        result = getattr(self, "_" + self.calls[-1])(cmd)
        return subprocess.CompletedProcess(cmd, 0, json.dumps({"status": 0, "result": result}), "")

    def _read(self, cmd):
        if not self.no_file:
            folder = pathlib.Path(cmd[cmd.index("--target-metadata-dir") + 1]) / "unpackaged" / "settings"
            folder.mkdir(parents=True)
            if self.calls[1:] and self.no_file is None:
                (folder / "ProductDiscovery.settings").write_text("<cut off", encoding="utf-8")
                return {}
            fields = "".join(f"<{name}>{value}</{name}>" for name, value in self.settings.items())
            (folder / "ProductDiscovery.settings").write_text(
                f'<ProductDiscoverySettings xmlns="{pd.METADATA_NS}">{fields}</ProductDiscoverySettings>', encoding="utf-8")
        return {}

    def _find(self, cmd):
        self.query = cmd[cmd.index("--query") + 1]
        name = self.query.split("Name = ")[1][1:-1].replace("\\'", "'")
        return {"records": [{"Id": i, "Name": n} for i, n in self.catalogs if n.lower() == name.lower()]}

    def _deploy(self, cmd):
        folder = pathlib.Path(cmd[cmd.index("--metadata-dir") + 1])
        self.package = (folder / "package.xml").read_text(encoding="utf-8")
        root = ET.parse(folder / "settings" / "ProductDiscovery.settings").getroot()
        self.deployed.append({field.tag.rpartition("}")[2]: field.text for field in root})
        self.settings.update(self.deployed[-1])
        if self.on_deploy:
            self.on_deploy(self.settings)
        return {"status": self.status}


def run(org, **options):
    """What the task raised, or None."""
    task = object.__new__(pd.ConfigureProductDiscoverySettings)
    task.org_config = SimpleNamespace(username="user@example.com", name="my-scratch")
    task.project_config = SimpleNamespace(repo_root=str(REPO), project__package__api_version="68.0")
    task.logger = logging.getLogger("quiet")
    with tempfile.TemporaryDirectory() as out, mock.patch.object(pd.subprocess, "run", org), \
            mock.patch.object(pd, "check_urllib3_for_robot"):
        task.options = {"outputdir": out, **options}
        try:
            task._run_task()
        except Exception as exc:  # the type is part of what is checked
            return exc
    return None


logging.getLogger("quiet").addHandler(logging.NullHandler())
logging.getLogger("quiet").propagate = False

for label, stored in (("no catalog set yet", ""), ("another catalog set", HARDWARE)):
    org = Org(stored)
    check(f"{label}: passes", run(org), None)
    check(f"{label}: reads, finds, deploys, reads back, and opens no browser", org.calls, ["read", "find", "deploy", "read"])
    check(f"{label}: deploys that one field", org.deployed, [{pd.CATALOG_FIELD: SOFTWARE}])
check("the package names the settings and the project's API version",
      ("<members>ProductDiscovery</members><name>Settings</name>" in org.package, "<version>68.0</version>" in org.package),
      (True, True))

org = Org(SOFTWARE)
check("already set: passes without a deploy", (run(org), org.calls), (None, ["read", "find"]))
org = Org(SOFTWARE)
check("another name is honored", (run(org, default_catalog="QuantumBit Hardware"), org.settings[pd.CATALOG_FIELD]),
      (None, HARDWARE))

org = Org(catalogs=[(HARDWARE, "Bob's Parts")])
check("a name with an apostrophe is escaped in the query", (run(org, default_catalog="Bob's Parts"), org.query),
      (None, "SELECT Id, Name FROM ProductCatalog WHERE Name = 'Bob\\'s Parts'"))

print("a catalog that is not one record changes nothing")
error = run(org := Org(HARDWARE, catalogs=[]))
check("no such catalog", ("No catalog is called 'QuantumBit Software'" in str(error), org.calls), (True, ["read", "find"]))
error = run(org := Org(catalogs=[(SOFTWARE, "quantumbit software")]))
check("a name that differs in case is another catalog", ("No catalog" in str(error), org.deployed), (True, []))
twins = [(SOFTWARE, "QuantumBit Software"), (HARDWARE, "QuantumBit Software")]
error = run(org := Org(catalogs=twins))
check("two of that name", ("2 catalogs" in str(error), org.deployed), (True, []))
check("two of that name, one of them stored", (run(org := Org(HARDWARE, catalogs=twins)), org.deployed), (None, []))

print("failures say why")
for place, step, kind in ((1, "Reading", pd.CommandException), (2, "Finding", pd.CommandException), (3, "Deploying", RuntimeError)):
    error = run(org := Org(fail=place))
    check(f"{step} fails", (type(error), step in str(error), "no such org" in str(error), len(org.calls)),
          (kind, True, True, place))
error = run(org := Org(no_file=True))
check("a read without the settings file fails", (type(error), org.calls), (pd.CommandException, ["read"]))
error = run(Org(status="InProgress"))
check("a deploy that did not finish fails", (type(error), "InProgress" in str(error)), (RuntimeError, True))

print("the read-back catches what the deploy's answer does not, and the build harness must not retry it")
for label, options, says in (
        ("not stored", {"on_deploy": lambda s: s.pop(pd.CATALOG_FIELD)}, f"{pd.CATALOG_FIELD} is empty, expected {SOFTWARE}"),
        ("flow lost", {"on_deploy": lambda s: s.pop(FLOW)}, f"{FLOW} is empty, expected RLM_DiscoverProducts"),
        ("field added", {"on_deploy": lambda s: s.update(extra="on")}, "extra is on, expected empty"),
        ("deploy timed out, and may still land", {"fail": 3, "message": "The command has timed out"}, "timed out"),
        ("second read failed", {"fail": 4, "message": "Request timed out, results_20261226_142955"}, "timed out")):
    error = run(Org(**options))
    check(f"{label}: fails, says so, and says what a rerun does not do",
          (type(error), says in str(error), "pass without comparing the other fields" in str(error)), (RuntimeError, True, True))
    signature = infer_failure_signature([*str(error).splitlines(), "Run this command: cci error --help"])
    check(f"{label}: the signature is not transient", (signature, classify_signature(signature)),
          (pd.SETTINGS_NOT_KEPT, "unknown"))

error = run(Org(no_file=None))
check("a second read that cannot be parsed ends in the same line", str(error).splitlines()[-1], pd.SETTINGS_NOT_KEPT)
records = []
handler = logging.Handler()
handler.emit = lambda record: records.append(record.getMessage())
quiet = logging.getLogger("quiet")
quiet.addHandler(handler)
quiet.setLevel(logging.INFO)
org = Org(fail=3, message="The command has timed out", lands=True, on_deploy=lambda s: s.pop(FLOW))
error = run(org)
check("a deploy reported as timed out that landed: fails", str(error).splitlines()[-1], pd.SETTINGS_NOT_KEPT)
check("and the log holds the values from before it", any("before the deploy" in r and "RLM_DiscoverProducts" in r for r in records), True)
org.fail = None
check("a rerun by hand passes without comparing, which is why the error says to compare first", run(org), None)
quiet.removeHandler(handler)
check("the line survives an 80 column log", len(pd.SETTINGS_NOT_KEPT) < 80, True)

print("the browser runs only for a toggle")
org = Org()
check("a toggle runs the suite after the catalog is set", (run(org, index_and_search="True"), org.calls),
      (None, ["read", "find", "deploy", "read", "read", "robot", "read"]))
check("only that toggle is on", [a for a in org.robot if a.endswith(":true")], ["INDEX_AND_SEARCH:true"])
error = run(org := Org(SOFTWARE, robot_rc=1), pcm_cache=True)
check("a failed suite is reported, after the settings were compared", (type(error), "exit code 1" in str(error), org.calls),
      (RuntimeError, True, ["read", "find", "read", "robot", "read"]))
error = run(org := Org(SOFTWARE, robot_rc=1, on_robot=lambda s: s.pop(FLOW)), pcm_cache=True)
check("a failed suite that lost a field says both, and the harness does not retry it",
      ("exit code 1" in str(error), f"{FLOW} is empty" in str(error), str(error).splitlines()[-1]), (True, True, pd.SETTINGS_NOT_KEPT))
quiet.addHandler(handler)
records.clear()
error = run(Org(SOFTWARE, robot_rc=1, fail=5), pcm_cache=True)
check("a failed suite and a failed read after it: the error says both, and the log has Robot's output",
      ("exit code 1" in str(error), "could not be read back" in str(error), str(error).splitlines()[-1],
       any("No module named robot" in r for r in records)), (True, True, pd.SETTINGS_NOT_KEPT, True))
records.clear()
run(Org(SOFTWARE), pcm_cache=True)
check("a toggle run logs the settings from before it", any("before the toggles" in r and "RLM_DiscoverProducts" in r for r in records), True)
quiet.removeHandler(handler)
error = run(org := Org(SOFTWARE, on_robot=lambda s: s.pop(FLOW)), pcm_cache=True)
check("a toggle run that lost a field fails, and the harness does not retry it",
      (f"{FLOW} is empty, expected RLM_DiscoverProducts" in str(error), str(error).splitlines()[-1]), (True, pd.SETTINGS_NOT_KEPT))
error = run(org := Org(SOFTWARE, fail=5, message="Request timed out"), pcm_cache=True)
check("nor one whose settings could not be read afterwards", (org.calls[-2:], str(error).splitlines()[-1]),
      (["robot", "read"], pd.SETTINGS_NOT_KEPT))
error = run(org := Org(), pcm_cache="maybe")
check("a bad toggle value stops before anything", (type(error), org.calls), (pd.TaskOptionsError, []))
print("the log names no org and holds no Robot command, whose variables name it")
records.clear()
quiet.addHandler(handler)
org = Org(SOFTWARE)
check("a toggle run passes", run(org, pcm_cache=True), None)
quiet.removeHandler(handler)
logged = "\n".join(records)
check("the suite still gets the org", "ORG_ALIAS:user@example.com" in org.robot, True)
check("no org value and no command in the log",
      [bad for bad in ("user@example.com", "my-scratch", "ORG_ALIAS", "--variable", " ".join(org.robot)) if bad in logged], [])
check("the toggle step and its suite are still logged", f"for the target org: {REPO / pd.DEFAULT_SUITE}" in logged, True)
suite = (REPO / pd.DEFAULT_SUITE).read_text(encoding="utf-8")
check("the suite has a variable for each toggle", [v for v in pd.OPTIONAL_TOGGLES.values() if f"${{{v}}} " not in suite], [])

sys.exit(harness.finish())
