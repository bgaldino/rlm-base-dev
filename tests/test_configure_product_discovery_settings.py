"""tasks/rlm_configure_product_discovery_settings.py fails when the discover-products flow changes.

No org and no browser: `sf` and Robot are stubbed.

Run:  python tests/test_configure_product_discovery_settings.py
"""

import json
import logging
import pathlib
import subprocess
import sys
import tempfile
from types import SimpleNamespace
from unittest import mock

REPO = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))

import tasks.robot_utils, tasks.soql_utils  # noqa: E402,F401  (load before cumulusci shadows the tasks namespace)
import tasks.rlm_configure_product_discovery_settings as pd  # noqa: E402
from scripts.build_harness.harness.failure import classify_signature, infer_failure_signature  # noqa: E402
from _harness import Harness  # noqa: E402  (tests/ is on sys.path when run directly)

harness = Harness("configure product discovery settings")
check = harness.equal
FLOW = "RLM_DiscoverProducts"


def settings(flow):
    field = f"<{pd.FLOW_FIELD}>{flow}</{pd.FLOW_FIELD}>" if flow else ""
    return ('<?xml version="1.0" encoding="UTF-8"?>\n<ProductDiscoverySettings '
            f'xmlns="http://soap.sforce.com/2006/04/metadata">{field}</ProductDiscoverySettings>')


def run(reads, robot_rc=0, message="no such org"):
    """(what the task raised or None, the order of calls). `reads`: the flow each retrieve finds,
    None for a failed retrieve, Ellipsis for one that returns no settings file."""
    reads, calls = iter(reads), []

    def fake(cmd, **kwargs):
        if cmd[0] != "sf":
            calls.append("robot")
            return subprocess.CompletedProcess(cmd, robot_rc, "", "")
        calls.append("read")
        flow = next(reads)
        if flow is None:
            return subprocess.CompletedProcess(cmd, 1, json.dumps({"status": 1, "message": message}), "")
        if flow is not ...:
            folder = pathlib.Path(cmd[cmd.index("--target-metadata-dir") + 1]) / "unpackaged" / "settings"
            folder.mkdir(parents=True)
            (folder / "ProductDiscovery.settings").write_text(settings(flow), encoding="utf-8")
        return subprocess.CompletedProcess(cmd, 0, "{}", "")

    task = object.__new__(pd.ConfigureProductDiscoverySettings)
    task.org_config = SimpleNamespace(username="user@example.com")
    task.project_config = SimpleNamespace(repo_root=str(REPO))
    task.logger = logging.getLogger("quiet")
    with tempfile.TemporaryDirectory() as out, mock.patch.object(pd.subprocess, "run", fake), \
            mock.patch.object(pd, "check_urllib3_for_robot"):
        task.options = {"outputdir": out}
        try:
            task._run_task()
        except Exception as exc:  # the type is part of what is checked
            return exc, calls
    return None, calls


logging.getLogger("quiet").addHandler(logging.NullHandler())
logging.getLogger("quiet").propagate = False

for label, flow in (("a flow that stays", FLOW), ("no flow, before or after", "")):
    error, calls = run([flow, flow])
    check(f"{label}: passes", error, None)
    check(f"{label}: read, suite, read", calls, ["read", "robot", "read"])

for before, after in ((FLOW, ""), ("", FLOW), (FLOW, "Other_Flow")):
    error, _ = run([before, after])
    check(f"{before or 'empty'} to {after or 'empty'}: fails", type(error), RuntimeError)
    check(f"{before or 'empty'} to {after or 'empty'}: names both values",
          f"was {before or 'empty'} and is now {after or 'empty'}" in str(error), True)

error, calls = run([None])
check("a failed first read says why and starts no browser", ("no such org" in str(error), calls), (True, ["read"]))
error, calls = run([...])
check("a read without the settings file fails", (type(error), calls), (pd.CommandException, ["read"]))
error, _ = run([FLOW, None])
check("a failed second read fails and says why", (type(error), "no such org" in str(error)), (RuntimeError, True))
error, _ = run([FLOW, FLOW], robot_rc=1)
check("a failed suite is still reported, and only that", ("exit code 1" in str(error), "flow" in str(error)), (True, False))
error, _ = run([FLOW, ""], robot_rc=1)
check("a failed suite that lost the flow reports both",
      ("exit code 1" in str(error), f"was {FLOW} and is now empty" in str(error)), (True, True))
error, _ = run([FLOW, None], robot_rc=1)
check("a failed suite and a failed second read report both",
      ("exit code 1" in str(error), "no such org" in str(error)), (True, True))

print("the build harness must not retry a lost flow by itself")
for label, reads, rc in (("changed", [FLOW, ""], 0), ("changed, suite failed", [FLOW, ""], 1),
                         ("second read timed out", [FLOW, None], 0), ("both", [FLOW, None], 1)):
    error, _ = run(reads, rc, message="Request timed out, results_20261226_142955")
    signature = infer_failure_signature([*str(error).splitlines(), "Run this command: cci error --help"])
    check(f"{label}: the signature names the flow and is not transient",
          (signature, classify_signature(signature)), (pd.FLOW_NOT_KEPT, "unknown"))
check("the line survives an 80 column log", len(pd.FLOW_NOT_KEPT) < 80, True)

sys.exit(harness.finish())
