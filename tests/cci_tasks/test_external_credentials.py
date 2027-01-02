#!/usr/bin/env python3
"""
Offline checks for tasks/rlm_external_credentials.py and the deploy_post_integrations wiring.

    python tests/cci_tasks/test_external_credentials.py

No org required, and no CumulusCI install: the module degrades on ImportError.

Why this exists (todo 481): the public repo committed a real AWS account id as the
SalesforceContractsExtCredentials AwsAccountId. The file now holds a placeholder and
deploy_post_integrations sets the value in the deploy zip from the aws_account_id option or
RLM_AWS_ACCOUNT_ID, or drops the parameter when neither is set. These checks pin that no
12-digit parameterValue is committed, that both deploy shapes come out well-formed, that
a real id pasted or retrieved back into the file fails the deploy, and that the repo file
is never written.
"""
import importlib.util
import io
import json
import os
import re
import sys
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path
from types import SimpleNamespace

REPO = Path(__file__).resolve().parent.parent.parent
# tests/ itself, for the shared harness (_harness.py).
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.realpath(__file__))))
sys.path.insert(0, str(REPO))

import yaml

_spec = importlib.util.spec_from_file_location(
    "_rlm_test_external_credentials", REPO / "tasks" / "rlm_external_credentials.py"
)
mod = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(mod)

CREDENTIAL = REPO / "unpackaged/post_integrations/externalCredentials/SalesforceContractsExtCredentials.externalCredential-meta.xml"
NS = "{http://soap.sforce.com/2006/04/metadata}"
CTX = SimpleNamespace(logger=SimpleNamespace(info=lambda *_: None))
FAKE = "000000000000"  # obviously fake; never a real account


from _harness import Harness  # noqa: E402  (tests/ is on sys.path when run directly)

harness = Harness("external credentials")
check = harness.check


def raises(fn):
    try:
        fn()
    except Exception as e:  # noqa: BLE001 - the module's stand-ins are RuntimeError/ValueError
        return str(e)
    return None


def params(xml_text):
    root = ET.fromstring(xml_text)
    return {p.find(NS + "parameterName").text: (p.find(NS + "parameterValue").text if p.find(NS + "parameterValue") is not None else None)
            for p in root.findall(NS + "externalCredentialParameters")}


def package(files):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for name, text in files.items():
            z.writestr(name, text)
    return zipfile.ZipFile(buf)


print("committed metadata")
source = CREDENTIAL.read_bytes()
text = source.decode("utf-8")
committed = params(text)
check("the committed AwsAccountId is the placeholder", committed.get("AwsAccountId") == mod.PLACEHOLDER, committed.get("AwsAccountId"))
check("the placeholder is not an account id", not re.fullmatch(r"[0-9]{12}", mod.PLACEHOLDER))
# Every file, not only *.xml: a Metadata API-format file (externalCredentials/X.externalCredential)
# has no .xml suffix. Read as bytes so binaries (static resources) are scanned without decoding.
ID_VALUE = re.compile(rb"<parameterValue>\s*[0-9]{12}\s*</parameterValue>")


def committed_ids(roots):
    return [str(f.relative_to(REPO)) for root in roots for f in (REPO / root).rglob("*")
            if f.is_file() and ID_VALUE.search(f.read_bytes())]


found = committed_ids(("unpackaged", "force-app", "templates"))
check("no 12-digit parameterValue is committed under unpackaged, force-app or templates (any file type)", not found, found)
check("the id scan matches the Metadata API shape too", ID_VALUE.search(b"<parameterValue> 000000000000 </parameterValue>")
      and not ID_VALUE.search(b"<parameterValue>0000000000001</parameterValue>")
      and not ID_VALUE.search(b"<parameterValue>us-west-2</parameterValue>"))

print("resolve_account_id")
check("the option wins over the environment", mod.resolve_account_id("111111111111", {mod.ENV_VAR: FAKE})[0] == "111111111111")
check("the environment is used when the option is unset",
      mod.resolve_account_id(None, {mod.ENV_VAR: FAKE}) == (FAKE, mod.ENV_VAR))
check("an empty option falls back to the environment", mod.resolve_account_id("  ", {mod.ENV_VAR: FAKE})[0] == FAKE)
check("neither set resolves to nothing", mod.resolve_account_id(None, {}) == (None, None)
      and mod.resolve_account_id("", {mod.ENV_VAR: ""}) == (None, None))
check("surrounding whitespace is dropped", mod.resolve_account_id(f" {FAKE}\n", {})[0] == FAKE)
check("a value that isn't 12 digits fails", raises(lambda: mod.resolve_account_id("12345", {})) is not None
      and raises(lambda: mod.resolve_account_id(None, {mod.ENV_VAR: "abcdefghijkl"})) is not None
      and raises(lambda: mod.resolve_account_id("1234567890123", {})) is not None)
check("an unquoted YAML number that lost its leading zero fails", raises(lambda: mod.resolve_account_id(12345678901, {})) is not None)
check("a YAML boolean fails rather than being ignored", raises(lambda: mod.resolve_account_id(True, {mod.ENV_VAR: FAKE})) is not None)
check("the error never echoes the value", "12345" not in (raises(lambda: mod.resolve_account_id("12345", {})) or "12345"))

print("apply_account_id")
name = "externalCredentials/X.externalCredential"
with_value = mod.apply_account_id(text, FAKE, name)
p = params(with_value)
check("a value replaces the placeholder", p.get("AwsAccountId") == FAKE and mod.PLACEHOLDER not in with_value, p)
check("a value leaves every other parameter as committed",
      {k: v for k, v in p.items() if k != "AwsAccountId"} == {k: v for k, v in committed.items() if k != "AwsAccountId"})
without = mod.apply_account_id(text, None, name)
p = params(without)
check("no value drops the AwsAccountId parameter", "AwsAccountId" not in p and mod.PLACEHOLDER not in without, p)
check("no value keeps the other parameters, the principal included",
      p == {k: v for k, v in committed.items() if k != "AwsAccountId"}, p)
check("dropping it leaves no blank line behind", "\n\n" not in without)
real = text.replace(mod.PLACEHOLDER, "222222222222")
check("a real id in the repo file fails instead of deploying",
      "must hold the placeholder" in (raises(lambda: mod.apply_account_id(real, FAKE, name)) or "")
      and "must hold the placeholder" in (raises(lambda: mod.apply_account_id(real, None, name)) or ""))
gone = mod.apply_account_id(text, None, name)
check("a file without the parameter fails", "found 0" in (raises(lambda: mod.apply_account_id(gone, FAKE, name)) or ""))
block = mod.account_block(text, name).group(0)
twice = text.replace(block, block + block)
check("a file with two AwsAccountId parameters fails", "found 2" in (raises(lambda: mod.apply_account_id(twice, FAKE, name)) or ""))

print("transform")
path = mod.package_path(mod.DEFAULT_CREDENTIAL)
check("the package path is the converted file name", path == "externalCredentials/" + CREDENTIAL.name.replace("-meta.xml", ""), path)
files = {path: text, "package.xml": "<Package/>"}
out = mod.AwsAccountIdTransform(mod.DEFAULT_CREDENTIAL, FAKE).process(package(files), CTX)
check("the transform sets the value in the zip", params(out.read(path).decode()).get("AwsAccountId") == FAKE)
check("the transform leaves other files alone", out.read("package.xml").decode() == "<Package/>")
out = mod.AwsAccountIdTransform(mod.DEFAULT_CREDENTIAL, None).process(package(files), CTX)
check("with no value the zip carries no AwsAccountId", "AwsAccountId" not in params(out.read(path).decode()))
check("fails when the credential isn't in the package",
      "not in the deploy package" in (raises(lambda: mod.AwsAccountIdTransform("Other", FAKE).process(package(files), CTX)) or ""))
check("the repo file is never written", CREDENTIAL.read_bytes() == source)

print("task")


class _StubBase:
    transforms = []

    def _init_options(self, kwargs):
        self.options = dict(kwargs)

    def _run_task(self):
        return "deployed"


_BASE = mod.DeployWithAwsAccountId.__mro__[1]
if _BASE is object:
    _Probe, _saved = type("_Probe", (mod.DeployWithAwsAccountId, _StubBase), {}), None
else:
    _Probe, _saved = mod.DeployWithAwsAccountId, (_BASE.__dict__.get("_init_options"), _BASE.__dict__.get("_run_task"))
    _BASE._init_options, _BASE._run_task = _StubBase._init_options, _StubBase._run_task


class Log:
    def __init__(self):
        self.lines = []

    def info(self, m):
        self.lines.append(m)

    warning = info


def run(options, env):
    t = object.__new__(_Probe)
    t.logger = Log()
    saved_env = mod.os.environ.get(mod.ENV_VAR)
    mod.os.environ.pop(mod.ENV_VAR, None)
    if env is not None:
        mod.os.environ[mod.ENV_VAR] = env
    try:
        t._init_options(options)
        result = t._run_task()
    finally:
        mod.os.environ.pop(mod.ENV_VAR, None)
        if saved_env is not None:
            mod.os.environ[mod.ENV_VAR] = saved_env
    return t, result


try:
    shared = _Probe.transforms
    before = list(shared)
    t, result = run({"path": "unpackaged/post_integrations"}, None)
    added = [x for x in t.transforms if isinstance(x, mod.AwsAccountIdTransform)]
    check("with nothing configured the task deploys and drops the parameter",
          result == "deployed" and len(added) == 1 and added[0].account_id is None, (result, added))
    check("the class-level transforms list is not mutated", list(shared) == before and t.transforms is not shared)
    check("the log says the parameter is left out", any("without its AwsAccountId" in line for line in t.logger.lines), t.logger.lines)
    t, result = run({"path": "p"}, FAKE)
    added = [x for x in t.transforms if isinstance(x, mod.AwsAccountIdTransform)]
    check("the environment variable reaches the transform", added[0].account_id == FAKE)
    check("the value is never logged", not any(FAKE in line for line in t.logger.lines), t.logger.lines)
    t, result = run({"path": "p", "aws_account_id": "111111111111"}, FAKE)
    check("the option reaches the transform ahead of the environment",
          [x for x in t.transforms if isinstance(x, mod.AwsAccountIdTransform)][0].account_id == "111111111111")
    t, _ = run({"path": "p", "external_credential": "Other"}, None)
    check("external_credential picks the file", [x for x in t.transforms if isinstance(x, mod.AwsAccountIdTransform)][0].path
          == "externalCredentials/Other.externalCredential")
    check("a bad value fails before anything deploys", raises(lambda: run({"path": "p", "aws_account_id": "x"}, None)) is not None)
finally:
    if _saved is not None:
        for attr, value in zip(("_init_options", "_run_task"), _saved):
            if value is None:
                delattr(_BASE, attr)
            else:
                setattr(_BASE, attr, value)

print("logging")
spec = mod.DeployWithAwsAccountId.task_options["aws_account_id"]
check("the aws_account_id option is marked sensitive, so the flow runner masks it", spec.get("sensitive") is True, spec)
try:
    from cumulusci.core.flowrunner import TaskRunner
except ImportError:
    TaskRunner = None
if TaskRunner is None:
    print("  SKIP  TaskRunner._log_options masks the value (CumulusCI not installed; the spec check above still ran)")
else:
    logged = Log()
    stub = SimpleNamespace(task_options=mod.DeployWithAwsAccountId.task_options, logger=logged,
                           options={"path": "unpackaged/post_integrations", "aws_account_id": FAKE})
    TaskRunner._log_options(object.__new__(TaskRunner), stub)
    check("TaskRunner._log_options prints ******** for aws_account_id and never the value",
          any(line.strip() == "aws_account_id: ********" for line in logged.lines)
          and not any(FAKE in line for line in logged.lines), logged.lines)

print("wiring")
CCI_TEXT = (REPO / "cumulusci.yml").read_text()
cfg = yaml.safe_load(CCI_TEXT)
task = cfg["tasks"]["deploy_post_integrations"]
check("deploy_post_integrations uses DeployWithAwsAccountId",
      task["class_path"] == "tasks.rlm_external_credentials.DeployWithAwsAccountId", task["class_path"])
check("deploy_post_integrations deploys post_integrations", task["options"]["path"] == "unpackaged/post_integrations")
BUNDLE = "unpackaged/post_integrations"
OWNER = "deploy_post_integrations"
# The credential moved out of post_quantumbit (todo 616), whose task is now a plain Deploy with
# no placeholder handling: a credential file put back there would ship its committed value.
elsewhere = sorted(str(f.relative_to(REPO)) for top in ("unpackaged", "force-app", "templates")
                   for f in (REPO / top).rglob("*.externalCredential*") if f.is_file()
                   if mod.PLACEHOLDER in f.read_text() and not str(f.relative_to(REPO)).startswith(BUNDLE + "/"))
check("no file outside post_integrations carries the account-id placeholder", not elsewhere, elsewhere)


# The mock integrations send nothing outside the org: no address the bundle ships can resolve, and the
# mock DRO provider holds no code that sends (its Apex tests do not run in CI).
urls = {f.name: re.findall(r"<parameterType>Url</parameterType>\s*<parameterValue>([^<]*)</parameterValue>", f.read_text())
        for f in sorted((REPO / BUNDLE / "namedCredentials").glob("*.namedCredential-meta.xml"))}
check("every named credential in the bundle names one host under the reserved .invalid domain",
      urls and all(len(u) == 1 and re.fullmatch(r"https://[a-z0-9.-]+\.invalid", u[0]) for u in urls.values()), urls)
SENDS = re.compile(r"callout:|\bnew\s+(?:System\s*\.\s*)?Http(?:Request)?\b|\bhttpProvider\s*\.", re.I)
mock = (REPO / "force-app/main/default/classes/DFOApexMockService.cls").read_text()
check("the mock DRO provider holds no code that sends", not SENDS.search(mock), SENDS.findall(mock))
check("that scan sees each way of sending", all(SENDS.search(s) for s in (
    "'callout:X'", "new Http().send(r)", "new System.HttpRequest()", "httpProvider.httpCallout(r)")))


def in_bundle(path):
    """Whether a value names the bundle or anything under it (a subfolder deploy skips the transform too)."""
    if not isinstance(path, str):
        return False
    path = path.strip()
    while path.startswith("./"):
        path = path[2:]
    path = path.rstrip("/")
    return path == BUNDLE or path.startswith(BUNDLE + "/")


def strings(value):
    """Every string in an option value: the value itself, list items, nested dict values."""
    if isinstance(value, str):
        yield value
    elif isinstance(value, list):
        for item in value:
            yield from strings(item)
    elif isinstance(value, dict):
        for item in value.values():
            yield from strings(item)


def option_sets(config):
    """(where, task name, options) for every task definition, task step, and task inside a subflow step.

    A flow step's options are the task's options; a subflow step's are {task_name: {option: value}}.
    """
    for name, spec in (config.get("tasks") or {}).items():
        yield f"task {name}", name, (spec or {}).get("options") or {}
    for fname, flow in (config.get("flows") or {}).items():
        for key, step in ((flow or {}).get("steps") or {}).items():
            if not isinstance(step, dict):
                continue  # a null step (`3:` with nothing under it) deploys nothing
            opts = step.get("options") or {}
            if step.get("task"):
                yield f"flow {fname}.{key}", step["task"], opts
            elif step.get("flow"):
                for tname, topts in opts.items():
                    yield f"flow {fname}.{key} (subflow {step['flow']}) {tname}", tname, topts if isinstance(topts, dict) else {}


def bundle_users(config):
    """Places other than deploy_post_integrations whose options name the bundle or a subpath, in any option."""
    return [where for where, tname, opts in option_sets(config)
            if tname != OWNER and any(in_bundle(s) for s in strings(opts))]


def account_id_options(config):
    """Places that set aws_account_id in cumulusci.yml (it must only ever come from the environment or -o)."""
    return [where for where, _, opts in option_sets(config) if "aws_account_id" in opts]


check("in_bundle matches the bundle and its subpaths only",
      in_bundle(BUNDLE) and in_bundle("./" + BUNDLE + "/") and in_bundle(BUNDLE + "/externalCredentials")
      and not in_bundle(BUNDLE + "_other") and not in_bundle("unpackaged/post_tso") and not in_bundle(None))
synthetic = {
    "tasks": {OWNER: {"options": {"path": BUNDLE}},
              "by_base_path": {"options": {"base_path": BUNDLE}},
              "by_list": {"options": {"paths": ["unpackaged/post_tso", BUNDLE + "/flows"]}},
              "elsewhere": {"options": {"path": "unpackaged/post_tso"}}},
    "flows": {"f": {"steps": {
        1: {"task": OWNER, "options": {"path": BUNDLE + "/externalCredentials", "aws_account_id": "x"}},
        2: {"task": "deploy_post_tso", "options": {"path": BUNDLE}},
        3: {"flow": "sub", "options": {OWNER: {"path": BUNDLE}, "deploy_post_tso": {"path": "./" + BUNDLE}}},
        4: {"flow": "sub", "options": {"other": {"aws_account_id": "x"}}},
        5: {"task": "noop"},
        6: None}}},
}
check("the scanner finds a task option other than path, a list item, a task step and a subflow step, "
      "and passes deploy_post_integrations itself",
      bundle_users(synthetic) == ["task by_base_path", "task by_list", "flow f.2",
                                  "flow f.3 (subflow sub) deploy_post_tso"], bundle_users(synthetic))
check("the account-id scanner finds a task step and a subflow step",
      account_id_options(synthetic) == ["flow f.1", "flow f.4 (subflow sub) other"], account_id_options(synthetic))
others = bundle_users(cfg)
check("nothing but deploy_post_integrations deploys post_integrations (or a subpath), in any option of any task, "
      "flow step or subflow step", not others, others)
set_ids = account_id_options(cfg)
check("cumulusci.yml sets aws_account_id nowhere (tasks, flow steps, subflow steps)", not set_ids, set_ids)
# Line numbers only: the message must never echo the value.
twelve = [n for n, line in enumerate(CCI_TEXT.splitlines(), 1) if re.search(r"(?<![0-9])[0-9]{12}(?![0-9])", line)]
check("cumulusci.yml contains no 12-digit number", not twelve, f"line(s) {twelve}")

print("docker forwarding")
RLM = (REPO / "docker/rlm").read_text()


def forwards(flags):
    """The whole, uncommented guarded line that forwards the variable by name onto ``flags``."""
    return re.compile(r'^\s*\[ -n "\$\{RLM_AWS_ACCOUNT_ID:-\}" \] && ' + flags
                      + r'\+=\(-e RLM_AWS_ACCOUNT_ID\)\s*$', re.M)


check("docker/rlm forwards RLM_AWS_ACCOUNT_ID by name, guarded, in both the one-off and up flags",
      len(forwards("RUN_FLAGS").findall(RLM)) == 1 and len(forwards("up_flags").findall(RLM)) == 1)
check("docker/rlm never puts the value on the docker command line", "RLM_AWS_ACCOUNT_ID=" not in RLM)
compose = yaml.safe_load((REPO / "docker/compose.yaml").read_text())
envs = [e for svc in compose.get("services", {}).values() for e in (svc.get("environment") or [])]
check("docker/compose.yaml lists the bare name, so the value comes from the shell",
      "RLM_AWS_ACCOUNT_ID" in envs and not any(str(e).startswith("RLM_AWS_ACCOUNT_ID=") for e in envs), envs)
# devcontainer.json is JSON with // comment lines; drop them and parse, so a commented-out entry
# doesn't count.
DEVCONTAINER = json.loads("\n".join(line for line in (REPO / ".devcontainer/devcontainer.json").read_text().splitlines()
                                     if not line.lstrip().startswith("//")))
check("the dev container forwards it from the editor's environment",
      DEVCONTAINER.get("remoteEnv", {}).get("RLM_AWS_ACCOUNT_ID") == "${localEnv:RLM_AWS_ACCOUNT_ID}",
      DEVCONTAINER.get("remoteEnv"))

sys.exit(harness.finish())
