#!/usr/bin/env python3
"""Offline tests for scripts/ux/ (UX assembly + drift tooling). sf is stubbed."""

import copy
import difflib
import itertools
import json
import logging
import re
import shutil
import subprocess
import sys
import types
import xml.etree.ElementTree as ET
from collections import Counter
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT))

from scripts.ux import _sf, ux_tool  # noqa: E402
from scripts.ux._context import UxContext, UxError, UxOptionError  # noqa: E402
from scripts.ux._assemble import write_org_state  # noqa: E402
from scripts.ux._deploy import deploy  # noqa: E402
from scripts.ux._flags import (  # noqa: E402
    UX_KNOWN_FLAGS,
    parse_flag_overrides,
    resolve_features,
)
from scripts.ux._retrieve import retrieve  # noqa: E402

QUOTE_PAGE = "RLM_Quote_Record_Page.flexipage-meta.xml"


# ── helpers ──────────────────────────────────────────────────────────────────

def _ctx(features=None):
    import logging

    resolved, api_version = resolve_features(REPO_ROOT)
    resolved.update(features or {})
    return UxContext(
        repo_root=REPO_ROOT, features=resolved, api_version=api_version,
        logger=logging.getLogger("test_ux"),
    )


class FakeSf:
    """Stands in for subprocess.run inside scripts.ux._sf; records every call."""

    def __init__(self, payload, on_call=None, stdout=None):
        self.payload = payload
        self.on_call = on_call
        self.stdout = stdout
        self.calls = []

    def __call__(self, cmd, **kwargs):
        self.calls.append((cmd, kwargs))
        if self.on_call:
            self.on_call(cmd)
        out = self.stdout if self.stdout is not None else json.dumps(self.payload)
        return subprocess.CompletedProcess(cmd, 0, stdout=out, stderr="")


def _arg(cmd, flag):
    return cmd[cmd.index(flag) + 1]


@pytest.fixture(scope="module")
def assembled(tmp_path_factory):
    """Assemble the real templates once; tests copy it before mutating."""
    out = tmp_path_factory.mktemp("ux_assembled")
    assert ux_tool.main(["assemble", "--output-path", str(out)]) == 0
    return out


@pytest.fixture
def org_state(assembled, tmp_path):
    """Assembled output standing in for a full retrieve of every page."""
    dest = tmp_path / "org"
    shutil.copytree(assembled, dest)
    write_org_state(dest, (f.name for f in (dest / "flexipages").iterdir()))
    return dest


# ── flags ────────────────────────────────────────────────────────────────────

def test_parse_flag_overrides_accepts_known_flags():
    name = UX_KNOWN_FLAGS[0]
    assert parse_flag_overrides([f"{name}=false"]) == {name: False}
    assert parse_flag_overrides([f"{name}=TRUE"]) == {name: True}


@pytest.mark.parametrize("bad", ["not_a_flag=true", "billing_ui", "=true", "billing_ui=treu", "billing_ui="])
def test_parse_flag_overrides_rejects_bad_input(bad):
    with pytest.raises(UxOptionError):
        parse_flag_overrides([bad])


@pytest.mark.parametrize("value, expected", [
    (True, True), (False, False), (1, True), (0, False), (None, False), ("", False), ("   ", False),
    ("true", True), ("TRUE", True), (" true ", True), ("on", True), ("y", True), ("yes", True), ("1", True),
    ("false", False), ("off", False), ("n", False), ("no", False), ("0", False),
])
def test_to_bool_uses_cumulusci_vocabulary(value, expected):
    # todo 488: "on" and "y" are CumulusCI's too; blank and padded follow tasks.soql_utils.option_flag.
    from scripts.ux._flags import to_bool
    assert to_bool(value, "billing") is expected


@pytest.mark.parametrize("value", ["maybe", "treu", "2", ["true"], {"a": 1}])
def test_to_bool_refuses_what_cumulusci_refuses_naming_the_flag(value):
    # It read "maybe" (and a list) as False, which silently assembled the flag-off pages.
    from scripts.ux._flags import to_bool
    with pytest.raises(UxOptionError, match="UX feature flag billing must be true or false"):
        to_bool(value, "billing")


def test_to_bool_agrees_with_installed_cumulusci():
    process_bool_arg = pytest.importorskip("cumulusci.core.utils").process_bool_arg
    from scripts.ux._flags import _FALSE_VALUES, _TRUE_VALUES, to_bool

    def outcome(fn, value):
        try:
            return fn(value)
        except (TypeError, UxOptionError):
            return "refused"
    values = list(_TRUE_VALUES + _FALSE_VALUES) + [v.upper() for v in _TRUE_VALUES + _FALSE_VALUES] + [
        "maybe", "2", "t", "f", True, False, 0, 1, 2]
    assert [(v, outcome(process_bool_arg, v), outcome(to_bool, v)) for v in values
            if outcome(process_bool_arg, v) != outcome(to_bool, v)] == []


def test_features_from_custom_refuses_a_bad_flag_by_name():
    from scripts.ux._flags import features_from_custom
    assert features_from_custom({"billing": " on ", "tax": "off"})["billing"] is True
    with pytest.raises(UxOptionError, match="UX feature flag tax must be true or false"):
        features_from_custom({"tax": "maybe"})


@pytest.mark.parametrize("value", ["maybe", ["true"]])
def test_assemble_task_refuses_a_project_flag_outside_the_vocabulary(monkeypatch, tmp_path, value):
    # todo 488: AssembleAndDeployUX turns to_bool's UxOptionError into a TaskOptionsError naming
    # the flag, before anything is assembled or deployed.
    import tasks.rlm_ux_assembly as task_mod

    ran = []
    monkeypatch.setattr(task_mod, "UxAssembler", lambda ctx: ran.append("assemble"))
    monkeypatch.setattr(task_mod, "deploy", lambda *a, **k: ran.append("deploy"))
    task = task_mod.AssembleAndDeployUX.__new__(task_mod.AssembleAndDeployUX)
    task.project_config = types.SimpleNamespace(
        repo_root=str(tmp_path), project__custom={"billing": value}, project__package__api_version="68.0")
    task.org_config = types.SimpleNamespace(username="me@example.com")
    task.logger = logging.getLogger("test")
    task.options = {}
    with pytest.raises(task_mod.TaskOptionsError, match="UX feature flag billing must be true or false"):
        task._run_task()
    assert ran == []


def test_resolve_features_precedence(tmp_path):
    name = UX_KNOWN_FLAGS[0]
    defaults, _ = resolve_features(REPO_ROOT)
    manifest = tmp_path / "assembly_manifest.json"
    manifest.write_text(json.dumps({"feature_flags": {**defaults, name: not defaults[name], "bogus": True}}))

    from_manifest, _ = resolve_features(REPO_ROOT, manifest_path=manifest)
    assert from_manifest[name] is (not defaults[name])
    assert "bogus" not in from_manifest

    overridden, _ = resolve_features(REPO_ROOT, {name: defaults[name]}, manifest_path=manifest)
    assert overridden[name] is defaults[name]


def test_flags_command_prints_overrides(capsys):
    name = UX_KNOWN_FLAGS[0]
    assert ux_tool.main(["flags", "--flag", f"{name}=false"]) == 0
    assert json.loads(capsys.readouterr().out)[name] is False


def test_unknown_flag_exits_with_error():
    assert ux_tool.main(["flags", "--flag", "nope=true"]) == ux_tool.EXIT_ERROR


def _features_for(argv):
    import logging

    args = ux_tool._build_parser().parse_args(argv)
    return ux_tool._make_context(args, logging.getLogger("test_ux")).features


def test_org_commands_default_to_manifest_flags(tmp_path):
    name = UX_KNOWN_FLAGS[0]
    defaults, _ = resolve_features(REPO_ROOT)
    out = ["--output-path", str(tmp_path)]
    assert _features_for(["diff", *out])[name] is defaults[name], "no manifest: cumulusci.yml"

    (tmp_path / "assembly_manifest.json").write_text(
        json.dumps({"feature_flags": {**defaults, name: not defaults[name]}})
    )
    for command in sorted(ux_tool.MANIFEST_COMMANDS):
        extra = ["--target-org", "x"] if command in ("retrieve", "capture-drift") else []
        assert _features_for([command, *out, *extra])[name] is (not defaults[name]), command
    assert _features_for(["diff", *out, "--flag", f"{name}={defaults[name]}"])[name] is defaults[name]
    assert _features_for(["assemble", *out])[name] is defaults[name], "assemble ignores the manifest"


@pytest.mark.parametrize("content", [
    "{not json", "[]", '{"feature_flags": true}', '{"feature_flags": []}',
    '{"feature_flags": false}', '{"feature_flags": null}', '{"partial": true}', "{}",
])
def test_corrupt_manifest_exits_with_error(tmp_path, content):
    (tmp_path / "flexipages").mkdir()
    (tmp_path / "assembly_manifest.json").write_text(content)
    assert ux_tool.main(["diff", "--output-path", str(tmp_path)]) == ux_tool.EXIT_ERROR


@pytest.mark.parametrize("value", ["treu", None, 2, [], "yes"])
def test_manifest_flag_values_must_be_boolean(tmp_path, value):
    """An unrecognized value must not silently read as false."""
    defaults, _ = resolve_features(REPO_ROOT)
    name = UX_KNOWN_FLAGS[0]
    manifest = tmp_path / "assembly_manifest.json"
    manifest.write_text(json.dumps({"feature_flags": {**defaults, name: value}}))
    if value == "yes":
        assert resolve_features(REPO_ROOT, manifest_path=manifest)[0][name] is True
        return
    with pytest.raises(UxOptionError, match=name):
        resolve_features(REPO_ROOT, manifest_path=manifest)


def test_manifest_missing_a_known_flag_is_rejected(tmp_path):
    """A missing flag must not silently take its cumulusci.yml default."""
    defaults, _ = resolve_features(REPO_ROOT)
    name = UX_KNOWN_FLAGS[0]
    manifest = tmp_path / "assembly_manifest.json"
    manifest.write_text(json.dumps({"feature_flags": {k: v for k, v in defaults.items() if k != name}}))

    with pytest.raises(UxOptionError, match=name):
        resolve_features(REPO_ROOT, manifest_path=manifest)
    features, _ = resolve_features(REPO_ROOT, {name: False}, manifest_path=manifest)
    assert features[name] is False


def test_partial_assemble_with_other_flags_marks_manifest_partial(tmp_path):
    """A --type/--name run leaves the flexipages from the previous run, so its
    flags must not become the drift commands' flags unless they match."""
    name = UX_KNOWN_FLAGS[0]
    defaults, _ = resolve_features(REPO_ROOT)
    out = ["--output-path", str(tmp_path)]
    manifest = tmp_path / "assembly_manifest.json"

    assert ux_tool.main(["assemble", *out]) == 0
    assert ux_tool.main(["assemble", "--type", "layouts", *out]) == 0
    assert "partial" not in json.loads(manifest.read_text()), "same flags: still trusted"

    assert ux_tool.main([
        "assemble", "--type", "layouts", *out, "--flag", f"{name}={not defaults[name]}",
    ]) == 0
    assert json.loads(manifest.read_text())["partial"] is True
    assert ux_tool.main(["diff", *out]) == ux_tool.EXIT_ERROR

    assert ux_tool.main(["assemble", *out]) == 0
    assert "partial" not in json.loads(manifest.read_text())


def test_filtered_assemble_deploys_only_what_it_wrote(monkeypatch, tmp_path):
    """After a --type/--name assemble, everything else in the output is left
    over from older runs, so deploy sends only the files the last run wrote."""
    fake = FakeSf({"status": 0, "result": {"status": "Succeeded"}})
    monkeypatch.setattr(_sf.subprocess, "run", fake)
    out = ["--output-path", str(tmp_path)]
    deploy_cmd = ["deploy", *out, "-o", "x"]

    assert ux_tool.main(["assemble", *out]) == 0
    assert ux_tool.main(deploy_cmd) == 0
    assert _arg(fake.calls[-1][0], "--source-dir") == str(tmp_path), "full run: whole directory"

    for selection in (["--type", "flexipages"], ["--name", "RLM_Quote_Record_Page.flexipage-meta.xml"]):
        assert ux_tool.main(["assemble", *selection, *out]) == 0
        assert ux_tool.main(deploy_cmd) == 0
        cmd = fake.calls[-1][0]
        dirs = [cmd[i + 1] for i, a in enumerate(cmd) if a == "--source-dir"]
        assert dirs and all("/flexipages/" in d for d in dirs), selection
        if selection[0] == "--name":
            assert dirs == [str(tmp_path / "flexipages" / selection[1])]


def test_deploy_refuses_an_incomplete_assembly(monkeypatch, tmp_path):
    """An assemble that fails after clearing the output must not leave the
    previous manifest vouching for it."""
    from scripts.ux import _assemble

    fake = FakeSf({"status": 0, "result": {"status": "Succeeded"}})
    monkeypatch.setattr(_sf.subprocess, "run", fake)
    out = ["--output-path", str(tmp_path)]
    assert ux_tool.main(["assemble", *out]) == 0

    def boom(*args, **kwargs):
        raise UxError("malformed template")

    monkeypatch.setattr(_assemble.UxAssembler, "_assemble_layouts", boom)
    assert ux_tool.main(["assemble", *out]) == ux_tool.EXIT_ERROR
    assert ux_tool.main(["deploy", *out, "-o", "x"]) == ux_tool.EXIT_ERROR
    assert ux_tool.main(["diff", *out]) == ux_tool.EXIT_ERROR
    assert not fake.calls


# ── assemble + diff ──────────────────────────────────────────────────────────

def test_assemble_writes_manifest(assembled):
    manifest = json.loads((assembled / "assembly_manifest.json").read_text())
    assert manifest["assembled"]
    assert (assembled / "flexipages" / QUOTE_PAGE).exists()


@pytest.mark.parametrize("command", ["diff", "writeback"])
def test_missing_org_state_is_an_error(command, tmp_path):
    # No flexipages/ directory: nothing was retrieved. (An empty one is valid.)
    assert ux_tool.main([command, "--output-path", str(tmp_path)]) == ux_tool.EXIT_ERROR
    assert ux_tool.main([command, "--output-path", str(tmp_path / "nope")]) == ux_tool.EXIT_ERROR


@pytest.mark.parametrize("name", ["RLM_Nope.flexipage-meta.xml", "RLM_Nope.layout-meta.xml"])
def test_assemble_unknown_name_is_an_error(name, tmp_path):
    rc = ux_tool.main(["assemble", "--name", name, "--output-path", str(tmp_path)])
    assert rc == ux_tool.EXIT_ERROR
    assert not (tmp_path / "assembly_manifest.json").exists()


def test_writeback_unknown_name_is_an_error(org_state):
    rc = ux_tool.main(["writeback", "--name", "RLM_Nope.flexipage-meta.xml", "--output-path", str(org_state)])
    assert rc == ux_tool.EXIT_ERROR


def test_writeback_rejects_a_layout_name(org_state):
    rc = ux_tool.main([
        "writeback", "--name", "RLM_Quote.layout-meta.xml", "--output-path", str(org_state),
    ])
    assert rc == ux_tool.EXIT_ERROR


def test_diff_against_own_assembly_is_clean(org_state):
    rc = ux_tool.main(["diff", "--output-path", str(org_state), "--fail-on-drift"])
    assert rc == 0
    report = json.loads((org_state / "drift_report.json").read_text())
    assert report["summary"]["drifted"] == 0


def test_diff_detects_removed_region(org_state):
    page = org_state / "flexipages" / QUOTE_PAGE
    xml = page.read_text()
    trimmed, n = re.subn(r"<flexiPageRegions>.*?</flexiPageRegions>\s*", "", xml, count=1, flags=re.S)
    assert n == 1
    page.write_text(trimmed)

    rc = ux_tool.main(["diff", "--output-path", str(org_state), "--fail-on-drift"])
    assert rc == ux_tool.EXIT_DRIFT
    assert json.loads((org_state / "drift_report.json").read_text())["summary"]["drifted"] == 1
    # Without --fail-on-drift drift is reported but not an error.
    assert ux_tool.main(["diff", "--output-path", str(org_state)]) == 0


def test_diff_with_no_org_pages_reports_templates_only(tmp_path):
    """An empty retrieve (the org has none of the pages) is drift, not an error."""
    (tmp_path / "flexipages").mkdir()
    write_org_state(tmp_path, [QUOTE_PAGE])
    rc = ux_tool.main(["diff", "--output-path", str(tmp_path), "--name", QUOTE_PAGE, "--fail-on-drift"])
    assert rc == ux_tool.EXIT_DRIFT
    assert json.loads((tmp_path / "drift_report.json").read_text())["summary"]["templates_only"] == 1
    # Nothing retrieved at all is still an error.
    assert ux_tool.main(["diff", "--output-path", str(tmp_path / "missing")]) == ux_tool.EXIT_ERROR


def test_scoped_diff_reports_org_only_page(org_state):
    name = "RLM_Org_Only_Page.flexipage-meta.xml"
    shutil.copyfile(org_state / "flexipages" / QUOTE_PAGE, org_state / "flexipages" / name)
    write_org_state(org_state, [name])  # as `retrieve --name` of that page leaves it

    rc = ux_tool.main(["diff", "--output-path", str(org_state), "--name", name, "--fail-on-drift"])
    assert rc == ux_tool.EXIT_DRIFT
    summary = json.loads((org_state / "drift_report.json").read_text())["summary"]
    assert summary == {"in_sync": 0, "drifted": 0, "org_only": 1, "templates_only": 0}
    # A name in neither the templates nor the org is still rejected.
    missing = "RLM_Nowhere.flexipage-meta.xml"
    assert ux_tool.main(["diff", "--output-path", str(org_state), "--name", missing]) == ux_tool.EXIT_ERROR


# ── retrieve (sf project retrieve start, stubbed) ────────────────────────────

def _retrieve_payload(status="Succeeded", messages=None):
    return {"status": 0, "result": {"status": status, "messages": messages or []}}


def _write_retrieved(pages):
    def on_call(cmd):
        target = Path(_arg(cmd, "--target-metadata-dir")) / "unpackaged" / "flexipages"
        target.mkdir(parents=True, exist_ok=True)
        for name in pages:
            (target / f"{name}.flexipage").write_text(f"<FlexiPage>{name}</FlexiPage>")
    return on_call


def test_retrieve_uses_sf_cli_and_writes_source_names(monkeypatch, tmp_path):
    (tmp_path / "flexipages").mkdir()
    stale = tmp_path / "flexipages" / "RLM_Stale.flexipage-meta.xml"
    stale.write_text("<old/>")
    fake = FakeSf(_retrieve_payload(), on_call=_write_retrieved(["RLM_Quote_Record_Page"]))
    monkeypatch.setattr(_sf.subprocess, "run", fake)

    count = retrieve(_ctx(), "my-scratch", tmp_path)

    assert count == 1
    assert (tmp_path / "flexipages" / QUOTE_PAGE).read_text() == (
        "<FlexiPage>RLM_Quote_Record_Page</FlexiPage>"
    )
    assert not stale.exists(), "a full retrieve clears stale pages"
    (cmd, kwargs), = fake.calls
    assert cmd[:4] == ["sf", "project", "retrieve", "start"]
    assert _arg(cmd, "--target-org") == "my-scratch"
    assert "--unzip" in cmd and cmd[-1] == "--json"
    assert "FlexiPage:RLM_Quote_Record_Page" in cmd
    assert kwargs["cwd"] == str(REPO_ROOT)
    assert not any("token" in part.lower() for part in cmd)


def test_retrieve_single_page_keeps_other_files(monkeypatch, tmp_path):
    (tmp_path / "flexipages").mkdir()
    other = tmp_path / "flexipages" / "RLM_Order_Record_Page.flexipage-meta.xml"
    other.write_text("<keep/>")
    fake = FakeSf(_retrieve_payload(), on_call=_write_retrieved(["RLM_Quote_Record_Page"]))
    monkeypatch.setattr(_sf.subprocess, "run", fake)

    assert retrieve(_ctx(), "my-scratch", tmp_path, QUOTE_PAGE) == 1
    assert other.read_text() == "<keep/>"
    cmd = fake.calls[0][0]
    assert [c for c in cmd if c.startswith("FlexiPage:")] == ["FlexiPage:RLM_Quote_Record_Page"]


def test_single_page_retrieve_the_org_lacks_clears_the_stale_copy(monkeypatch, tmp_path):
    (tmp_path / "flexipages").mkdir()
    stale = tmp_path / "flexipages" / QUOTE_PAGE
    stale.write_text("<old/>")
    monkeypatch.setattr(_sf.subprocess, "run", FakeSf(_retrieve_payload(), on_call=_write_retrieved([])))

    assert retrieve(_ctx(), "my-scratch", tmp_path, QUOTE_PAGE) == 0
    assert not stale.exists()


def test_scoped_retrieve_limits_what_counts_as_org_state(monkeypatch, org_state):
    """After retrieve --name, the other pages are assembled output, not org
    state: an unscoped diff or writeback must not read them as the org's."""
    from scripts.ux._diff import org_flexipage_files

    monkeypatch.setattr(_sf.subprocess, "run", FakeSf(
        _retrieve_payload(), on_call=_write_retrieved(["RLM_Quote_Record_Page"])))
    assert retrieve(_ctx(), "my-scratch", org_state, QUOTE_PAGE) == 1
    out = ["--output-path", str(org_state)]
    for cmd in (["diff"], ["writeback"], ["writeback", "--apply"], ["apply-drift"],
                ["diff", "--name", "RLM_Order_Record_Page.flexipage-meta.xml"]):
        assert ux_tool.main([*cmd, *out]) == ux_tool.EXIT_ERROR, cmd
    assert QUOTE_PAGE in org_flexipage_files(org_state, QUOTE_PAGE)

    # A full retrieve, or an assemble that rewrites the flexipages, lifts it.
    assert retrieve(_ctx(), "my-scratch", org_state) == 1
    assert org_flexipage_files(org_state)
    assert retrieve(_ctx(), "my-scratch", org_state, QUOTE_PAGE) == 1
    # Reassembling the retrieved page replaces its org state with template output.
    assert ux_tool.main(["assemble", "--name", QUOTE_PAGE, *out]) == 0
    assert ux_tool.main(["diff", *out]) == ux_tool.EXIT_ERROR
    assert ux_tool.main(["diff", "--name", QUOTE_PAGE, *out]) == ux_tool.EXIT_ERROR
    # After a full retrieve, a page reassembled by name is no longer org state,
    # while the others still are.
    order_page = "RLM_Order_Record_Page.flexipage-meta.xml"
    assert retrieve(_ctx(), "my-scratch", org_state) == 1
    assert ux_tool.main(["assemble", "--name", order_page, *out]) == 0
    assert ux_tool.main(["diff", *out]) == ux_tool.EXIT_ERROR
    assert ux_tool.main(["diff", "--name", order_page, *out]) == ux_tool.EXIT_ERROR
    assert ux_tool.main(["diff", "--name", QUOTE_PAGE, *out]) == 0
    # A full flexipage assemble leaves no org state at all.
    assert ux_tool.main(["assemble", "--type", "flexipages", *out]) == 0
    assert ux_tool.main(["diff", *out]) == ux_tool.EXIT_ERROR


def test_malformed_input_exits_with_the_error_code(org_state):
    """Exit 1 means drift under --fail-on-drift, so a parse failure must not use it."""
    (org_state / "flexipages" / QUOTE_PAGE).write_text("<FlexiPage>")
    assert ux_tool.main(["diff", "--output-path", str(org_state)]) == ux_tool.EXIT_ERROR


def test_failed_retrieve_leaves_existing_files(monkeypatch, tmp_path):
    (tmp_path / "flexipages").mkdir()
    existing = tmp_path / "flexipages" / QUOTE_PAGE
    existing.write_text("<keep/>")
    fake = FakeSf({"status": 1, "name": "NamedOrgNotFoundError", "message": "No authorization"})
    monkeypatch.setattr(_sf.subprocess, "run", fake)

    with pytest.raises(UxError, match="NamedOrgNotFoundError"):
        retrieve(_ctx(), "nope", tmp_path)
    assert existing.read_text() == "<keep/>"


def test_retrieve_rejects_wrong_suffix():
    with pytest.raises(UxOptionError):
        retrieve(_ctx(), "my-scratch", Path("/tmp"), "RLM_Quote_Record_Page.layout-meta.xml")


def test_retrieve_cli_requires_target_org():
    with pytest.raises(SystemExit):
        ux_tool.main(["retrieve"])


def test_capture_drift_cli(monkeypatch, org_state):
    """capture-drift = retrieve (stubbed: the org returns the assembled pages) then diff."""
    pages = {f.name: f.read_text() for f in (org_state / "flexipages").glob("*.flexipage-meta.xml")}

    def on_call(cmd):
        target = Path(_arg(cmd, "--target-metadata-dir")) / "unpackaged" / "flexipages"
        target.mkdir(parents=True)
        for name, xml in pages.items():
            (target / name.replace("-meta.xml", "")).write_text(xml)

    monkeypatch.setattr(_sf.subprocess, "run", FakeSf(_retrieve_payload(), on_call=on_call))
    rc = ux_tool.main([
        "capture-drift", "--target-org", "my-scratch", "--output-path", str(org_state),
        "--fail-on-drift",
    ])
    assert rc == 0
    report = json.loads((org_state / "drift_report.json").read_text())
    assert report["summary"]["drifted"] == 0
    assert report["summary"]["in_sync"] == len(pages)


# ── deploy (sf project deploy start, stubbed) ────────────────────────────────

def test_deploy_success(monkeypatch, tmp_path):
    fake = FakeSf({"status": 0, "result": {"status": "Succeeded", "numberComponentsDeployed": 3}})
    monkeypatch.setattr(_sf.subprocess, "run", fake)

    result = deploy(tmp_path, "my-scratch", cwd=REPO_ROOT)

    assert result["numberComponentsDeployed"] == 3
    cmd, kwargs = fake.calls[0]
    assert cmd[:4] == ["sf", "project", "deploy", "start"]
    assert _arg(cmd, "--source-dir") == str(tmp_path)
    assert _arg(cmd, "--target-org") == "my-scratch"
    assert kwargs["cwd"] == str(REPO_ROOT)
    # sf reports the outcome before the subprocess timeout can kill it.
    assert int(_arg(cmd, "--wait")) * 60 < kwargs["timeout"]


def test_deploy_logs_no_org_and_no_command(monkeypatch, tmp_path, caplog):
    """The deploy runs inside a build task, whose log is kept: no org name, no command line."""
    fake = FakeSf({"status": 0, "result": {"status": "Succeeded", "numberComponentsDeployed": 1}})
    monkeypatch.setattr(_sf.subprocess, "run", fake)

    with caplog.at_level(logging.DEBUG, logger="rlm_ux"):
        deploy(tmp_path, "user@example.invalid", cwd=REPO_ROOT)

    assert _arg(fake.calls[0][0], "--target-org") == "user@example.invalid"
    assert "user@example.invalid" not in caplog.text
    assert "for the target org" in caplog.text
    assert "sf project deploy start" in caplog.text


def test_deploy_limits_to_source_paths(monkeypatch, tmp_path):
    fake = FakeSf({"status": 0, "result": {"status": "Succeeded", "numberComponentsDeployed": 1}})
    monkeypatch.setattr(_sf.subprocess, "run", fake)

    one, two = tmp_path / "flexipages" / "A.flexipage-meta.xml", tmp_path / "profiles" / "B.profile-meta.xml"
    deploy(tmp_path, "my-scratch", source_paths=[one, two])

    cmd, _ = fake.calls[0]
    assert [cmd[i + 1] for i, arg in enumerate(cmd) if arg == "--source-dir"] == [str(one), str(two)]


def test_cci_filtered_assembly_deploys_only_what_it_assembled(monkeypatch, tmp_path):
    """A --name run leaves the other outputs in place; the CCI task must not deploy them."""
    import tasks.rlm_ux_assembly as task_mod

    deployed = []
    monkeypatch.setattr(task_mod, "deploy", lambda out, user, logger, cwd, source_paths: deployed.append(source_paths))
    repo = tmp_path / "repo"
    shutil.copytree(REPO_ROOT / "templates", repo / "templates")
    task = task_mod.AssembleAndDeployUX.__new__(task_mod.AssembleAndDeployUX)
    task.project_config = types.SimpleNamespace(repo_root=str(repo), project__custom={}, project__package__api_version="68.0")
    task.org_config = types.SimpleNamespace(username="me@example.com")
    task.logger = logging.getLogger("test")

    task.options = {}
    task._run_task()
    assert deployed[-1] is None  # full run: the whole output directory

    name = "RLM_Quote_Record_Page.flexipage-meta.xml"
    task.options = {"metadata_name": name}
    task._run_task()
    assert deployed[-1] == [repo / "unpackaged" / "post_ux" / "flexipages" / name]


def test_deploy_reports_component_failures(monkeypatch, tmp_path):
    failure = {"componentType": "FlexiPage", "fullName": "RLM_X", "problem": "bad region"}
    payload = {"status": 1, "result": {"status": "Failed", "details": {"componentFailures": failure}}}
    monkeypatch.setattr(_sf.subprocess, "run", FakeSf(payload))

    with pytest.raises(UxError, match="FlexiPage/RLM_X: bad region"):
        deploy(tmp_path, "my-scratch")


def test_deploy_partial_success_is_a_failure(monkeypatch, tmp_path):
    payload = {"status": 0, "result": {"status": "SucceededPartial", "numberComponentsDeployed": 2}}
    monkeypatch.setattr(_sf.subprocess, "run", FakeSf(payload))

    with pytest.raises(UxError, match="SucceededPartial"):
        deploy(tmp_path, "my-scratch")


def test_deploy_reports_cli_error(monkeypatch, tmp_path):
    payload = {"status": 1, "name": "MissingPackageDirectoryError", "message": "not in project"}
    monkeypatch.setattr(_sf.subprocess, "run", FakeSf(payload))

    with pytest.raises(UxError, match="MissingPackageDirectoryError"):
        deploy(tmp_path, "my-scratch")


def test_deploy_non_json_output(monkeypatch, tmp_path):
    monkeypatch.setattr(_sf.subprocess, "run", FakeSf(None, stdout="Error: boom"))
    with pytest.raises(UxError, match="non-JSON"):
        deploy(tmp_path, "my-scratch")


@pytest.mark.parametrize("name", ["../x.flexipage-meta.xml", "sub/x.flexipage-meta.xml",
                                  "/tmp/x.flexipage-meta.xml", "..\\x.flexipage-meta.xml"])
def test_validate_selection_rejects_paths(name):
    from scripts.ux._assemble import validate_selection

    with pytest.raises(UxOptionError, match="bare filename"):
        validate_selection("flexipages", name, ("flexipages",))


def test_cli_deploy_needs_a_completed_manifest(monkeypatch, tmp_path):
    fake = FakeSf({"status": 0, "result": {"status": "Succeeded"}})
    monkeypatch.setattr(_sf.subprocess, "run", fake)
    manifest = tmp_path / "assembly_manifest.json"
    cmd = ["deploy", "--output-path", str(tmp_path), "-o", "x"]

    assert ux_tool.main(cmd) == ux_tool.EXIT_ERROR, "no manifest"
    for content in ({"incomplete": True}, {"feature_flags": {}}):  # the latter predates scope
        manifest.write_text(json.dumps(content))
        assert ux_tool.main(cmd) == ux_tool.EXIT_ERROR, content
    manifest.write_text(json.dumps({"scope": {"type": "layouts", "name": None}, "assembled": []}))
    assert ux_tool.main(cmd) == ux_tool.EXIT_ERROR, "filtered run wrote nothing"
    assert not fake.calls
    manifest.write_text(json.dumps({"scope": {"type": "all", "name": None}, "assembled": []}))
    assert ux_tool.main(cmd) == 0


def test_deploy_needs_target_and_directory(tmp_path):
    with pytest.raises(UxOptionError):
        deploy(tmp_path, "")
    with pytest.raises(UxOptionError):
        deploy(tmp_path / "missing", "my-scratch")


def test_sf_missing(monkeypatch, tmp_path):
    def raise_missing(cmd, **kwargs):
        raise FileNotFoundError("sf")

    monkeypatch.setattr(_sf.subprocess, "run", raise_missing)
    with pytest.raises(UxError, match="sf command not found"):
        deploy(tmp_path, "my-scratch")


# ── writeback (against a temp copy of templates/, never the real one) ───────

PERSONA_PATCH = Path("templates/flexipages/patches/personas/RLM_Quote_Record_Page.yml")
PERSONA_RULE = re.compile(
    r"\s*<visibilityRule>\s*<criteria>\s*<leftValue>\{!\$User\.Profile\.Name\}</leftValue>"
    r"\s*<operator>NE</operator>\s*<rightValue>RLM Sales Representative</rightValue>"
    r"\s*</criteria>\s*</visibilityRule>"
)


def _snapshot(root):
    return {
        p.relative_to(root): p.read_bytes()
        for p in (root / "templates").rglob("*") if p.is_file()
    }


@pytest.fixture(scope="module")
def pristine_repo(tmp_path_factory):
    """templates/ + cumulusci.yml and their assembled output, built once."""
    root = tmp_path_factory.mktemp("ux_repo") / "repo"
    root.mkdir()
    shutil.copytree(REPO_ROOT / "templates", root / "templates")
    shutil.copy2(REPO_ROOT / "cumulusci.yml", root / "cumulusci.yml")
    assert ux_tool.main(["assemble", "--repo-root", str(root), "--output-path", str(root / "out")]) == 0
    return root


@pytest.fixture
def repo_copy(pristine_repo, tmp_path):
    root = tmp_path / "repo"
    shutil.copytree(pristine_repo, root)
    out = root / "out"
    write_org_state(out, (f.name for f in (out / "flexipages").iterdir()))  # as a full retrieve
    return root, out


def _apply_drift(root, out):
    return ux_tool.main([
        "apply-drift", "--repo-root", str(root), "--output-path", str(out),
        "--fail-on-drift",
    ])


def test_writeback_dry_run_changes_nothing(repo_copy):
    root, out = repo_copy
    before = _snapshot(root)
    assert ux_tool.main(["writeback", "--repo-root", str(root), "--output-path", str(out)]) == 0
    assert _snapshot(root) == before


def test_writeback_aborts_without_writing_when_a_reversal_fails(repo_copy, monkeypatch):
    """A failed reversal must not write a page that still holds feature content,
    nor touch any other page or patch file."""
    from scripts.ux import _patch_ops, _writeback

    root, out = repo_copy
    page = out / "flexipages" / QUOTE_PAGE
    page.write_text(PERSONA_RULE.sub("", page.read_text(), count=1))  # real drift to write back
    before = _snapshot(root)

    def reverse(root_, patch, template_root, logger):
        if patch.get("type") == "insert_action":
            return _patch_ops.FAILED
        return _patch_ops.reverse_patch(root_, patch, template_root, logger)

    monkeypatch.setattr(_writeback, "reverse_patch", reverse)
    assert _apply_drift(root, out) == ux_tool.EXIT_ERROR
    assert _snapshot(root) == before


def test_apply_drift_without_drift_leaves_templates_unchanged(repo_copy):
    """Regression: a no-op apply used to bake the persona visibilityRule into the
    base and delete its patch file (insert_after_xml of a bare element)."""
    root, out = repo_copy
    before = _snapshot(root)
    assert _apply_drift(root, out) == 0
    assert _snapshot(root) == before


def test_apply_drift_removes_dropped_insert_after_xml_patch(repo_copy):
    root, out = repo_copy
    page = out / "flexipages" / QUOTE_PAGE
    xml, n = PERSONA_RULE.subn("", page.read_text(), count=1)
    assert n == 1
    page.write_text(xml)
    base = root / "templates" / "flexipages" / "base" / QUOTE_PAGE
    base_before = base.read_bytes()

    assert _apply_drift(root, out) == 0
    assert not (root / PERSONA_PATCH).exists()
    assert base.read_bytes() == base_before


def test_apply_drift_aborts_when_insert_after_xml_anchor_changed(repo_copy):
    """The org renamed the persona rule's anchor component but kept the rule:
    reverse must fail rather than report the rule absent and bake it into base."""
    root, out = repo_copy
    page = out / "flexipages" / QUOTE_PAGE
    xml, n = re.subn(
        r"<identifier>runtime_sales_pathassistant_pathAssistant</identifier>",
        "<identifier>renamed_pathAssistant</identifier>", page.read_text(), count=1,
    )
    assert n == 1
    page.write_text(xml)
    before = _snapshot(root)

    assert _apply_drift(root, out) == ux_tool.EXIT_ERROR
    assert _snapshot(root) == before


@pytest.mark.parametrize("edit", ["rename_and_edit", "edit_in_place"])
def test_apply_drift_aborts_when_insert_after_xml_element_edited(repo_copy, edit):
    """The org edited the persona rule (and maybe renamed its anchor): no exact
    copy survives, but reverse must still fail rather than report it absent."""
    root, out = repo_copy
    page = out / "flexipages" / QUOTE_PAGE
    xml = page.read_text()
    if edit == "rename_and_edit":
        xml = xml.replace(
            "<identifier>runtime_sales_pathassistant_pathAssistant</identifier>",
            "<identifier>renamed_pathAssistant</identifier>", 1,
        )
    xml, n = re.subn(r"RLM Sales Representative", "RLM Sales Manager", xml, count=1)
    assert n == 1
    page.write_text(xml)
    before = _snapshot(root)

    assert _apply_drift(root, out) == ux_tool.EXIT_ERROR
    assert _snapshot(root) == before


def test_writeback_refuses_a_page_owned_by_an_inactive_feature(repo_copy):
    """A page of a disabled standalone feature is not new: saving it as a base
    template would leak it into every build."""
    root, out = repo_copy
    page = root / "templates" / "flexipages" / "standalone" / "payments" / "RLM_Payment_Record_Page.flexipage-meta.xml"
    shutil.copy2(page, out / "flexipages" / page.name)
    before = _snapshot(root)

    rc = ux_tool.main([
        "writeback", "--apply", "--repo-root", str(root), "--output-path", str(out),
        "--flag", "payments=false",
    ])
    assert rc == ux_tool.EXIT_ERROR
    assert _snapshot(root) == before
    assert not (root / "templates" / "flexipages" / "base" / page.name).exists()


def test_apply_drift_reports_drift_writeback_cannot_resolve(repo_copy):
    """A page the templates produce but the org lacks stays templates_only. The
    diff must see the org state, not the reassembled output (which has the page)."""
    root, out = repo_copy
    (out / "flexipages" / QUOTE_PAGE).unlink()

    assert _apply_drift(root, out) == ux_tool.EXIT_DRIFT
    report = json.loads((out / "drift_report.json").read_text())
    assert report["summary"]["templates_only"] == 1
    assert (out / "flexipages" / QUOTE_PAGE).exists(), "output is reassembled afterwards"


def test_apply_drift_leaves_layout_templates_alone(repo_copy):
    """Regression: retrieve fetches no layouts, so apply-drift used to write the
    assembled (here constraints=false) layouts over the feature layout templates."""
    root, out = repo_copy
    assert ux_tool.main([
        "assemble", "--repo-root", str(root), "--output-path", str(out),
        "--flag", "constraints=false",
    ]) == 0
    layouts = {p: p.read_bytes() for p in (root / "templates" / "layouts").rglob("*") if p.is_file()}
    _apply_drift(root, out)
    assert {p: p.read_bytes() for p in layouts} == layouts


def test_apply_drift_drops_insert_action_patch_the_org_lacks(repo_copy):
    """An org without any of a patch's actions loses that insert_action patch."""
    root, out = repo_copy
    patch = root / "templates" / "flexipages" / "patches" / "approvals" / QUOTE_PAGE.replace(".flexipage-meta.xml", ".yml")
    page = out / "flexipages" / QUOTE_PAGE
    xml, n = re.subn(
        r"\s*<valueListItems>\s*<value>Quote\.RLM_Submit_for_Approval</value>\s*</valueListItems>",
        "", page.read_text(),
    )
    assert n == 1
    page.write_text(xml)

    _apply_drift(root, out)
    import yaml

    remaining = yaml.safe_load(patch.read_text())["patches"]
    assert not [p for p in remaining if p["type"] == "insert_action"]


def test_reverse_insert_action_keeps_template_actions_and_targets_anchor_list():
    from scripts.ux._patch_ops import ABSENT, FAILED, REMOVED, reverse_insert_action

    ns = "http://soap.sforce.com/2006/04/metadata"

    def action_list(*names):
        items = "".join(f"<valueListItems><value>{n}</value></valueListItems>" for n in names)
        return (
            "<componentInstanceProperties><name>actionNames</name>"
            f"<valueList>{items}</valueList></componentInstanceProperties>"
        )

    org = ET.fromstring(
        f'<FlexiPage xmlns="{ns}"><a>{action_list("Other", "A")}</a>'
        f'<b>{action_list("Anchor", "A", "B")}</b></FlexiPage>'
    )
    template = ET.fromstring(
        f'<FlexiPage xmlns="{ns}"><a>{action_list("Other", "A")}</a>'
        f'<b>{action_list("Anchor", "B")}</b></FlexiPage>'
    )
    patch = {"after": "Anchor", "actions": ["A", "B"]}

    # The anchor's template list already has B, so the forward patch never
    # inserted it; A is the template's only in the other list, so the copy
    # in the anchor list is the patch's.
    assert reverse_insert_action(org, patch, template) == REMOVED
    values = [v.text for v in org.iter(f"{{{ns}}}value")]
    assert values == ["Other", "A", "Anchor", "B"]
    assert reverse_insert_action(org, patch, template) == ABSENT

    # The org moved a patch action out of the anchor list: it cannot be
    # reversed, and must not be reported absent.
    moved = ET.fromstring(
        f'<FlexiPage xmlns="{ns}"><a>{action_list("Other", "New")}</a>'
        f'<b>{action_list("Anchor", "B")}</b></FlexiPage>'
    )
    assert reverse_insert_action(moved, {"after": "Anchor", "actions": ["New"]}, template) == FAILED

    # The org copied the patch-added A into a third list. The template owns
    # one A, but two survive the reversal, so one is the patch's.
    duplicated = ET.fromstring(
        f'<FlexiPage xmlns="{ns}"><a>{action_list("Other", "A")}</a>'
        f'<b>{action_list("Anchor", "A", "B")}</b><c>{action_list("A")}</c></FlexiPage>'
    )
    assert reverse_insert_action(duplicated, patch, template) == FAILED


NS = "http://soap.sforce.com/2006/04/metadata"


def _actions_page(*items):
    """A page with one actionNames valueList holding ``items`` (raw valueListItems XML)."""
    return ET.fromstring(
        f'<FlexiPage xmlns="{NS}"><itemInstances><componentInstance>'
        "<componentInstanceProperties><name>actionNames</name><valueList>"
        + "".join(items)
        + "</valueList></componentInstanceProperties></componentInstance></itemInstances></FlexiPage>"
    )


def _action(name, rule=""):
    return f"<valueListItems><value>{name}</value>{rule}</valueListItems>"


def _rule(field, value):
    return (
        "<visibilityRule><criteria><leftValue>{!" + field + "}</leftValue>"
        f"<operator>EQUAL</operator><rightValue>{value}</rightValue></criteria></visibilityRule>"
    )


def _action_names(root):
    from scripts.ux._xml import list_values, value_lists
    return [v for vl in value_lists(root, "actionNames") for v in list_values(vl)]


def test_insert_action_refresh_carries_org_visibility():
    from scripts.ux._patch_ops import PagePair, refresh_insert_action

    keep = {"name": "Keep", "visibility": [{"field": "Record.Status", "operator": "EQUAL", "value": "Draft"}]}
    patch = {"actions": [keep, "Gone"]}

    def refresh(org):
        return refresh_insert_action(patch, PagePair(org, org))["actions"]

    # Unchanged rule: the entry keeps its exact shape; the missing action drops.
    assert refresh(_actions_page(_action("Keep", _rule("Record.Status", "Draft")))) == [keep]
    # Edited in the org: the patch takes the org's criteria.
    assert refresh(_actions_page(_action("Keep", _rule("Record.Status", "Approved")))) == [
        {"name": "Keep", "visibility": [{"field": "Record.Status", "operator": "EQUAL", "value": "Approved"}]}
    ]
    # Rule removed in the org: back to a bare name.
    assert refresh(_actions_page(_action("Keep"))) == ["Keep"]


def test_insert_action_without_org_anchor_targets_list_holding_the_actions():
    from scripts.ux._patch_ops import FAILED, REMOVED, PagePair, refresh_insert_action, reverse_insert_action

    patch = {"after": "Anchor", "actions": ["New"]}

    # The org removed the anchor, but the inserted action is still in one list.
    org = _actions_page(_action("Prev"), _action("New"), _action("Next"))
    refreshed = refresh_insert_action(patch, PagePair(org, org))
    assert refreshed == {"after": "Prev", "actions": ["New"]}
    assert reverse_insert_action(org, patch) == REMOVED
    assert _action_names(org) == ["Prev", "Next"]

    # The nearest one before it is another patch's, which a build can lack: the template's.
    org = _actions_page(_action("Prev"), _action("Other"), _action("New"))
    template = _actions_page(_action("Prev"))
    assert refresh_insert_action(patch, PagePair(template, org)) == {"after": "Prev", "actions": ["New"]}

    # Nothing before the action to anchor to: the action after it, so that the action
    # stays in this list. With neither, the patch stays as it was.
    org = _actions_page(_action("New"), _action("Next"))
    assert refresh_insert_action(patch, PagePair(org, org)) == {"after": "Next", "actions": ["New"]}
    org = _actions_page(_action("New"))
    assert refresh_insert_action(patch, PagePair(org, org)) is patch

    # Two lists hold the action: neither reverse nor refresh guesses.
    one_list = (
        "<itemInstances><componentInstance><componentInstanceProperties><name>actionNames</name>"
        "<valueList>" + _action("New") + "</valueList></componentInstanceProperties>"
        "</componentInstance></itemInstances>"
    )
    two = ET.fromstring(f'<FlexiPage xmlns="{NS}">{one_list}{one_list}</FlexiPage>')
    assert reverse_insert_action(two, patch) == FAILED
    assert _action_names(two) == ["New", "New"]
    assert refresh_insert_action(patch, PagePair(two, two)) is patch


def test_remove_action_reverse_restores_template_action():
    from scripts.ux._patch_ops import ABSENT, REMOVED, PagePair, refresh_patch, reverse_patch

    template = _actions_page(_action("A"), _action("B", _rule("Record.X", "1")), _action("C"))
    org = _actions_page(_action("A"), _action("C"))
    patch = {"type": "remove_action", "action": "B"}

    assert reverse_patch(org, patch, template, None) == REMOVED
    assert _action_names(org) == ["A", "B", "C"]
    assert ET.tostring(org).count(b"visibilityRule") == 2  # opening + closing tag, copied from the template
    # Already back in the org: nothing to restore, and refresh drops the patch.
    assert reverse_patch(org, patch, template, None) == ABSENT
    assert refresh_patch(patch, PagePair(template, org)) is None


def test_remove_action_reverse_targets_the_list_it_removed_from():
    """Action names repeat across lists: a copy in another list does not mean
    the removed one is back."""
    from scripts.ux._patch_ops import REMOVED, PagePair, refresh_patch, reverse_patch

    def page(*lists):
        body = "".join(
            "<itemInstances><componentInstance><componentInstanceProperties><name>actionNames</name>"
            "<valueList>" + "".join(map(_action, names)) + "</valueList></componentInstanceProperties>"
            "</componentInstance></itemInstances>"
            for names in lists
        )
        return ET.fromstring(f'<FlexiPage xmlns="{NS}">{body}</FlexiPage>')

    def lists(root):
        from scripts.ux._xml import list_values, value_lists
        return [list_values(v) for v in value_lists(root, "actionNames")]

    patch = {"type": "remove_action", "action": "New"}
    template = page(["Edit", "Clone"], ["Delete", "New", "Share"])
    org = page(["Edit", "New", "Clone"], ["Delete", "Share"])  # forward removed New from the 2nd list only

    assert refresh_patch(patch, PagePair(template, org)) == patch
    assert reverse_patch(org, patch, template, None) == REMOVED
    assert lists(org) == [["Edit", "New", "Clone"], ["Delete", "New", "Share"]]
    assert refresh_patch(patch, PagePair(template, org)) is None


def test_reverse_keeps_fields_the_template_already_has():
    from scripts.ux._patch_ops import ABSENT, reverse_patch

    def display_page(*fields):
        return ET.fromstring(
            f'<FlexiPage xmlns="{NS}"><itemInstances><componentInstance>'
            "<componentInstanceProperties><name>displayFields</name><valueList>"
            + "".join(f"<valueListItems><value>{f}</value></valueListItems>" for f in fields)
            + "</valueList></componentInstanceProperties></componentInstance></itemInstances></FlexiPage>"
        )

    org = display_page("Name", "Total")
    patch = {"type": "add_display_field", "field": "Total"}
    # The forward patch skipped Total because the template had it, so reverse must too.
    assert reverse_patch(org, patch, display_page("Total"), None) == ABSENT
    assert b"Total" in ET.tostring(org)


def test_add_facet_field_reverse_fails_when_a_duplicate_survives():
    """The forward patch adds one instance; a second copy the template lacks
    would be baked into the template if writeback went ahead."""
    from scripts.ux._patch_ops import FAILED, reverse_patch

    def field(name):
        return f"<itemInstances><fieldInstance><fieldItem>Record.{name}</fieldItem></fieldInstance></itemInstances>"

    def facet(name, *fields):
        return f"<flexiPageRegions>{''.join(map(field, fields))}<name>{name}</name><type>Facet</type></flexiPageRegions>"

    org = ET.fromstring(
        f'<FlexiPage xmlns="{NS}">{facet("other", "Dup")}{facet("target", "Anchor", "Dup")}</FlexiPage>'
    )
    patch = {"type": "add_facet_field", "after": "Anchor", "fields": ["Dup"]}
    assert reverse_patch(org, patch, ET.fromstring(f'<FlexiPage xmlns="{NS}"/>'), None) == FAILED


def _dynamic_forms_section_page():
    """A Dynamic Forms section as Salesforce writes it: the fieldSection's
    ``columns`` facet holds flexipage:column components, and each column's
    ``body`` facet holds the field instances."""
    def field(name):
        return f"<itemInstances><fieldInstance><fieldItem>Record.{name}</fieldItem></fieldInstance></itemInstances>"

    def component(name, props):
        return (
            "<itemInstances><componentInstance>"
            + "".join(
                f"<componentInstanceProperties><name>{k}</name><value>{v}</value></componentInstanceProperties>"
                for k, v in props.items()
            )
            + f"<componentName>{name}</componentName></componentInstance></itemInstances>"
        )

    def facet(name, items):
        return f"<flexiPageRegions>{items}<name>{name}</name><type>Facet</type></flexiPageRegions>"

    return ET.fromstring(
        f'<FlexiPage xmlns="{NS}">'
        + facet("Facet-body1", field("Name") + field("Description"))
        + facet("Facet-body2", field("Status"))
        + facet("Facet-cols", component("flexipage:column", {"body": "Facet-body1"})
                + component("flexipage:column", {"body": "Facet-body2"}))
        + facet("Facet-sections", component("flexipage:fieldSection",
                                            {"columns": "Facet-cols", "label": "Quote Information"}))
        + "</FlexiPage>"
    )


def _facet_fields(root, facet_name):
    from scripts.ux._patch_ops import _facet_regions, _field_item

    region = next(r for r in _facet_regions(root) if r.findtext(f"{{{NS}}}name") == facet_name)
    return [_field_item(i) for i in region.findall(f"{{{NS}}}itemInstances")]


def test_add_facet_field_with_after_lands_in_the_column_body():
    from scripts.ux._patch_ops import apply_patch

    root = _dynamic_forms_section_page()
    patch = {"type": "add_facet_field", "facet": "Quote Information", "after": "Name", "fields": ["New__c"]}
    apply_patch(root, patch, logging.getLogger("test_ux"))
    assert _facet_fields(root, "Facet-body1") == ["Record.Name", "Record.New__c", "Record.Description"]
    assert _facet_fields(root, "Facet-cols") == [None, None]  # only the two columns


def test_add_facet_field_without_after_is_refused():
    """The columns facet holds flexipage:column components, not fields: a field
    item put there fails to deploy ("field isn't allowed in the Facet region")."""
    from scripts.ux._patch_ops import apply_patch

    root = _dynamic_forms_section_page()
    before = ET.tostring(root)
    patch = {"type": "add_facet_field", "facet": "Quote Information", "fields": ["New__c"]}
    with pytest.raises(UxError, match="'after'"):
        apply_patch(root, patch, logging.getLogger("test_ux"))
    assert ET.tostring(root) == before


def test_add_component_refresh_carries_org_properties():
    from scripts.ux._patch_ops import PagePair, refresh_patch

    def page(props):
        return ET.fromstring(
            f'<FlexiPage xmlns="{NS}"><flexiPageRegions><itemInstances><componentInstance>'
            + "".join(
                f"<componentInstanceProperties><name>{k}</name><value>{v}</value></componentInstanceProperties>"
                for k, v in props.items()
            )
            + "<componentName>c:x</componentName><identifier>c_x</identifier>"
            "</componentInstance></itemInstances><name>r</name></flexiPageRegions></FlexiPage>"
        )

    patch = {"type": "add_component", "region": "r", "component": "c:x", "identifier": "c_x",
             "properties": {"maxRecords": 5}}
    same = page({"maxRecords": "5"})
    assert refresh_patch(patch, PagePair(same, same)) is patch
    edited = page({"maxRecords": "10"})
    assert refresh_patch(patch, PagePair(edited, edited))["properties"] == {"maxRecords": "10"}


def test_add_component_moved_or_duplicated_fails_reverse():
    from scripts.ux._patch_ops import ABSENT, FAILED, REMOVED, reverse_patch

    item = ("<itemInstances><componentInstance><componentName>c:x</componentName>"
            "<identifier>c_x</identifier></componentInstance></itemInstances>")

    def page(in_r=0, in_s=0):
        return ET.fromstring(
            f'<FlexiPage xmlns="{NS}"><flexiPageRegions>{item * in_r}<name>r</name></flexiPageRegions>'
            f"<flexiPageRegions>{item * in_s}<name>s</name></flexiPageRegions></FlexiPage>"
        )

    patch = {"type": "add_component", "region": "r", "component": "c:x", "identifier": "c_x"}
    template = page()
    assert reverse_patch(page(in_s=1), patch, template, None) == FAILED  # moved
    assert reverse_patch(page(in_r=2), patch, template, None) == FAILED  # duplicated in place
    assert reverse_patch(page(in_r=1), patch, template, None) == REMOVED
    assert reverse_patch(page(), patch, template, None) == ABSENT
    renamed = ET.fromstring(ET.tostring(page(in_r=1)).replace(b"c_x", b"c_renamed"))
    assert reverse_patch(renamed, patch, template, None) == FAILED  # identifier renamed


def test_moved_or_duplicated_fields_fail_reverse():
    from scripts.ux._patch_ops import FAILED, REMOVED, reverse_patch

    def display_page(*lists):
        props = "".join(
            "<componentInstanceProperties><name>displayFields</name><valueList>"
            + "".join(f"<valueListItems><value>{v}</value></valueListItems>" for v in values)
            + "</valueList></componentInstanceProperties>"
            for values in lists
        )
        return ET.fromstring(f'<FlexiPage xmlns="{NS}"><x>{props}</x></FlexiPage>')

    patch = {"type": "add_display_field", "field": "F"}
    template = display_page(["A"], ["B"])
    assert reverse_patch(display_page(["A", "F"], ["B"]), patch, template, None) == REMOVED
    assert reverse_patch(display_page(["A"], ["B", "F"]), patch, template, None) == FAILED
    # The template has F only in a later list, so the forward patch still adds
    # it to the first list: that copy is the patch's.
    template = display_page(["A"], ["B", "F"])
    assert reverse_patch(display_page(["A", "F"], ["B", "F"]), patch, template, None) == REMOVED
    assert reverse_patch(display_page(["A", "F"], ["B", "F", "F"]), patch, template, None) == FAILED

    def facet_page(*regions):
        return ET.fromstring(
            f'<FlexiPage xmlns="{NS}">'
            + "".join(
                "<flexiPageRegions>"
                + "".join(
                    "<itemInstances><fieldInstance><fieldItem>Record." + f
                    + "</fieldItem></fieldInstance></itemInstances>" for f in fields
                )
                + f"<name>Facet-{i}</name><type>Facet</type></flexiPageRegions>"
                for i, fields in enumerate(regions)
            )
            + "</FlexiPage>"
        )

    patch = {"type": "add_facet_field", "fields": ["New"], "after": "A"}
    template = facet_page(["A"], ["B"])
    assert reverse_patch(facet_page(["A", "New"], ["B"]), patch, template, None) == REMOVED
    assert reverse_patch(facet_page(["A", "New"], ["B", "New"]), patch, template, None) == FAILED


def test_insert_after_xml_renamed_region_fails_reverse():
    from scripts.ux._patch_ops import ABSENT, FAILED, REMOVED, reverse_patch

    def region(name, ident="c_x"):
        return (
            "<flexiPageRegions><itemInstances><componentInstance><componentName>c:x</componentName>"
            f"<identifier>{ident}</identifier></componentInstance></itemInstances><name>{name}</name>"
            "<type>Region</type></flexiPageRegions>"
        )

    patch = {"type": "insert_after_xml", "anchor": "<name>main</name>", "xml": region("feature")}
    template = ET.fromstring(f'<FlexiPage xmlns="{NS}"><name>main</name></FlexiPage>')
    org = ET.fromstring(f'<FlexiPage xmlns="{NS}"><name>main</name>{region("feature")}</FlexiPage>')
    assert reverse_patch(org, patch, template, logging.getLogger("x")) == REMOVED
    renamed = ET.fromstring(f'<FlexiPage xmlns="{NS}"><name>main</name>{region("renamed")}</FlexiPage>')
    assert reverse_patch(renamed, patch, template, logging.getLogger("x")) == FAILED
    both = ET.fromstring(f'<FlexiPage xmlns="{NS}"><name>main</name>{region("renamed", "c_y")}</FlexiPage>')
    assert reverse_patch(both, patch, template, logging.getLogger("x")) == FAILED  # region and identifier renamed
    empty = '<flexiPageRegions><name>{}</name><type>Facet</type></flexiPageRegions>'
    patch = {"type": "insert_after_xml", "anchor": "<name>main</name>", "xml": empty.format("f1")}
    org = ET.fromstring(f'<FlexiPage xmlns="{NS}"><name>main</name>{empty.format("f2")}</FlexiPage>')
    assert reverse_patch(org, patch, template, logging.getLogger("x")) == FAILED  # empty region renamed
    assert reverse_patch(copy.deepcopy(template), patch, template, logging.getLogger("x")) == ABSENT

    item = '<itemInstances><fieldInstance><fieldItem>Record.F</fieldItem><identifier>{}</identifier></fieldInstance></itemInstances>'
    patch = {"type": "insert_after_xml", "anchor": "<name>main</name>", "xml": item.format("f_old")}
    host = '<FlexiPage xmlns="{}"><flexiPageRegions>{}<name>main</name></flexiPageRegions></FlexiPage>'
    template = ET.fromstring(host.format(NS, ""))
    assert reverse_patch(ET.fromstring(host.format(NS, item.format("f_old"))), patch, template, logging.getLogger("x")) == REMOVED
    assert reverse_patch(ET.fromstring(host.format(NS, item.format("f_new"))), patch, template, logging.getLogger("x")) == FAILED


if __name__ == "__main__":
    sys.exit(pytest.main([__file__, "-q"]))


def test_writeback_with_no_org_flexipages_is_an_error(tmp_path):
    """An empty or missing flexipages/ means nothing was retrieved, not no drift."""
    (tmp_path / "flexipages").mkdir()
    for apply in ([], ["--apply"]):
        assert ux_tool.main(["writeback", *apply, "--output-path", str(tmp_path)]) == ux_tool.EXIT_ERROR


def test_tracked_post_ux_manifest_is_a_deployable_full_assembly():
    """A clean checkout must deploy without reassembling first."""
    from scripts.ux._assemble import deploy_sources, read_manifest

    out = REPO_ROOT / "unpackaged" / "post_ux"
    assert deploy_sources(out, read_manifest(out / ux_tool.MANIFEST_NAME)) is None


def test_rejected_single_item_assemble_restores_the_file_it_cleared(tmp_path):
    """An item the flags do not produce fails, and the earlier output stays
    whole, so the restored manifest does not vouch for a missing file."""
    app = REPO_ROOT / "templates/applications/conditional/billing/standard__BillingConsole.app-meta.xml"
    out = ["--output-path", str(tmp_path)]
    assert ux_tool.main(["assemble", *out]) == 0
    output_file = tmp_path / "applications" / app.name
    before = output_file.read_bytes()
    manifest = (tmp_path / "assembly_manifest.json").read_text()

    rc = ux_tool.main(["assemble", "--name", app.name, "--flag", "billing=false", "--flag", "billing_ui=false", *out])
    assert rc == ux_tool.EXIT_ERROR
    assert output_file.read_bytes() == before
    assert (tmp_path / "assembly_manifest.json").read_text() == manifest


def test_line_editor_field_moved_or_duplicated_fails_reverse():
    from scripts.ux._patch_ops import ABSENT, FAILED, REMOVED, reverse_patch
    from scripts.ux._flags import SALES_TXN_LINE_EDITOR_IDENTIFIER as EDITOR

    def page(editor, other):
        def comp(identifier, values):
            items = "".join(f"<valueListItems><value>{v}</value></valueListItems>" for v in values)
            return (
                f"<itemInstances><componentInstance><identifier>{identifier}</identifier>"
                "<componentInstanceProperties><name>displayFields</name>"
                f"<valueList>{items}</valueList></componentInstanceProperties>"
                "</componentInstance></itemInstances>"
            )
        return ET.fromstring(f'<FlexiPage xmlns="{NS}">{comp(EDITOR, editor)}{comp("other", other)}</FlexiPage>')

    log = logging.getLogger("test_ux")
    patch = {"type": "add_sales_txn_line_editor_field", "field": "New__c"}
    template = page(["Name"], ["Name"])
    assert reverse_patch(page(["Name", "New__c"], ["Name"]), patch, template, log) == REMOVED
    assert reverse_patch(page(["Name"], ["Name"]), patch, template, log) == ABSENT
    # Moved out of the editor, or copied into another component: it survives.
    assert reverse_patch(page(["Name"], ["Name", "New__c"]), patch, template, log) == FAILED
    assert reverse_patch(page(["Name", "New__c"], ["New__c"]), patch, template, log) == FAILED


def test_deploy_refuses_retrieved_org_state(monkeypatch, tmp_path):
    """A retrieve replaces assembled flexipages with org state, which deploy must
    not send back as if it were assembled output."""
    fake = FakeSf({"status": 0, "result": {"status": "Succeeded"}})
    monkeypatch.setattr(_sf.subprocess, "run", fake)
    out = ["--output-path", str(tmp_path)]
    deploy_cmd = ["deploy", *out, "-o", "x"]

    def retrieve_quote_page(*names):
        monkeypatch.setattr(_sf.subprocess, "run", FakeSf(
            _retrieve_payload(), on_call=_write_retrieved(["RLM_Quote_Record_Page"])))
        retrieve(_ctx(), "my-scratch", tmp_path, *names)
        monkeypatch.setattr(_sf.subprocess, "run", fake)

    for scoped in ((), (QUOTE_PAGE,)):
        assert ux_tool.main(["assemble", *out]) == 0
        retrieve_quote_page(*scoped)
        assert ux_tool.main(deploy_cmd) == ux_tool.EXIT_ERROR, scoped or "full retrieve"

    # A filtered assemble whose files were retrieved over afterwards.
    assert ux_tool.main(["assemble", "--name", QUOTE_PAGE, *out]) == 0
    retrieve_quote_page(QUOTE_PAGE)
    assert ux_tool.main(deploy_cmd) == ux_tool.EXIT_ERROR
    assert not fake.calls

    # A filtered assemble of other files deploys them; a full one lifts the block.
    assert ux_tool.main(["assemble", "--type", "layouts", *out]) == 0
    assert ux_tool.main(deploy_cmd) == 0
    assert ux_tool.main(["assemble", *out]) == 0
    assert ux_tool.main(deploy_cmd) == 0


def test_malformed_or_unknown_patch_fails_assembly():
    """A patch that cannot be applied must fail the run, not be recorded as applied."""
    from scripts.ux._assemble import UxAssembler
    from scripts.ux._patch_ops import apply_patch

    log = logging.getLogger("test_ux")
    page = lambda: ET.fromstring(f'<FlexiPage xmlns="{NS}"/>')  # noqa: E731
    for patch in ({"type": "nope"}, {"type": "remove_action"}, {"type": "add_component", "region": "main"}):
        with pytest.raises(UxError):
            apply_patch(page(), patch, log)

    assembler = UxAssembler(_ctx())
    profile = lambda: ET.fromstring(f'<Profile xmlns="{NS}"/>')  # noqa: E731
    for patch in ({"type": "nope"}, {"type": "add_layout_assignment"},
                  {"type": "replace_layout_assignment", "old_layout": "A"}, {"type": "add_app_visibility"},
                  {"type": "add_tab_visibility"}):
        with pytest.raises(UxError):
            assembler._apply_profile_patch(profile(), patch)
    root = profile()
    assembler._apply_profile_patch(root, {"type": "add_app_visibility", "application": "RLM_App"})
    assert "RLM_App" in ET.tostring(root, encoding="unicode")


def test_org_commands_need_a_retrieve(tmp_path):
    """Assembled output is not org state: diffing it would report clean, and
    writing it back could undo template edits made since it was assembled."""
    out = ["--output-path", str(tmp_path)]
    assert ux_tool.main(["assemble", *out]) == 0
    for cmd in (["diff"], ["diff", "--name", QUOTE_PAGE], ["writeback"], ["writeback", "--apply"], ["apply-drift"]):
        assert ux_tool.main([*cmd, *out]) == ux_tool.EXIT_ERROR, cmd


def test_interrupted_retrieve_leaves_output_unusable(monkeypatch, tmp_path):
    """A retrieve that fails while replacing the files leaves a mixed directory,
    which neither deploy nor the drift commands may trust."""
    from scripts.ux import _retrieve

    fake = FakeSf(_retrieve_payload(), on_call=_write_retrieved(["RLM_Quote_Record_Page"]))
    monkeypatch.setattr(_sf.subprocess, "run", fake)
    out = ["--output-path", str(tmp_path)]
    assert ux_tool.main(["assemble", *out]) == 0

    def fail(*args):
        raise OSError("disk full")
    monkeypatch.setattr(_retrieve, "_copy_flexipages", fail)
    with pytest.raises(OSError):
        retrieve(_ctx(), "my-scratch", tmp_path)
    for cmd in (["deploy", "-o", "x"], ["diff"], ["writeback"], ["diff", "--name", QUOTE_PAGE]):
        assert ux_tool.main([*cmd, *out]) == ux_tool.EXIT_ERROR, cmd
    assert len(fake.calls) == 1, "deploy must not run"

    # A --name assemble keeps it unfinished; a full one discards it.
    assert ux_tool.main(["assemble", "--name", QUOTE_PAGE, *out]) == 0
    assert ux_tool.main(["diff", "--name", QUOTE_PAGE, *out]) == ux_tool.EXIT_ERROR
    monkeypatch.setattr(_sf.subprocess, "run", FakeSf({"status": 0, "result": {"status": "Succeeded"}}))
    assert ux_tool.main(["assemble", *out]) == 0
    assert ux_tool.main(["deploy", "-o", "x", *out]) == 0


# ── compound tier gates (issue #505) ──────────────────────────────────────────

APPROVALS_REFS = (
    "Quote.RLM_Submit_for_Approval", "RLM_Approval__c", "RLM_Approval_Status__c",
    "RLM_Payment_Terms__c", "RLM_Approval_Level__c", "RLM_Quote_Smart_Approval",
)
PRM_PRICING_PAGES = (
    "RLM_Channel_Program_Record_Page.flexipage-meta.xml",
    "RLM_Channel_Program_Level_Record_Page.flexipage-meta.xml",
)


def _assemble_with(tmp_path, *flags):
    out = tmp_path / "out"
    args = ["assemble", "--output-path", str(out)]
    for flag in flags:
        args += ["--flag", flag]
    assert ux_tool.main(args) == 0
    return out


def _deploy_gate(flow, task):
    """Flags in the ``when:`` of the cumulusci.yml steps of ``flow`` running ``task``."""
    from scripts.ux._flags import load_yaml

    steps = load_yaml(REPO_ROOT / "cumulusci.yml")["flows"][flow]["steps"].values()
    whens = {step["when"] for step in steps if step.get("task") == task}
    assert len(whens) == 1, f"{flow}.{task} steps disagree on their gate: {whens}"
    when = whens.pop()
    # Only a plain conjunction maps onto a Gate.
    assert re.fullmatch(r"project_config\.project__custom__\w+( and project_config\.project__custom__\w+)*", when)
    return set(re.findall(r"project__custom__(\w+)", when))


@pytest.mark.parametrize("gate_name, flow, task", [
    ("APPROVALS_GATE", "prepare_approvals", "deploy_post_approvals"),
    ("PRM_PRICING_GATE", "deploy_post_prm_pricing", "deploy_post_prm_pricing_objects"),
    ("ASSET_LIFECYCLE_ACTIONS_GATE", "prepare_quantumbit", "deploy_post_asset_lifecycle_actions"),
    ("UTILS_GATE", "prepare_utils", "deploy_post_utils"),
])
def test_tier_gates_mirror_their_deploy_steps(gate_name, flow, task):
    from scripts.ux import _flags

    gate = getattr(_flags, gate_name)
    assert set(gate) == _deploy_gate(flow, task)
    assert all(flag in UX_KNOWN_FLAGS for flag in gate)


def test_badger_gate_mirrors_its_deploy_step():
    """The brand's own flag is the deploy step's; "!quantumbit" and "!tso" pick the base app the patch fits."""
    from scripts.ux import _flags
    from scripts.ux._flags import APP_PATCH_ORDER

    gate = _flags.BADGER_GATE
    assert {flag for flag in gate if not flag.startswith("!")} == _deploy_gate("prepare_quantumbit", "deploy_post_badger")
    assert {flag for flag in gate if flag.startswith("!")} == {"!quantumbit", "!tso"}
    assert all(flag.lstrip("!") in UX_KNOWN_FLAGS for flag in gate)
    assert {d: g for g, d in APP_PATCH_ORDER}["badger"] == gate


def test_tables_use_the_compound_gates():
    from scripts.ux import _flags
    from scripts.ux._flags import (
        APP_PATCH_ORDER, APPROVALS_GATE, FLEXIPAGE_PATCH_ORDER, PRM_PRICING_GATE, _STANDALONE_ORDER,
    )

    assert dict(_STANDALONE_ORDER)["approvals"] == APPROVALS_GATE
    assert dict(_STANDALONE_ORDER)["prm_pricing"] == PRM_PRICING_GATE
    patches = {d: g for g, d in FLEXIPAGE_PATCH_ORDER}
    assert patches["approvals"] == APPROVALS_GATE
    assert patches["prm_pricing"] == PRM_PRICING_GATE
    assert patches["asset_lifecycle_actions"] == _flags.ASSET_LIFECYCLE_ACTIONS_GATE
    assert patches["utils"] == dict(_STANDALONE_ORDER)["utils"] == _flags.UTILS_GATE
    assert {d: g for g, d in APP_PATCH_ORDER}["prm_pricing"] == PRM_PRICING_GATE + ("!tso",)


def test_gate_enabled_needs_every_flag():
    from scripts.ux._flags import gate_enabled

    assert gate_enabled((), {})
    assert gate_enabled(("prm", "prm_pricing"), {"prm": True, "prm_pricing": True})
    assert not gate_enabled(("prm", "prm_pricing"), {"prm": False, "prm_pricing": True})
    assert not gate_enabled(("prm", "prm_pricing"), {"prm_pricing": True})


def test_gate_enabled_needs_a_negated_flag_off():
    from scripts.ux._flags import gate_enabled

    gate = ("billing", "!billing_ui")
    assert gate_enabled(gate, {"billing": True, "billing_ui": False})
    assert gate_enabled(gate, {"billing": True})
    assert not gate_enabled(gate, {"billing": True, "billing_ui": True})
    assert not gate_enabled(gate, {"billing": False, "billing_ui": False})
    assert not gate_enabled(("!billing_ui",), {"billing_ui": True})


def test_every_gate_term_names_a_known_flag():
    from scripts.ux import _flags

    tables = (
        _flags._STANDALONE_ORDER, _flags.LAYOUT_TIERS,
        [(d, g) for g, d in _flags.PROFILE_PATCH_ORDER],
        [(d, g) for g, d in _flags.FLEXIPAGE_PATCH_ORDER],
        [(d, g) for g, d in _flags.APP_PATCH_ORDER],
        [(d, g) for g, d in _flags.CONDITIONAL_APP_PATCH_ORDER],
    )
    for table in tables:
        for name, gate in table:
            for term in gate:
                assert _flags.gate_flag(term) in UX_KNOWN_FLAGS, (name, term)


def _bundle_names(bundle):
    """Every component unpackaged/<bundle> ships, by the name a page would use."""
    names = set()
    for folder in (REPO_ROOT / "unpackaged" / bundle).iterdir():
        if folder.name == "settings" or not folder.is_dir():
            continue
        for item in folder.iterdir():
            if folder.name == "objects":   # the object is not the bundle's own; what is under it is
                names |= {f.name.split(".")[0] for f in item.rglob("*-meta.xml") if f.parent != item}
            elif folder.name == "quickActions":
                names.add(".".join(item.name.split(".")[:2]))
            else:
                names.add(item.name.split(".")[0])
    return names


def _post_utils_names():
    return _bundle_names("post_utils")


def _post_utils_mentions(text):
    return sorted(set(re.findall(r"[\w.]+", text)) & _post_utils_names())


def _approvals_only_names():
    """What post_approvals ships and no other bundle does (post_docgen ships RLM_Account_Name__c too)."""
    return _bundle_names("post_approvals") - _bundle_names("post_docgen")


def _approvals_mentions(text):
    # A page names a field as Record.<field> or <Object>.<field>, so the parts count as well as the whole.
    return sorted((set(re.findall(r"[\w.]+", text)) | set(re.findall(r"\w+", text))) & _approvals_only_names())


def _template_mentions(mentions_in, gated):
    """``({file: names} outside the gated patch directories, the gated directories that name any)``."""
    from scripts.ux import _flags

    found, inside = {}, set()
    for path in sorted(p for p in (REPO_ROOT / "templates").rglob("*") if p.is_file()):
        if path.suffix in (".yml", ".yaml"):
            text = _placed_by_patch(_flags.load_yaml(path))
        elif path.suffix == ".xml":
            text = re.sub(r"<!--.*?-->", "", path.read_text(encoding="utf-8"), flags=re.S)
        else:
            continue
        mentions = mentions_in(text)
        if mentions and path.parent in gated:
            inside.add(path.parent.name)
        elif mentions:
            found[str(path.relative_to(REPO_ROOT))] = mentions
    return found, inside


def _patch_dirs_gated_on(flag):
    from scripts.ux import _flags

    return {REPO_ROOT / "templates" / "flexipages" / "patches" / d
            for g, d in _flags.FLEXIPAGE_PATCH_ORDER if flag in g}


def _placed_by_patch(node):
    """The strings of a patch file less its anchors: what it puts on the page, not where."""
    if isinstance(node, dict):
        return " ".join(_placed_by_patch(v) for k, v in node.items()
                        if k not in ("after", "anchor", "after_identifier", "before_identifier"))
    if isinstance(node, list):
        return " ".join(map(_placed_by_patch, node))
    return str(node)


def test_post_utils_names_are_found():
    names = _post_utils_names()
    assert {"rlmUsageUploader", "rlmDecisionTableManager", "Account.RLM_Reset_Account", "RLM_ARC_Assets",
            "RLM_UtilitiesPermset"} <= names
    assert _post_utils_mentions("<componentName>c:rlmUsageUploader</componentName>") == ["rlmUsageUploader"]
    assert _post_utils_mentions("<value>Account.RLM_Reset_Account</value>") == ["Account.RLM_Reset_Account"]


def test_only_utils_patches_name_a_post_utils_component():
    """post_utils deploys only with utils on, so a template that names one of its components
    outside a patch gated on utils makes prepare_ux fail on a build with utils off."""
    found, inside = _template_mentions(_post_utils_mentions, _patch_dirs_gated_on("utils"))
    assert found == {}
    assert inside == {"utils"}   # and the scan does see the components the utils patches place


UTILS_VARIANTS = [(), ("payments=false",), ("quantumbit=false",), ("quantumbit=false", "payments=false"),
                  ("tso=true",), ("large_stx=true",), ("billing_ui=false",)]


@pytest.mark.parametrize("extra", UTILS_VARIANTS)
def test_utils_off_assembles_no_post_utils_component(tmp_path, extra):
    out = _assemble_with(tmp_path, "utils=false", "asset_lifecycle_actions=false", *extra)
    found = {}
    for path in out.rglob("*.xml"):
        mentions = _post_utils_mentions(re.sub(r"<!--.*?-->", "", path.read_text(encoding="utf-8"), flags=re.S))
        if mentions:
            found[path.name] = mentions
    assert found == {}


@pytest.mark.parametrize("extra", [(), ("quantumbit=false",), ("quantumbit=false", "payments=false")])
def test_utils_on_reaches_the_account_page_of_every_brand(tmp_path, extra):
    out = _assemble_with(tmp_path, "utils=true", *extra)
    text = (out / "flexipages" / "RLM_Account_Record_Page.flexipage-meta.xml").read_text(encoding="utf-8")
    assert text.count("Account.RLM_QuickQuote") == 1
    assert text.count("Account.RLM_Reset_Account") == 1
    assert len(re.findall(r"<componentName>(?:c:)?rlmUsageUploader<", text)) == 1


@pytest.mark.parametrize("extra", [(), ("quantumbit=false",), ("quantumbit=false", "payments=false")])
@pytest.mark.parametrize("utils", ["true", "false"])
def test_large_stx_places_set_up_quote_with_and_without_utils(tmp_path, utils, extra):
    """The action ships in post_large_stx, so it must not depend on an anchor utils inserts."""
    out = _assemble_with(tmp_path, "large_stx=true", f"utils={utils}", *extra)
    text = (out / "flexipages" / "RLM_Account_Record_Page.flexipage-meta.xml").read_text(encoding="utf-8")
    assert text.count("Account.RLM_Set_Up_Quote") == 1


def test_approvals_only_names_are_found():
    names = _approvals_only_names()
    assert {"RLM_Quote_Smart_Approval", "Quote.RLM_Submit_for_Approval", "RLM_Approval_Status__c",
            "RLM_AA_Submit_Approval", "RLM_Approvals"} <= names
    assert "RLM_Account_Name__c" not in names
    assert _approvals_mentions("<fieldItem>Record.RLM_Approval_Level__c</fieldItem>") == ["RLM_Approval_Level__c"]


def test_only_the_approvals_patch_names_an_approvals_component():
    """post_approvals deploys only with approvals on, so a template that names one of its components
    outside a patch gated on approvals makes prepare_ux fail on a build with approvals off."""
    found, inside = _template_mentions(_approvals_mentions, _patch_dirs_gated_on("approvals"))
    assert found == {}
    assert inside == {"approvals"}   # and the scan does see the components the patch places


@pytest.mark.parametrize("extra", [(), ("quantumbit=false",), ("tso=true",), ("docgen=false",), ("utils=false",),
                                   ("personas=false",), ("large_stx=true",)])
def test_approvals_off_assembles_no_approvals_component(tmp_path, extra):
    out = _assemble_with(tmp_path, "approvals=false", *extra)
    found = {}
    for path in out.rglob("*.xml"):
        mentions = _approvals_mentions(re.sub(r"<!--.*?-->", "", path.read_text(encoding="utf-8"), flags=re.S))
        if mentions:
            found[path.name] = mentions
    assert found == {}


CORE_BILLING_COMPONENTS = {
    "RLM_Billing_Schedule_Group": ["runtime_revenue_billingschedules:billingScheduleDetails"],
    "RLM_Account_Record_Page": [
        "runtime_revenue_account:invoiceAging",
        "runtime_revenue_billingschedules:billingScheduleGroupsOverview",
    ],
    "RLM_Collections_Account_Record_Page": ["runtime_revenue_account:invoiceAging"],
}


def _component_names(path):
    import re

    return re.findall(r"<componentName>([^<]+)</componentName>", path.read_text(encoding="utf-8"))


@pytest.mark.parametrize("extra", [(), ("quantumbit=false",), ("quantumbit=false", "payments=false")])
def test_billing_without_billing_ui_gets_the_core_components(tmp_path, extra):
    """billing_ui=false: each page gets the platform's component once, and no rlm* billing one,
    whatever the brand and with payments on or off."""
    out = _assemble_with(tmp_path, "billing=true", "collections=true", "billing_ui=false", *extra)
    for page, components in CORE_BILLING_COMPONENTS.items():
        names = _component_names(out / "flexipages" / f"{page}.flexipage-meta.xml")
        for component in components:
            assert names.count(component) == 1, (page, component)
        assert not [n for n in names if n.startswith("rlmInvoiceAging") or n.startswith("rlmBsg")], page


def test_billing_ui_pages_do_not_get_the_core_components(tmp_path):
    """billing_ui=true: the custom components stay and the billing_core patches are not applied."""
    out = _assemble_with(tmp_path, "billing=true", "collections=true", "billing_ui=true")
    for page, components in CORE_BILLING_COMPONENTS.items():
        names = _component_names(out / "flexipages" / f"{page}.flexipage-meta.xml")
        assert not set(components) & set(names), page
    collections = _component_names(out / "flexipages" / "RLM_Collections_Account_Record_Page.flexipage-meta.xml")
    assert "rlmInvoiceAgingChart" in collections


def test_core_components_need_billing(tmp_path):
    """billing=false: the platform's billing components are not named on any page."""
    out = _assemble_with(tmp_path, "billing=false", "billing_ui=false")
    for path in (out / "flexipages").glob("*.flexipage-meta.xml"):
        names = _component_names(path)
        assert not [n for n in names if n in sum(CORE_BILLING_COMPONENTS.values(), [])], path.name


def test_approvals_is_a_known_flag():
    assert parse_flag_overrides(["approvals=false"]) == {"approvals": False}


def test_default_assembly_keeps_approvals_and_prm_pricing(assembled):
    quote = (assembled / "flexipages" / QUOTE_PAGE).read_text(encoding="utf-8")
    for ref in APPROVALS_REFS + ("Quote.RLM_Create_Proposal",):
        assert ref in quote
    for page in PRM_PRICING_PAGES:
        assert (assembled / "flexipages" / page).exists()
    assert "RLM_Channel_Program_Record_Page" in (
        assembled / "applications" / "RLM_Revenue_Cloud.app-meta.xml"
    ).read_text(encoding="utf-8")


def test_approvals_does_not_need_quantumbit(tmp_path):
    out = _assemble_with(tmp_path, "quantumbit=false", "approvals=true")
    quote = (out / "flexipages" / QUOTE_PAGE).read_text(encoding="utf-8")
    for ref in APPROVALS_REFS:
        assert ref in quote


def test_docgen_without_approvals_emits_no_approval_references(tmp_path):
    out = _assemble_with(tmp_path, "approvals=false", "docgen=true")
    quote = (out / "flexipages" / QUOTE_PAGE).read_text(encoding="utf-8")
    assert "Quote.RLM_Create_Proposal" in quote
    for ref in APPROVALS_REFS:
        assert ref not in quote


@pytest.mark.parametrize("flag", ["prm=false", "prm_pricing=false"])
def test_prm_pricing_tier_needs_prm(tmp_path, flag):
    out = _assemble_with(tmp_path, flag)
    for page in PRM_PRICING_PAGES:
        assert not (out / "flexipages" / page).exists()
    account = (out / "flexipages" / "RLM_Account_Record_Page.flexipage-meta.xml").read_text(encoding="utf-8")
    assert "RLM_Primary_Reseller__c" not in account
    app = (out / "applications" / "RLM_Revenue_Cloud.app-meta.xml").read_text(encoding="utf-8")
    assert "RLM_Channel_Program" not in app


@pytest.mark.parametrize("custom, expect_prm_pages, expect_approvals", [
    ({}, True, True),
    ({"prm": False}, False, True),
    ({"approvals": False}, True, False),
])
def test_cci_task_applies_the_same_gates(tmp_path, custom, expect_prm_pages, expect_approvals):
    """The CCI wrapper reads project.custom; it must gate tiers exactly as the CLI does."""
    import tasks.rlm_ux_assembly as task_mod
    from scripts.ux._flags import load_project_config

    defaults, _ = load_project_config(REPO_ROOT)
    repo = tmp_path / "repo"
    shutil.copytree(REPO_ROOT / "templates", repo / "templates")
    task = task_mod.AssembleAndDeployUX.__new__(task_mod.AssembleAndDeployUX)
    task.project_config = types.SimpleNamespace(
        repo_root=str(repo), project__custom={**defaults, **custom}, project__package__api_version="68.0",
    )
    task.logger = logging.getLogger("test")
    task.options = {"deploy": "false", "metadata_type": "flexipages"}
    task._run_task()

    pages = repo / "unpackaged" / "post_ux" / "flexipages"
    assert all((pages / p).exists() == expect_prm_pages for p in PRM_PRICING_PAGES)
    quote = (pages / QUOTE_PAGE).read_text(encoding="utf-8")
    assert all((ref in quote) == expect_approvals for ref in APPROVALS_REFS)


# ── writeback keeps a patch file's formatting (todo 230) ────────────────────

_COMMENTED_PATCH = '''\
feature: demo
feature_flag: demo
# Header comment that explains the whole patch.
patches:
  - type: insert_action
    after: "Edit"
    actions:
      # Why this action is gated.
      - name: "Order.First"
        visibility:
          - field: "Record.Status"
            operator: "EQUAL"
            value: "Draft"

  # The second entry's own comment.
  - type: add_facet_field
    facet: "System Information"
    after: "Description"
    fields:
      - "Field_A__c"
      - "Field_B__c"
  - type: insert_after_xml
    anchor: "<name>x</name>"
    xml: |
                <visibilityRule>
                    <booleanFilter>1</booleanFilter>
                </visibilityRule>
'''


def _rewrite(text, refreshed):
    from scripts.ux._writeback import rewrite_patch_entries
    import yaml
    data = yaml.safe_load(text)
    expected = dict(data, patches=[p for p in refreshed if p is not None])
    return rewrite_patch_entries(text, copy.deepcopy(data["patches"]), refreshed, expected)


def _entries(text):
    import yaml
    return copy.deepcopy(yaml.safe_load(text)["patches"])


def test_rewrite_drops_an_entry_with_its_own_comment_and_nothing_else():
    entries = _entries(_COMMENTED_PATCH)
    out = _rewrite(_COMMENTED_PATCH, [entries[0], None, entries[2]])
    start = _COMMENTED_PATCH.index("  # The second entry's own comment.")
    end = _COMMENTED_PATCH.index("  - type: insert_after_xml")
    assert out == _COMMENTED_PATCH[:start] + _COMMENTED_PATCH[end:]


def test_rewrite_changes_only_the_changed_list_item():
    entries = _entries(_COMMENTED_PATCH)
    entries[1]["fields"] = ["Field_A__c"]
    out = _rewrite(_COMMENTED_PATCH, entries)
    assert out == _COMMENTED_PATCH.replace('      - "Field_B__c"\n', "")


def test_rewrite_keeps_unchanged_keys_verbatim_inside_a_changed_entry():
    # The xml block is indented further than YAML needs; a re-render would re-indent it
    # all. Only `anchor` changes, so the xml lines must come through byte for byte.
    entries = _entries(_COMMENTED_PATCH)
    entries[2]["anchor"] = "<name>y</name>"
    out = _rewrite(_COMMENTED_PATCH, entries)
    assert out == _COMMENTED_PATCH.replace('anchor: "<name>x</name>"', 'anchor: "<name>y</name>"')


def test_rewrite_keeps_comments_in_unchanged_keys_and_follows_the_files_quoting():
    entries = _entries(_COMMENTED_PATCH)
    entries[0]["after"] = "Delete"
    out = _rewrite(_COMMENTED_PATCH, entries)
    # `after` is quoted in this file, so the new value is too; the actions comment survives.
    assert out == _COMMENTED_PATCH.replace('after: "Edit"', 'after: "Delete"')


def test_rewrite_renders_a_new_key_in_the_files_style():
    entries = _entries(_COMMENTED_PATCH)
    entries[1]["label"] = "x"
    out = _rewrite(_COMMENTED_PATCH, entries)
    assert out == _COMMENTED_PATCH.replace(
        '      - "Field_B__c"\n', '      - "Field_B__c"\n    label: x\n')


def test_rewrite_returns_none_for_an_unrecognised_layout():
    flow = "feature: demo\npatches: [{type: insert_action, after: Edit}]\n"
    import yaml
    entries = yaml.safe_load(flow)["patches"]
    from scripts.ux._writeback import rewrite_patch_entries
    assert rewrite_patch_entries(flow, entries, [dict(entries[0], after="X")],
                                 {"feature": "demo", "patches": [dict(entries[0], after="X")]}) is None


def test_writeback_apply_diffs_only_the_dropped_field(repo_copy):
    """The todo 230 repro: the org drops one approval field from the Quote page, and
    `writeback --apply` must change only that list item in the commented patch file."""
    root, out = repo_copy
    page = out / "flexipages" / "RLM_Quote_Record_Page.flexipage-meta.xml"
    tree = ET.parse(str(page))
    ns = {"m": "http://soap.sforce.com/2006/04/metadata"}
    removed = 0
    for parent in tree.getroot().iter():
        for item in list(parent.findall("m:itemInstances", ns)):
            field = item.find("m:fieldInstance/m:fieldItem", ns)
            if field is not None and field.text == "Record.RLM_Approval_Status__c":
                parent.remove(item)
                removed += 1
    assert removed, "fixture changed: the approval status field is not on the assembled Quote page"
    ET.register_namespace("", ns["m"])
    tree.write(str(page), xml_declaration=True, encoding="UTF-8")

    patch = root / "templates" / "flexipages" / "patches" / "approvals" / "RLM_Quote_Record_Page.yml"
    original = patch.read_text(encoding="utf-8")
    assert '      - "RLM_Approval_Status__c"\n' in original and original.lstrip().startswith("feature")
    assert ux_tool.main([
        "writeback", "--repo-root", str(root), "--output-path", str(out),
        "--name", "RLM_Quote_Record_Page.flexipage-meta.xml", "--apply",
    ]) == 0
    assert patch.read_text(encoding="utf-8") == original.replace('      - "RLM_Approval_Status__c"\n', "")


def test_a_bare_page_name_is_refused_with_the_file_name_to_use():
    from scripts.ux._assemble import validate_selection
    with pytest.raises(UxOptionError, match=r"Use the full file name, e\.g\. 'RLM_Case_Record_Page\.flexipage-meta\.xml'"):
        validate_selection("flexipages", "RLM_Case_Record_Page", ("flexipages",))
    with pytest.raises(UxOptionError) as err:  # a name with a suffix gets no guessed hint
        validate_selection("flexipages", "RLM_Case_Record_Page.txt", ("flexipages",))
    assert "Use the full file name" not in str(err.value)


def test_rewrite_edits_a_flush_left_list_in_place():
    # PyYAML's default dump (what writeback used to write) puts the items flush with `patches:`.
    text = ("feature: demo\n# Kept.\npatches:\n- type: insert_action\n  after: Edit\n  actions:\n"
            "  - a\n  - b\n- type: x\n  field: F\n")
    entries = _entries(text)
    assert _rewrite(text, [entries[0], None]) == text.replace("- type: x\n  field: F\n", "")
    entries[0]["actions"] = ["a"]
    assert _rewrite(text, entries) == text.replace("  - b\n", "")


def test_writeback_falls_back_to_a_whole_rewrite_it_warns_about(repo_copy, caplog):
    """A layout the in-place editor can't follow (flow style) is rewritten whole, with a
    warning, as loadable YAML that keeps the file's quoting and block strings."""
    import yaml
    root, out = repo_copy
    page = out / "flexipages" / "RLM_Quote_Record_Page.flexipage-meta.xml"
    page.write_text(page.read_text(encoding="utf-8").replace(
        "<fieldItem>Record.RLM_Approval_Status__c</fieldItem>", "<fieldItem>Record.Gone__c</fieldItem>"),
        encoding="utf-8")
    patch = root / "templates" / "flexipages" / "patches" / "approvals" / "RLM_Quote_Record_Page.yml"
    data = yaml.safe_load(patch.read_text(encoding="utf-8"))
    patch.write_text(yaml.dump(data, default_flow_style=True, sort_keys=False), encoding="utf-8")
    with caplog.at_level(logging.WARNING):
        assert ux_tool.main([
            "writeback", "--repo-root", str(root), "--output-path", str(out),
            "--name", "RLM_Quote_Record_Page.flexipage-meta.xml", "--apply",
        ]) == 0
    assert "layout not recognised, rewriting the whole file" in caplog.text
    written = patch.read_text(encoding="utf-8")
    loaded = yaml.safe_load(written)
    facet = next(p for p in loaded["patches"] if p["type"] == "add_facet_field" and "Description" not in p["fields"])
    assert facet["after"] == "Gone__c"  # the org's own field stands where the removed one did
    assert "RLM_Approval_Status__c" not in facet["fields"]
    assert "\n  - type:" in written  # block style, items indented like the hand-written files


def test_a_whole_rewrite_keeps_the_files_quoting_and_block_strings():
    from scripts.ux._writeback import _patch_yaml
    import yaml
    original = 'feature: demo\npatches:\n  - type: insert_after_xml\n    after: "Edit"\n'
    data = {"feature": "demo", "patches": [
        {"type": "insert_after_xml", "after": "Delete", "xml": "<a>\n  <b/>\n</a>"}]}
    written = _patch_yaml(data, original)
    assert yaml.safe_load(written) == data
    assert 'after: "Delete"' in written and "type: insert_after_xml" in written
    assert "xml: |" in written


def test_dropping_the_last_entry_keeps_the_comment_above_the_next_top_level_key():
    text = ("feature: demo\npatches:\n  - type: a\n    after: \"X\"\n  - type: b\n    after: \"Y\"\n"
            "# Controls activation.\nfeature_flag: demo\n")
    entries = _entries(text)
    assert _rewrite(text, [entries[0], None]) == text.replace('  - type: b\n    after: "Y"\n', "")


def test_a_quoted_key_entry_is_still_edited_key_by_key():
    text = ('feature: demo\npatches:\n  - "type": insert_action\n    "after": "Edit"\n    actions:\n'
            '      # Why this action is gated.\n      - "Order.First"\n')
    entries = _entries(text)
    entries[0]["after"] = "Delete"
    notes = []
    from scripts.ux._writeback import rewrite_patch_entries
    import yaml
    data = yaml.safe_load(text)
    out = rewrite_patch_entries(text, _entries(text), entries, dict(data, patches=entries), notes)
    assert "# Why this action is gated." in out and '- "Order.First"' in out
    assert yaml.safe_load(out)["patches"][0]["after"] == "Delete" and notes == []


def test_a_comment_that_cannot_be_kept_is_named_not_dropped_silently():
    from scripts.ux._writeback import rewrite_patch_entries
    import yaml
    # A comment inside the value that changes (key level).
    text = ('feature: demo\npatches:\n  - type: insert_action\n    actions:\n      # Gate note.\n'
            '      - "a"\n      - "b"\n')
    entries = _entries(text)
    entries[0]["actions"] = ["a"]
    notes = []
    out = rewrite_patch_entries(text, _entries(text), entries,
                                dict(yaml.safe_load(text), patches=entries), notes)
    assert out is not None and "# Gate note." not in out
    assert len(notes) == 1 and "`actions`" in notes[0] and "were not kept" in notes[0]
    # A flow-style entry, whose keys can't be told apart: the whole entry is rendered.
    text = ('feature: demo\npatches:\n  - {type: insert_action,\n     # Gate note.\n'
            '     actions: ["a"]}\n')
    entries = _entries(text)
    entries[0]["type"] = "insert_action_v2"
    notes = []
    out = rewrite_patch_entries(text, _entries(text), entries,
                                dict(yaml.safe_load(text), patches=entries), notes)
    assert out is not None and len(notes) == 1 and "were not kept" in notes[0]


def test_a_blank_separated_comment_above_the_next_key_survives_dropping_the_last_entry():
    text = ("feature: demo\npatches:\n  - type: a\n    after: \"X\"\n  - type: b\n    after: \"Y\"\n"
            "# Controls activation.\n\nfeature_flag: demo\n")
    entries = _entries(text)
    assert _rewrite(text, [entries[0], None]) == text.replace('  - type: b\n    after: "Y"\n', "")


def test_a_removed_keys_comment_is_named():
    from scripts.ux._writeback import rewrite_patch_entries
    import yaml
    text = ('feature: demo\npatches:\n  - type: insert_action\n    after: "Edit"\n'
            '    # Why the gate exists.\n    visibility:\n      - field: "Record.Status"\n')
    entries = _entries(text)
    del entries[0]["visibility"]
    notes = []
    out = rewrite_patch_entries(text, _entries(text), entries,
                                dict(yaml.safe_load(text), patches=entries), notes)
    assert out is not None and "visibility" not in out
    assert len(notes) == 1 and "removed `visibility`" in notes[0]


def test_an_inline_comment_in_a_changed_value_is_named():
    from scripts.ux._writeback import rewrite_patch_entries
    import yaml
    text = ('feature: demo\npatches:\n  - type: add_facet_field\n    fields:\n'
            '      - "Field_A__c" # Keep for audit\n      - "Field_B__c"\n')
    entries = _entries(text)
    entries[0]["fields"] = ["Field_A__c"]
    notes = []
    out = rewrite_patch_entries(text, _entries(text), entries,
                                dict(yaml.safe_load(text), patches=entries), notes)
    assert out is not None and len(notes) == 1 and "`fields`" in notes[0]


def test_a_hash_inside_a_string_or_block_scalar_is_not_a_comment():
    from scripts.ux._writeback import rewrite_patch_entries
    import yaml
    text = ('feature: demo\npatches:\n  - type: insert_after_xml\n    anchor: "<a># not a comment</a>"\n'
            '    xml: |\n      <b>\n        # content, not a comment\n      </b>\n')
    entries = _entries(text)
    entries[0]["anchor"] = "<a>changed</a>"
    entries[0]["xml"] = "<c/>\n"
    notes = []
    out = rewrite_patch_entries(text, _entries(text), entries,
                                dict(yaml.safe_load(text), patches=entries), notes)
    assert out is not None and notes == []


def test_a_quote_inside_a_plain_word_does_not_hide_a_later_comment():
    from scripts.ux._writeback import _has_comment
    assert _has_comment(["    name: a-'b # rationale\n"])
    assert _has_comment(['    label: Record-"Main" view # keep\n'])
    assert not _has_comment(['    - "a # b"\n', '    ["c # d"]\n'])


def test_a_quoted_key_keeps_its_value_quoted_when_the_value_changes():
    import yaml
    text = ('feature: demo\npatches:\n  - "type": insert_action\n    "after": "Edit"\n'
            '    actions:\n      - "Order.First"\n')
    entries = _entries(text)
    entries[0]["after"] = "Delete"
    out = _rewrite(text, entries)
    assert yaml.safe_load(out)["patches"][0]["after"] == "Delete"
    assert 'after: "Delete"' in out  # the value stays double-quoted, as the file writes it


def test_a_comment_that_ends_a_block_scalar_is_seen_though_deeper_than_its_key():
    from scripts.ux._writeback import _has_comment
    # Shallower than the scalar's content, so YAML reads it as a comment, not xml.
    assert _has_comment(['    xml: |2\n', '          <x/>\n', '     # trailing note\n'])
    assert _has_comment(['    xml: |\n', '          <x/>\n', '      # trailing note\n'])
    # At or below the content indent it is still part of the xml.
    assert not _has_comment(['    xml: |2\n', '          <x/>\n', '      # content\n'])
    assert not _has_comment(['    xml: |\n', '      <x>\n', '        # content\n', '      </x>\n'])


def test_the_bare_name_hint_follows_the_requested_type():
    from scripts.ux._assemble import validate_selection
    with pytest.raises(UxOptionError, match=r"e\.g\. 'Case-Case Layout\.layout-meta\.xml'\."):
        validate_selection("layouts", "Case-Case Layout")
    with pytest.raises(UxOptionError) as err:  # objects has three suffixes: name each
        validate_selection("objects", "Quote")
    assert "'Quote.object-meta.xml'" in str(err.value) and "'Quote.listView-meta.xml'" in str(err.value)
    with pytest.raises(UxOptionError, match=r"e\.g\. 'RLM_Case_Record_Page\.flexipage-meta\.xml'\."):
        validate_selection("flexipages", "RLM_Case_Record_Page", ("flexipages",))
    with pytest.raises(UxOptionError) as err:  # "all" spans seven suffixes: no single guess
        validate_selection("all", "Thing")
    assert "Use the full file name" not in str(err.value)


# ── conditional app navigation patches (todo 435) ──────────────────────────

COLLECTION_CONSOLE = "standard__CollectionConsole.app-meta.xml"
DASHBOARD_TAB = "RLM_Collections_Dashboard"
SPECIALIST_CONSOLE_TAB = "standard-CollectionsConsoleDashboard"  # the platform's tab (todo 259)


def _app_tabs_and_mappings(path):
    root = ET.parse(path).getroot()
    tabs = [t.text for t in root.findall(f"{{{NS}}}tabs")]
    mappings = [m.findtext(f"{{{NS}}}tab") for m in root.findall(f"{{{NS}}}workspaceConfig/{{{NS}}}mappings")]
    return tabs, mappings


def test_default_assembly_puts_the_dashboard_tab_in_the_collections_console(assembled):
    tabs, mappings = _app_tabs_and_mappings(assembled / "applications" / COLLECTION_CONSOLE)
    assert tabs.count(DASHBOARD_TAB) == 1
    assert mappings.count(DASHBOARD_TAB) == 1
    # The template's own entries are kept, and the mapping sits in the platform's order.
    assert "standard-CollectionPlan" in tabs
    assert mappings == sorted(mappings)


def test_dashboard_tab_needs_billing_ui(tmp_path):
    """The tab ships in post_billing_ui: a collections build without billing_ui must not name it."""
    out = _assemble_with(tmp_path, "billing_ui=false")
    tabs, mappings = _app_tabs_and_mappings(out / "applications" / COLLECTION_CONSOLE)
    assert DASHBOARD_TAB not in tabs + mappings
    # The standard Collections Specialist Console tab (todo 259) is the template's own, not billing_ui's.
    assert tabs.count(SPECIALIST_CONSOLE_TAB) == 1
    assert mappings.count(SPECIALIST_CONSOLE_TAB) == 1


def test_default_assembly_keeps_the_specialist_console_tab(assembled):
    tabs, mappings = _app_tabs_and_mappings(assembled / "applications" / COLLECTION_CONSOLE)
    assert tabs.count(SPECIALIST_CONSOLE_TAB) == 1
    assert mappings.count(SPECIALIST_CONSOLE_TAB) == 1


def test_dashboard_tab_patch_is_not_applied_without_the_collections_console(tmp_path):
    out = _assemble_with(tmp_path, "collections=false")
    assert not (out / "applications" / COLLECTION_CONSOLE).exists()
    for app in (out / "applications").iterdir():
        assert DASHBOARD_TAB not in app.read_text(encoding="utf-8")


def _nav_patch(tmp_path, body):
    patch = tmp_path / "App.patch.xml"
    patch.write_text(f'<?xml version="1.0" encoding="UTF-8"?>\n<!-- a - comment -->\n{body}\n', encoding="utf-8")
    return patch


def _console_app(tmp_path):
    app = tmp_path / "App.app-meta.xml"
    app.write_text(
        f'<?xml version="1.0" encoding="UTF-8"?>\n<CustomApplication xmlns="{NS}">'
        "<label>App</label><tabs>standard-Account</tabs><tabs>standard-home</tabs><uiType>Lightning</uiType>"
        "<workspaceConfig><mappings><tab>standard-Account</tab></mappings>"
        "<mappings><tab>standard-home</tab></mappings></workspaceConfig></CustomApplication>",
        encoding="utf-8",
    )
    return app


def test_nav_patch_adds_once_in_order_and_is_idempotent(tmp_path):
    from scripts.ux._assemble import UxAssembler

    app = _console_app(tmp_path)
    patch = _nav_patch(tmp_path, "<tabs>RLM_X</tabs><mappings><tab>RLM_X</tab></mappings>"
                                 "<mappings><tab>standard-Case</tab></mappings>")
    assembler = UxAssembler(_ctx())
    assert assembler._apply_app_nav_patch(app, patch) == ["RLM_X"]
    first = app.read_text(encoding="utf-8")
    assert assembler._apply_app_nav_patch(app, patch) == []
    assert app.read_text(encoding="utf-8") == first

    tabs, mappings = _app_tabs_and_mappings(app)
    assert tabs == ["standard-Account", "standard-home", "RLM_X"]
    # Case-sensitive tab-name order, as the platform retrieves it.
    assert mappings == ["RLM_X", "standard-Account", "standard-Case", "standard-home"]
    root = ET.parse(app).getroot()
    assert [child.tag.rsplit("}", 1)[-1] for child in root][:5] == ["label", "tabs", "tabs", "tabs", "uiType"]


@pytest.mark.parametrize("body", [
    "<actionOverrides><actionName>View</actionName></actionOverrides>",
    "<label>Other</label>",
])
def test_nav_patch_refuses_other_elements(tmp_path, body):
    from scripts.ux._assemble import UxAssembler

    app = _console_app(tmp_path)
    before = app.read_text(encoding="utf-8")
    with pytest.raises(UxError):
        UxAssembler(_ctx())._apply_app_nav_patch(app, _nav_patch(tmp_path, body))
    assert app.read_text(encoding="utf-8") == before


def _app_brand(app):
    """{element: text} of an app's <brand>."""
    return {e.tag.rsplit("}", 1)[-1]: e.text for e in ET.parse(app).getroot().find(f"{{{NS}}}brand")}


def _branded_app(tmp_path):
    app = tmp_path / "App.app-meta.xml"
    app.write_text(
        f'<CustomApplication xmlns="{NS}"><brand><headerColor>#0070D2</headerColor><logo>RLM_X</logo></brand>'
        "<label>App</label></CustomApplication>", encoding="utf-8")
    return app


def test_brand_patch_sets_only_the_values_it_names(tmp_path):
    from scripts.ux._assemble import UxAssembler

    app = _branded_app(tmp_path)
    patch = _nav_patch(tmp_path, "<brand><headerColor>#CC0000</headerColor></brand>")
    UxAssembler(_ctx())._apply_app_action_overrides_patch(app, patch)
    assert _app_brand(app) == {"headerColor": "#CC0000", "logo": "RLM_X"}
    first = app.read_text(encoding="utf-8")
    UxAssembler(_ctx())._apply_app_action_overrides_patch(app, patch)
    assert app.read_text(encoding="utf-8") == first


@pytest.mark.parametrize("body", [
    "<brand><headerColour>#CC0000</headerColour></brand>",
    "<label>Other</label>",
])
def test_app_patch_refuses_what_it_cannot_merge(tmp_path, body):
    from scripts.ux._assemble import UxAssembler

    app = _branded_app(tmp_path)
    before = app.read_text(encoding="utf-8")
    with pytest.raises(UxError):
        UxAssembler(_ctx())._apply_app_action_overrides_patch(app, _nav_patch(tmp_path, body))
    assert app.read_text(encoding="utf-8") == before


def test_badger_changes_the_base_apps_header_color_and_nothing_else(tmp_path):
    name = "RLM_Revenue_Cloud.app-meta.xml"

    def app(*flags):
        out = tmp_path / "-".join(f.replace("=", "") for f in flags)
        return _assemble_with(out, *flags) / "applications" / name

    plain, badger = app("quantumbit=false"), app("quantumbit=false", "badger=true")
    assert _app_brand(badger) == {**_app_brand(plain), "headerColor": "#CC0000"}
    assert badger.read_text(encoding="utf-8").replace("#CC0000", "#0070D2") == plain.read_text(encoding="utf-8")
    # The quantumbit and tso apps keep their color whatever badger says.
    for other in (("quantumbit=true",), ("quantumbit=false", "tso=true")):
        assert app(*other, "badger=true").read_bytes() == app(*other).read_bytes()


def test_nav_patch_mapping_needs_a_console_app(tmp_path):
    from scripts.ux._assemble import UxAssembler

    app = tmp_path / "Std.app-meta.xml"
    app.write_text(f'<CustomApplication xmlns="{NS}"><tabs>standard-Account</tabs></CustomApplication>', encoding="utf-8")
    with pytest.raises(UxError):
        UxAssembler(_ctx())._apply_app_nav_patch(app, _nav_patch(tmp_path, "<mappings><tab>RLM_X</tab></mappings>"))


def test_no_flexipage_ships_from_both_a_bundle_and_templates():
    """A page deployed by a feature bundle (the Collections Dashboard in post_billing_ui, with its
    tab) must not also be assembled into post_ux: two sources would fight over one page."""
    bundled = {
        p.name for p in (REPO_ROOT / "unpackaged").rglob("*.flexipage-meta.xml")
        if "post_ux" not in p.parts
    }
    templated = {p.name for p in (REPO_ROOT / "templates" / "flexipages").rglob("*.flexipage-meta.xml")}
    assert "RLM_Collections_Dashboard.flexipage-meta.xml" in bundled
    assert not bundled & templated


def test_insert_action_blank_visibility_omits_right_value_and_round_trips():
    from scripts.ux._patch_ops import PagePair, refresh_insert_action, _apply_insert_action
    import logging
    import xml.etree.ElementTree as ET

    entry = {"name": "Blank", "visibility": [{"field": "Record.Parent.Name", "operator": "EQUAL", "value": ""}]}
    root = _actions_page(_action("Edit"))
    _apply_insert_action(root, {"after": "Edit", "actions": [entry]}, logging.getLogger("t"))
    xml = ET.tostring(root, encoding="unicode")
    assert "{!Record.Parent.Name}" in xml and "rightValue" not in xml
    # An org page with the blank rule reads back as the same patch entry.
    out = refresh_insert_action({"actions": [entry]}, PagePair(root, root))["actions"]
    assert out == [entry]


def test_insert_action_null_visibility_value_is_blank_not_none():
    from scripts.ux._patch_ops import _apply_insert_action
    import logging
    import xml.etree.ElementTree as ET

    entry = {"name": "Nul", "visibility": [{"field": "Record.Parent.Name", "operator": "EQUAL", "value": None}]}
    root = _actions_page(_action("Edit"))
    _apply_insert_action(root, {"after": "Edit", "actions": [entry]}, logging.getLogger("t"))
    xml = ET.tostring(root, encoding="unicode")
    assert "None" not in xml and "rightValue" not in xml


# --- every flag combination: no page, facet or patch anchor is missing ---------------------------

#: Pages whose ``feedTabContent`` facet comes from the platform page they extend (parentFlexiPage),
#: not from their own file. They have shipped and deployed this way on every build.
INHERITED_FACETS = {("RLM_Opportunity_Record_Page", "feedTabContent"), ("RLM_Case_Record_Page", "feedTabContent")}

#: The component properties that hold the name of a facet.
FACET_PROPERTIES = {"body", "columns", "tabs", "accordionSections"}


def _dangling_references(out):
    """What the assembled metadata names and nothing defines: a page an app or object opens (or its
    utility bar) that is not in the output, and a facet a page uses that the page does not define."""
    found = set()
    pages = {p.name.split(".")[0] for p in (out / "flexipages").glob("*.xml")}
    for path in out.rglob("*.xml"):
        root, name = ET.parse(path).getroot(), path.name.split(".")[0]
        for override in root.iter(f"{{{NS}}}actionOverrides"):
            page = override.findtext(f"{{{NS}}}content")
            if (override.findtext(f"{{{NS}}}type") or "").lower() == "flexipage" and page not in pages:
                found.add((name, page))
        found |= {(name, bar.text) for bar in root.iter(f"{{{NS}}}utilityBar") if bar.text not in pages}
        if path.parent.name != "flexipages":
            continue
        defined = [r.findtext(f"{{{NS}}}name") for r in root.iter(f"{{{NS}}}flexiPageRegions")]
        assert len(defined) == len(set(defined)), f"{path.name} defines a region twice"
        used = {v.text for v in root.iter(f"{{{NS}}}value") if (v.text or "").startswith("Facet-")}
        used |= {p.findtext(f"{{{NS}}}value") for p in root.iter(f"{{{NS}}}componentInstanceProperties")
                 if p.findtext(f"{{{NS}}}name") in FACET_PROPERTIES}
        found |= {(name, facet) for facet in used - {None} - set(defined)}
    return found - INHERITED_FACETS


#: Each flag that changes a page or an app, against its default. Left out, because the app or
#: another flag's page names what the flag ships whatever quantumbit says (a conflict between
#: flags, todo 616): ``billing=false``, and ``tso=true`` with ``payments=false``.
PAGE_FLAG_CHANGES = [
    (), ("tso=true",), ("payments=false",), ("billing_ui=false",), ("prm=false",), ("prm_pricing=false",),
    ("approvals=false",), ("utils=false",), ("docgen=false",), ("collections=false",), ("constraints=false",),
    ("rates=false",), ("guidedselling=true",), ("large_stx=true",), ("large_stx=true", "utils=false"),
    ("payments=false", "prm=false"), ("payments=false", "billing_ui=false"),
    ("personas=false",), ("asset_lifecycle_actions=true",), ("qbrix=true",), ("asset_lifecycle_actions=true", "qbrix=true"), ("badger=true", "mfg_core=true"),
    ("mfg_core=true", "clm=false"), ("mfg_core=true", "tso=true"), ("mfg_core=true", "payments=false"),
    ("mfg_core=true", "mfg_rebates=true", "mfg_aaf=true"), ("mfg_core=true", "mfg_rebates=true", "mfg_aaf=true", "tso=true"),
]


@pytest.mark.parametrize("quantumbit", ["true", "false"])
@pytest.mark.parametrize("changes", PAGE_FLAG_CHANGES, ids=lambda c: ",".join(c) or "defaults")
def test_every_page_and_facet_named_is_assembled(tmp_path, caplog, quantumbit, changes):
    out = _assemble_with(tmp_path, f"quantumbit={quantumbit}", *changes)
    assert _dangling_references(out) == set()
    # A patch whose anchor is missing only warns: its content is left off, or its regions come last.
    assert [r.getMessage() for r in caplog.records if r.levelname == "WARNING"] == []


def test_the_dangling_check_sees_a_missing_page_and_facet(tmp_path):
    out = _assemble_with(tmp_path)
    account = out / "flexipages" / "RLM_Account_Record_Page.flexipage-meta.xml"
    facet = "Facet-2f95b3e5-6e75-47de-bc77-230fb17aac4d"
    account.write_text(account.read_text(encoding="utf-8").replace(f"<name>{facet}</name>", "<name>Facet-x</name>"),
                       encoding="utf-8")
    (out / "flexipages" / "RLM_Home_Page_Default.flexipage-meta.xml").unlink()
    assert _dangling_references(out) == {
        ("RLM_Account_Record_Page", facet), ("RLM_Revenue_Cloud", "RLM_Home_Page_Default")}


ASSET_PAGE = "RLM_Asset_Record_Page.flexipage-meta.xml"
ASSET_LIFECYCLE = ["Asset.RLM_AmendAsset", "Asset.RLM_RenewAsset", "Asset.RLM_CancelAsset"]
QBRIX_REMOVED = {"Global.NewOpportunity", "Global.NewCase", "Global.NewLead", "Share"}


def _asset_actions(tmp_path, *changes):
    return _action_names(ET.parse(_assemble_with(tmp_path, *changes) / "flexipages" / ASSET_PAGE).getroot())


def test_the_asset_page_keeps_the_standard_actions_by_default(tmp_path):
    actions = _asset_actions(tmp_path)
    assert QBRIX_REMOVED <= set(actions)
    assert not set(ASSET_LIFECYCLE) & set(actions)


@pytest.mark.parametrize("lifecycle", ["true", "false"])
@pytest.mark.parametrize("qbrix", ["true", "false"])
def test_the_asset_page_flags_work_without_each_other(tmp_path, lifecycle, qbrix):
    """qbrix only takes four standard actions off; asset_lifecycle_actions only adds its three after Edit."""
    expected = _asset_actions(tmp_path / "base")
    if qbrix == "true":
        expected = [a for a in expected if a not in QBRIX_REMOVED]
    if lifecycle == "true":
        at = expected.index("Edit") + 1
        expected[at:at] = ASSET_LIFECYCLE
    assert _asset_actions(tmp_path / "out", f"asset_lifecycle_actions={lifecycle}", f"qbrix={qbrix}") == expected


@pytest.mark.parametrize("lifecycle", ["true", "false"])
def test_writeback_puts_the_actions_qbrix_removed_back_in_the_base_page(repo_copy, lifecycle):
    """A page taken from an org built with qbrix must not take the four actions off every other build."""
    root, out = repo_copy
    flags = ["--flag", "qbrix=true", "--flag", f"asset_lifecycle_actions={lifecycle}"]
    where = ["--repo-root", str(root), "--output-path", str(out)]
    assert ux_tool.main(["assemble", *where, *flags]) == 0
    write_org_state(out, (f.name for f in (out / "flexipages").iterdir()))
    before = _snapshot(root)
    assert ux_tool.main(["writeback", "--apply", *where, *flags]) == 0
    assert _snapshot(root) == before


ACCOUNT_PAGE = "RLM_Account_Record_Page.flexipage-meta.xml"


@pytest.mark.parametrize("extra", [(), ("quantumbit=false",), ("quantumbit=false", "payments=false")])
def test_the_account_page_gets_partner_info_and_the_statement_action(tmp_path, extra):
    path = _assemble_with(tmp_path, *extra) / "flexipages" / ACCOUNT_PAGE
    text = path.read_text(encoding="utf-8")
    assert text.count("<value>GenerateStatementOfAccount</value>") == 1
    assert text.count("<fieldItem>Record.RLM_Primary_Reseller__c</fieldItem>") == 1
    region = next(r for r in ET.parse(path).getroot().iter(f"{{{NS}}}flexiPageRegions")
                  if r.findtext(f"{{{NS}}}name") == "feedTabContent")
    ids = [i.text for i in region.iter(f"{{{NS}}}identifier")]
    assert ids.index("flexipage_fieldSection_partner_info") == ids.index("flexipage_fieldSection2") + 1


@pytest.mark.parametrize("changes", [(), ("quantumbit=false",), ("badger=true",), ("prm_pricing=false", "utils=false")],
                         ids=lambda c: ",".join(c) or "defaults")
def test_the_account_page_shows_each_field_once(tmp_path, changes):
    text = (_assemble_with(tmp_path, *changes) / "flexipages" / ACCOUNT_PAGE).read_text(encoding="utf-8")
    fields = re.findall(r"<fieldItem>([^<]+)</fieldItem>", text)
    assert "Record.ParentId" in fields
    assert sorted({f for f in fields if fields.count(f) > 1}) == []


def test_the_account_page_has_one_source():
    assert [p.parent.name for p in (REPO_ROOT / "templates" / "flexipages").rglob(ACCOUNT_PAGE)] == ["base"]


@pytest.mark.parametrize("changes", [
    (), ("badger=true",), ("payments=false",), ("billing_ui=false",), ("utils=false",), ("prm_pricing=false",),
    ("large_stx=true",), ("payments=false", "billing_ui=false", "utils=false"),
], ids=lambda c: ",".join(c) or "defaults")
def test_every_brand_gets_the_same_account_page(tmp_path, changes):
    """The quantumbit flag is the brand only, and nothing on this page is part of it."""
    pages = [(_assemble_with(tmp_path / brand, f"quantumbit={brand}", *changes) / "flexipages" / ACCOUNT_PAGE)
             .read_bytes() for brand in ("true", "false")]
    assert pages[0] == pages[1]


@pytest.mark.parametrize("quantumbit", ["true", "false"])
def test_the_account_pages_payments_tab_needs_payments(tmp_path, quantumbit):
    titles = {}
    for value in ("true", "false"):
        page = _assemble_with(tmp_path / value, f"quantumbit={quantumbit}", f"payments={value}") / "flexipages" / ACCOUNT_PAGE
        titles[value] = [t for t, _ in _tabs_and_components(page, "Facet-18f1cfe0-87f9-4da4-ad41-68ced4e4b95d")]
        assert ("runtime_payments:savedPaymentMethod" in _component_names(page)) == (value == "true")
        assert ("<value>SavedPaymentMethods</value>" in page.read_text(encoding="utf-8")) == (value == "true")
    assert titles == {"true": ["Invoices", "Payments"], "false": ["Invoices"]}


PAYMENTS_FACET = "Facet-9cdceed0"


def _edit_billing_sub_tabs(out, edit):
    """Change the Account page's list of Billing sub-tabs as a user would in the org."""
    from scripts.ux._xml import write_xml

    page = out / "flexipages" / ACCOUNT_PAGE
    root = ET.parse(page).getroot()

    def tab(region, identifier):
        return next((i for i in region.findall(f"{{{NS}}}itemInstances")
                     if i.findtext(f"{{{NS}}}componentInstance/{{{NS}}}identifier") == identifier), None)
    region = next(r for r in root.iter(f"{{{NS}}}flexiPageRegions") if tab(r, "flexipage_tab7") is not None)
    edit(root, region, tab(region, "flexipage_tab5"), tab(region, "flexipage_tab7"))
    write_xml(root, page)


def _payments_facet_uses(out):
    text = (out / "flexipages" / ACCOUNT_PAGE).read_text(encoding="utf-8")
    return text.count(f"<name>{PAYMENTS_FACET}"), text.count(f"<value>{PAYMENTS_FACET}")


def _remove_region(page, prefix):
    region = next(r for r in page.findall(f"{{{NS}}}flexiPageRegions")
                  if (r.findtext(f"{{{NS}}}name") or "").startswith(prefix))
    page.remove(region)
    return region


def _edit_payments_list(page):
    facet = next(r for r in page if (r.findtext(f"{{{NS}}}name") or "").startswith(PAYMENTS_FACET))
    next(v for p in facet.iter(f"{{{NS}}}componentInstanceProperties")
         if p.findtext(f"{{{NS}}}name") == "parentFieldApiName"
         for v in p.findall(f"{{{NS}}}value")).text = "Account.OrgEdit"


@pytest.mark.parametrize("edit", ["no invoices", "no invoices or its facet", "a facet between", "list edited"])
def test_apply_drift_keeps_the_payments_facet_when_its_neighbors_change(repo_copy, edit):
    """The patch finds its facet by name, whatever the org put, moved or removed
    around it. Losing it would leave a tab that points at nothing."""
    root, out = repo_copy

    def change(page, region, invoices, payments):
        if "no invoices" in edit:
            region.remove(invoices)
        if "its facet" in edit:
            _remove_region(page, "Facet-19bf466d")
        if edit == "a facet between":
            facet = _remove_region(page, PAYMENTS_FACET)
            extra = copy.deepcopy(region)
            for item in extra.findall(f"{{{NS}}}itemInstances"):
                extra.remove(item)
            extra.find(f"{{{NS}}}name").text = "Facet-new"
            at = list(page).index(region)
            page.insert(at, facet)
            page.insert(at, extra)
        if "list edited" in edit:
            _edit_payments_list(page)
    _edit_billing_sub_tabs(out, change)
    # A new order of regions is reported, not written back.
    assert _apply_drift(root, out) == (ux_tool.EXIT_DRIFT if edit == "a facet between" else 0)
    assert _payments_facet_uses(out) == (1, 1)
    page = (out / "flexipages" / ACCOUNT_PAGE).read_text(encoding="utf-8")
    assert page.count("<name>Facet-new</name>") == (edit == "a facet between")
    assert page.count("Account.OrgEdit") == ("list edited" in edit)


@pytest.mark.parametrize("edit, entry", [
    ("payments first", "before_identifier: flexipage_tab5"), ("a tab between", "after_identifier: org_tab"),
    ("list edited and payments first", "before_identifier: flexipage_tab5")])
def test_writeback_keeps_the_place_of_the_payments_tab(repo_copy, edit, entry):
    """Its patch puts it after Invoices. When the org has it elsewhere, the entry names its new neighbor."""
    root, out = repo_copy

    def change(page, region, invoices, payments):
        if "payments first" in edit:
            region.remove(payments)
            region.insert(list(region).index(invoices), payments)
        else:
            tab = copy.deepcopy(invoices)
            tab.find(f"{{{NS}}}componentInstance/{{{NS}}}identifier").text = "org_tab"
            region.insert(list(region).index(payments), tab)
        if "list edited" in edit:
            _edit_payments_list(page)
    _edit_billing_sub_tabs(out, change)
    org = _shapes(ET.parse(out / "flexipages" / ACCOUNT_PAGE).getroot())
    assert _apply_drift(root, out) == 0
    assert _shapes(ET.parse(out / "flexipages" / ACCOUNT_PAGE).getroot()) == org
    patch = root / "templates/flexipages/patches/payments/RLM_Account_Record_Page.yml"
    assert entry in patch.read_text(encoding="utf-8")


@pytest.mark.parametrize("flag, page, facet", [
    ("payments", "RLM_Account_Record_Page", "Facet-19bf466d"), ("utils", "RLM_Account_Record_Page", "Facet-j73ebqrdv3")])
def test_a_patch_keeps_its_regions_when_an_org_without_its_feature_removed_the_anchor(tmp_path, flag, page, facet):
    """The write-back of that org does not touch the patch of a flag that is off."""
    from scripts.ux._xml import write_xml

    base = tmp_path / "repo"
    base.mkdir()
    shutil.copytree(REPO_ROOT / "templates", base / "templates")
    shutil.copy2(REPO_ROOT / "cumulusci.yml", base / "cumulusci.yml")
    out, off = base / "out", ["--flag", f"{flag}=false"]
    paths = ["--repo-root", str(base), "--output-path", str(out)]
    assert ux_tool.main(["assemble", *paths, *off]) == 0
    write_org_state(out, (f.name for f in (out / "flexipages").iterdir()))
    path = out / "flexipages" / f"{page}.flexipage-meta.xml"
    root = ET.parse(path).getroot()
    removed = _remove_region(root, facet)
    region, tab = _with_component(root, lambda c: removed.findtext(f"{{{NS}}}name") in (
        v.text for v in c.iter(f"{{{NS}}}value")))
    region.remove(tab)
    write_xml(root, path)
    assert ux_tool.main(["apply-drift", *paths, *off]) == 0
    assert ux_tool.main(["assemble", *paths]) == 0
    assert not [found for found in _dangling_references(out) if found[0] == page]


SETTLEMENT_CARD = "runtime_revenue_invoice_settlement_settlementAndAdjustments"
BILLING_PERMISSIONS = ["RecoveryAPIUser", "CreditMemoAPIUser", "InvoiceOrErrorRecoveryAPI",
                       "DynamicCommonOrchestratorUser", "ViewAllData"]


def _settlement_card(path):
    page = ET.parse(path).getroot()
    return page, next(c for c in page.iter(f"{{{NS}}}componentInstance")
                      if c.findtext(f"{{{NS}}}identifier") == SETTLEMENT_CARD)


@pytest.mark.parametrize("changes, ruled", [
    ((), True), ("quantumbit=false billing_ui=false personas=false".split(), True), (("billing=false",), False)],
    ids=["defaults", "brand, billing_ui and personas off", "billing off"])
def test_the_settlement_card_asks_for_a_billing_permission(tmp_path, changes, ruled):
    """Any one of them shows the card: a user without them cannot read invoices, and it never finishes loading."""
    page, card = _settlement_card(_assemble_with(tmp_path, *changes) / "flexipages" / ACCOUNT_PAGE)
    rules = card.findall(f"{{{NS}}}visibilityRule")
    assert len(rules) == ruled
    if ruled:
        assert rules[0].findtext(f"{{{NS}}}booleanFilter") == " OR ".join(
            str(n + 1) for n in range(len(BILLING_PERMISSIONS)))
        assert [[c.findtext(f"{{{NS}}}{tag}") for tag in ("leftValue", "operator", "rightValue")]
                for c in rules[0].iter(f"{{{NS}}}criteria")] == [
            [f"{{!$Permission.StandardPermission.{name}}}", "EQUAL", "true"] for name in BILLING_PERMISSIONS]


@pytest.mark.parametrize("edit, code, changed", [
    ("a list beside it removed", 0, ["base"]), ("rule taken off", 0, ["patches/billing"]), ("rule edited", 2, []),
    ("card removed", 0, ["base", "patches/billing"]), ("card renamed", 2, [])])
def test_writeback_of_the_settlement_cards_rule(repo_copy, caplog, edit, code, changed):
    from scripts.ux._xml import write_xml

    root, out = repo_copy
    path = out / "flexipages" / ACCOUNT_PAGE
    page, card = _settlement_card(path)
    rule = card.find(f"{{{NS}}}visibilityRule")
    if edit == "rule taken off":
        card.remove(rule)
    elif edit == "card removed":
        region, item = _with_component(page, lambda c: c is card)
        region.remove(item)
    elif edit == "card renamed":
        card.find(f"{{{NS}}}identifier").text = "org_card"
    elif edit == "rule edited":
        rule.find(f"{{{NS}}}criteria/{{{NS}}}leftValue").text = "{!$Permission.StandardPermission.ModifyAllData}"
    else:
        region, other = _with_component(page, lambda c: c.findtext(f"{{{NS}}}identifier") == "lst_dynamicRelatedList12")
        region.remove(other)
    write_xml(page, path)
    before = _snapshot(root)
    assert _apply_drift(root, out) == code
    after = _snapshot(root)
    assert [str(p.parent.relative_to("templates/flexipages")) for p in before if after.get(p) != before[p]] == changed
    if code:
        assert f"billing: insert XML after <identifier>{SETTLEMENT_CARD}</identifier>" in caplog.text
    elif edit == "card removed":
        assert SETTLEMENT_CARD not in path.read_text(encoding="utf-8")
    else:
        _, card = _settlement_card(path)
        assert (card.find(f"{{{NS}}}visibilityRule") is None) == (edit == "rule taken off")


def test_writeback_beside_the_parent_account_field_leaves_it_there_once(repo_copy):
    """The second Parent Account stood first in the column that also has the owner and the site."""
    from scripts.ux._xml import write_xml

    root, out = repo_copy
    template = root / "templates/flexipages/base" / ACCOUNT_PAGE
    before = template.read_text(encoding="utf-8")
    path = out / "flexipages" / ACCOUNT_PAGE
    page = ET.parse(path).getroot()
    region, site = next((r, i) for r in page.iter(f"{{{NS}}}flexiPageRegions") for i in r
                        if i.findtext(f"{{{NS}}}fieldInstance/{{{NS}}}fieldItem") == "Record.Site")
    region.remove(site)
    write_xml(page, path)
    assert _apply_drift(root, out) == 0
    after = template.read_text(encoding="utf-8")
    assert after.count("<fieldItem>Record.ParentId</fieldItem>") == 1
    gone = [line for line in difflib.ndiff(before.splitlines(), after.splitlines()) if line[0] in "+-"]
    assert len(gone) == 10 and all(line[0] == "-" for line in gone)  # the site field, and nothing else


def test_apply_drift_drops_the_payments_tab_the_org_removed(repo_copy):
    """The tabs other patches add are not taken for this one under a new name."""
    root, out = repo_copy

    def change(page, region, invoices, payments):
        region.remove(payments)
        _remove_region(page, PAYMENTS_FACET)
    _edit_billing_sub_tabs(out, change)
    assert _apply_drift(root, out) == 0
    assert _payments_facet_uses(out) == (0, 0)
    assert not (root / "templates/flexipages/patches/payments/RLM_Account_Record_Page.yml").exists()


@pytest.mark.parametrize("page, tab", [
    ("RLM_Account_Record_Page", "flexipage_tab11"), ("RLM_Account_Record_Page", "flexipage_tab4"),
    ("RLM_Asset_Record_Page", "flexipage_tab2"), ("RLM_Asset_Record_Page", "flexipage_tab_usage_data")])
def test_apply_drift_writes_back_a_tab_deleted_beside_a_patch(repo_copy, page, tab):
    """The first of each page's two is the tab a patch's regions come after; the
    second is one of several tabs that patches add."""
    from scripts.ux._xml import write_xml

    root, out = repo_copy
    path = out / "flexipages" / f"{page}.flexipage-meta.xml"
    tree = ET.parse(path).getroot()
    region, item = next(
        (r, i) for r in tree.iter(f"{{{NS}}}flexiPageRegions") for i in r.findall(f"{{{NS}}}itemInstances")
        if i.findtext(f"{{{NS}}}componentInstance/{{{NS}}}identifier") == tab)
    region.remove(item)
    _remove_region(tree, next(p.findtext(f"{{{NS}}}value") for p in item.iter(f"{{{NS}}}componentInstanceProperties")
                              if p.findtext(f"{{{NS}}}name") == "body"))
    write_xml(tree, path)
    assert _apply_drift(root, out) != ux_tool.EXIT_ERROR
    assert f"<identifier>{tab}</identifier>" not in path.read_text(encoding="utf-8")
    assert not [found for found in _dangling_references(out) if found[0] == page]


def test_apply_drift_tells_a_removed_field_section_from_another_one(repo_copy):
    """The org removed Partner Info, which a patch adds, and added a section of its own."""
    from scripts.ux._xml import write_xml

    root, out = repo_copy
    path = out / "flexipages" / ACCOUNT_PAGE
    page = ET.parse(path).getroot()
    region, item = _with_component(page, lambda c: "Partner Info" in (v.text for v in c.iter(f"{{{NS}}}value")))
    own = next(p for p in item.iter(f"{{{NS}}}componentInstanceProperties") if p.findtext(f"{{{NS}}}name") == "columns")
    columns = own.findtext(f"{{{NS}}}value")
    item.find(f"{{{NS}}}componentInstance/{{{NS}}}identifier").text = "org_section"
    own.find(f"{{{NS}}}value").text = "Facet-org"
    facet = _remove_region(page, columns)
    for child in facet.findall(f"{{{NS}}}itemInstances"):
        value = child.findtext(f"{{{NS}}}componentInstance/{{{NS}}}componentInstanceProperties/{{{NS}}}value") or ""
        if value.startswith("Facet-"):
            _remove_region(page, value)
        facet.remove(child)
    facet.find(f"{{{NS}}}name").text = "Facet-org"
    page.insert(0, facet)
    write_xml(page, path)
    assert _apply_drift(root, out) != ux_tool.EXIT_ERROR
    text = path.read_text(encoding="utf-8")
    assert text.count("<identifier>org_section<") == 1 and f"<name>{columns}<" not in text


@pytest.mark.parametrize("addition", ["visibilityRule", "list property"])
def test_apply_drift_aborts_when_the_payments_tab_got_what_its_patch_cannot_hold(repo_copy, addition):
    """Dropped, a tab the org shows to some users would be shown to everyone."""
    root, out = repo_copy
    xml = ("<visibilityRule><criteria><leftValue>{!$User.Profile.Name}</leftValue><operator>EQUAL</operator>"
           "<rightValue>System Administrator</rightValue></criteria></visibilityRule>" if addition == "visibilityRule" else
           "<componentInstanceProperties><name>x</name><valueList><valueListItems><value>y</value></valueListItems>"
           "</valueList></componentInstanceProperties>")

    def change(page, region, invoices, payments):
        payments.find(f"{{{NS}}}componentInstance").extend(ET.fromstring(f'<w xmlns="{NS}">{xml}</w>'))
    _edit_billing_sub_tabs(out, change)
    before = _snapshot(root)
    assert _apply_drift(root, out) == ux_tool.EXIT_ERROR
    assert _snapshot(root) == before


def _with_component(page, match):
    """The region and item of the first component ``match`` accepts."""
    return next((r, i) for r in page.iter(f"{{{NS}}}flexiPageRegions") for i in r.findall(f"{{{NS}}}itemInstances")
                for c in i.findall(f"{{{NS}}}componentInstance") if match(c))


@pytest.mark.parametrize("component", ["rlm_usage_uploader", "Billing Profiles"])
def test_apply_drift_aborts_when_the_org_moved_something_into_the_payments_tab(repo_copy, component):
    """From another feature's patch, or from the template: written back, it would
    be part of payments, and gone (or there twice) under other flags."""
    root, out = repo_copy

    def change(page, region, invoices, payments):
        source, item = _with_component(page, lambda c: component in (
            c.findtext(f"{{{NS}}}identifier"), *(v.text for v in c.iter(f"{{{NS}}}value"))))
        source.remove(item)
        facet = next(r for r in page if (r.findtext(f"{{{NS}}}name") or "").startswith(PAYMENTS_FACET))
        facet.insert(0, item)
    _edit_billing_sub_tabs(out, change)
    before = _snapshot(root)
    assert _apply_drift(root, out) == ux_tool.EXIT_ERROR
    assert _snapshot(root) == before


def test_writeback_aborts_when_the_org_moved_a_patched_field_into_another_patchs_tab(tmp_path):
    """Renewal Quantity comes with its own flag: in the patch of utils, a build without it would name it."""
    from scripts.ux._xml import write_xml

    flag = "asset_lifecycle_actions=true"
    base = tmp_path / "repo"
    base.mkdir()
    shutil.copytree(REPO_ROOT / "templates", base / "templates")
    shutil.copy2(REPO_ROOT / "cumulusci.yml", base / "cumulusci.yml")
    paths = ["--repo-root", str(base), "--output-path", str(base / "out"), "--flag", flag]
    assert ux_tool.main(["assemble", *paths]) == 0
    write_org_state(base / "out", (f.name for f in (base / "out/flexipages").iterdir()))
    path = base / "out/flexipages/RLM_Asset_Record_Page.flexipage-meta.xml"
    root = ET.parse(path).getroot()
    source, item = next((r, i) for r in root.iter(f"{{{NS}}}flexiPageRegions") for i in r.findall(f"{{{NS}}}itemInstances")
                        if i.findtext(f"{{{NS}}}fieldInstance/{{{NS}}}fieldItem") == "Record.RLM_Renewal_Quantity__c")
    source.remove(item)
    target, _ = _with_component(root, lambda c: c.findtext(f"{{{NS}}}identifier") == "c_rlmUsageUploader")
    target.insert(0, item)
    write_xml(root, path)
    before = _snapshot(base)
    assert ux_tool.main(["writeback", "--apply", *paths]) == ux_tool.EXIT_ERROR
    assert _snapshot(base) == before


@pytest.mark.parametrize("nested", ["the template's list", "nothing yet"])
def test_apply_drift_aborts_when_the_org_put_a_tab_set_into_the_payments_tab(repo_copy, nested):
    """Its own region is not the patch's: it would stay in the template, with
    what is in it, and no page without payments would show it."""
    root, out = repo_copy

    def change(page, region, invoices, payments):
        facet = next(r for r in page if (r.findtext(f"{{{NS}}}name") or "").startswith(PAYMENTS_FACET))
        tabs = copy.deepcopy(payments)
        tabs.find(f"{{{NS}}}componentInstance/{{{NS}}}identifier").text = "org_tabset"
        next(p for p in tabs.iter(f"{{{NS}}}componentInstanceProperties")
             if p.findtext(f"{{{NS}}}name") == "body").find(f"{{{NS}}}value").text = "Facet-org"
        facet.insert(0, tabs)
        own = copy.deepcopy(facet)
        for item in own.findall(f"{{{NS}}}itemInstances"):
            own.remove(item)
        own.find(f"{{{NS}}}name").text = "Facet-org"
        if nested != "nothing yet":
            source, item = _with_component(page, lambda c: "Billing Profiles" in (v.text for v in c.iter(f"{{{NS}}}value")))
            source.remove(item)
            own.insert(0, item)
        page.insert(0, own)
    _edit_billing_sub_tabs(out, change)
    before = _snapshot(root)
    assert _apply_drift(root, out) == ux_tool.EXIT_ERROR
    assert _snapshot(root) == before


@pytest.mark.parametrize("own", [True, False])
def test_apply_drift_with_a_related_list_of_the_orgs_own(repo_copy, own):
    """On the Payments tab it joins that patch; elsewhere, with the Payments tab
    removed, it is not taken for that tab's list under a new identifier."""
    root, out = repo_copy

    def change(page, region, invoices, payments):
        facet = next(r for r in page if (r.findtext(f"{{{NS}}}name") or "").startswith(PAYMENTS_FACET))
        item = next(i for i in facet.findall(f"{{{NS}}}itemInstances")
                    if i.findtext(f"{{{NS}}}componentInstance/{{{NS}}}componentName") == "lst:dynamicRelatedList")
        extra = copy.deepcopy(item)
        extra.find(f"{{{NS}}}componentInstance/{{{NS}}}identifier").text = "org_cases"
        next(p for p in extra.iter(f"{{{NS}}}componentInstanceProperties")
             if p.findtext(f"{{{NS}}}name") == "relatedListApiName").find(f"{{{NS}}}value").text = "Cases"
        if own:
            facet.insert(1, extra)
            return
        next(r for r in page if r.findtext(f"{{{NS}}}name", "").startswith("Facet-19bf466d")).insert(0, extra)
        region.remove(payments)
        page.remove(facet)
    _edit_billing_sub_tabs(out, change)
    assert _apply_drift(root, out) == 0
    assert _payments_facet_uses(out) == ((1, 1) if own else (0, 0))
    assert (out / "flexipages" / ACCOUNT_PAGE).read_text(encoding="utf-8").count("<identifier>org_cases<") == 1


def test_apply_drift_aborts_when_the_org_renamed_the_payments_tab(repo_copy):
    """It still shows the patch's facet: written back, it would be in the page twice."""
    root, out = repo_copy

    def change(page, region, invoices, payments):
        payments.find(f"{{{NS}}}componentInstance/{{{NS}}}identifier").text = "flexipage_tab_renamed"
    _edit_billing_sub_tabs(out, change)
    before = _snapshot(root)
    assert _apply_drift(root, out) == ux_tool.EXIT_ERROR
    assert _snapshot(root) == before


def test_the_sales_representative_profile_has_a_layout_for_price_books_and_contacts(tmp_path):
    """Without one, a flow's lookup to either shows the user an error."""
    profile = _assemble_with(tmp_path, "personas=true") / "profiles" / "RLM Sales Representative.profile-meta.xml"
    layouts = {e.text for e in ET.parse(profile).getroot().iter(f"{{{NS}}}layout")}
    assert {"Pricebook2-Price Book Layout", "Contact-Contact Layout"} <= layouts


def _tabs_and_components(page, facet):
    """``(title, [(component, properties), ...])`` of each tab in a facet, in order."""
    regions = {r.findtext(f"{{{NS}}}name"): r for r in ET.parse(page).getroot().iter(f"{{{NS}}}flexiPageRegions")}

    def items(name):
        for comp in regions[name].iter(f"{{{NS}}}componentInstance"):
            yield comp.findtext(f"{{{NS}}}componentName"), {
                p.findtext(f"{{{NS}}}name"): p.findtext(f"{{{NS}}}value")
                for p in comp.findall(f"{{{NS}}}componentInstanceProperties")}
    return [(props["title"], list(items(props["body"]))) for _, props in items(facet)]


@pytest.mark.parametrize("utils", ["true", "false"])
def test_the_account_pages_usage_tabs(tmp_path, utils):
    """The two tool tabs only with utils."""
    page = _assemble_with(tmp_path, "quantumbit=false", f"utils={utils}") / "flexipages" / ACCOUNT_PAGE
    assert "Usage" in [title for title, _ in _tabs_and_components(page, "maintabs")]
    tools = ["Add Usage", "View Usage"] if utils == "true" else []
    titles = [t for t, _ in _tabs_and_components(page, "Facet-b6e1b7dc-8d41-4f78-9daf-82e6d2a73892")]
    assert titles == ["Wallets", "Rates & Grants", "Policies"] + tools


@pytest.mark.parametrize("extra", [(), ("quantumbit=false",), ("mfg_core=true", "quantumbit=false"), ("tso=true",)])
def test_the_contract_page_lists_the_contracts_files_last(tmp_path, extra):
    """No other list on the page shows the contract's files. The list needs its entry in the layout too."""
    out = _assemble_with(tmp_path, *extra)
    page = out / "flexipages" / "RLM_Contract_Record_Page.flexipage-meta.xml"
    related = dict(_tabs_and_components(page, "maintabs"))["Standard.Tab.relatedLists"]
    name, props = related[-1]
    assert (name, props["relatedListApiName"], props["parentFieldApiName"]) == (
        "force:relatedListSingleContainer", "CombinedAttachments", "Contract.Id")
    assert _page_values(out, "RLM_Contract_Record_Page").count("CombinedAttachments") == 1
    layout = ET.parse(out / "layouts" / "Contract-RLM Contract Layout.layout-meta.xml").getroot()
    assert "RelatedNoteList" in [e.text for e in layout.iter(f"{{{NS}}}relatedList")]


def test_the_app_opens_the_same_quote_page_with_and_without_quantumbit(tmp_path):
    for value in ("true", "false"):
        out = _assemble_with(tmp_path / value, f"quantumbit={value}")
        root = ET.parse(out / "applications" / "RLM_Revenue_Cloud.app-meta.xml").getroot()
        assert ["RLM_Quote_Record_Page"] == [
            o.findtext(f"{{{NS}}}content") for o in root.iter(f"{{{NS}}}actionOverrides")
            if o.findtext(f"{{{NS}}}pageOrSobjectType") == "Quote"]
        assert root.findtext(f"{{{NS}}}brand/{{{NS}}}logo") == "RLM_Brand_Logo_Square"


# --- the manufacturing parts of the pages and the app (mfg_core) ----------------------------------

MAIN_APP = "RLM_Revenue_Cloud.app-meta.xml"
AGREEMENT_PAGE = "RLM_MFG_Sales_Agreement_Record_Page"
#: What mfg_core may change in an assembly, by path. Everything else is byte for byte the same.
MFG_FILES = {f"flexipages/RLM_{name}_Record_Page.flexipage-meta.xml" for name in ("Account", "Quote", "Order", "Contract")}
MFG_FILES |= {f"flexipages/{AGREEMENT_PAGE}.flexipage-meta.xml", f"applications/{MAIN_APP}"}
SERVICE_CONTRACT_LAYOUT = "ServiceContract-RLM_MFG_Service_Contract_Layout"
SERVICE_CONTRACT_PROFILES = ("Admin", "RLM Sales Representative")
MFG_FILES |= {f"layouts/{SERVICE_CONTRACT_LAYOUT}.layout-meta.xml"}
MFG_FILES |= {f"profiles/{name}.profile-meta.xml" for name in SERVICE_CONTRACT_PROFILES}


def _page_values(out, page):
    """Every action, field, component and property value on a page, in file order."""
    root = ET.parse(out / "flexipages" / f"{page}.flexipage-meta.xml").getroot()
    tags = {f"{{{NS}}}{tag}" for tag in ("value", "fieldItem", "componentName")}
    return [e.text for e in root.iter() if e.tag in tags]


def _app_overrides(app):
    """[(object, form factor, page)] of an app, in file order."""
    names = ("pageOrSobjectType", "formFactor", "content")
    return [tuple(o.findtext(f"{{{NS}}}{n}") for n in names) for o in ET.parse(app).getroot().iter(f"{{{NS}}}actionOverrides")]


@pytest.mark.parametrize("extra", [(), ("quantumbit=false",), ("quantumbit=false", "payments=false"), ("tso=true",)])
def test_mfg_core_changes_only_its_pages_and_the_app(tmp_path, extra):
    off, on = (_assemble_with(tmp_path / name, f"mfg_core={flag}", *extra) for name, flag in (("off", "false"), ("on", "true")))

    def files(out):
        return {p.relative_to(out).as_posix(): p.read_bytes() for p in out.rglob("*.xml")}

    before, after = files(off), files(on)
    assert {name for name in before.keys() | after.keys() if before.get(name) != after.get(name)} == MFG_FILES
    assert set(after) - set(before) == {f"flexipages/{AGREEMENT_PAGE}.flexipage-meta.xml",
                                        f"layouts/{SERVICE_CONTRACT_LAYOUT}.layout-meta.xml"}
    # Added, never taken away: what a page showed without the flag is still there, in the same order.
    for page in ("RLM_Account_Record_Page", "RLM_Quote_Record_Page", "RLM_Order_Record_Page", "RLM_Contract_Record_Page"):
        rest = iter(_page_values(on, page))
        assert all(value in rest for value in _page_values(off, page)), page


@pytest.mark.parametrize("extra", [(), ("quantumbit=false",), ("quantumbit=false", "payments=false"), ("tso=true",)])
def test_mfg_core_puts_each_part_on_its_page_once(tmp_path, extra):
    out = _assemble_with(tmp_path, "mfg_core=true", *extra)
    parts = {
        "RLM_Account_Record_Page": ["Account.RLM_MFG_Create_Service_Contract_Quote"],
        "RLM_Quote_Record_Page": [
            "Quote.RLM_MFG_Create_Sales_Agreement", "Quote.RLM_MFG_Create_Service_Contract",
            "Record.RLM_MFG_Total_Cost__c", "Record.RLM_MFG_Margin__c", "Record.RLM_MFG_Sales_Agreement__c",
            "QuoteLineItem.UnitCost", "QuoteLineItem.TotalCost", "QuoteLineItem.Margin",
            "QuoteLineItem.RLM_MFG_Covered_Asset__r.Name[Asset]", "QuoteLineItem.RLM_MFG_Covered_Asset_SN__c",
            "Quote.RLM_MFG_Total_Cost__c", "Quote.RLM_MFG_Margin__c", "footerFields", "Service_Contracts__r"],
        "RLM_Order_Record_Page": ["Record.SalesAgreementId"],
        "RLM_Contract_Record_Page": [
            "Contract.RLM_MFG_Create_Sales_Agreement", "Contract.RLM_MFG_New_Quote", "Record.SalesAgreementId",
            "runtime_revenue_foundation:contractPricingConfigurator", "runtime_industries_clm:contractDocument"],
        AGREEMENT_PAGE: [
            "SalesAgreement.RLM_MFG_Activate", "SalesAgreement.RLM_MFG_Quick_Quote",
            "industries_manufacturing:agreementTermsContainer", "force:detailPanel", "Orders", "Contracts"],
    }
    for page, names in parts.items():
        text = (out / "flexipages" / f"{page}.flexipage-meta.xml").read_text(encoding="utf-8")
        assert {name: len(re.findall(f">{re.escape(name)}<", text)) for name in names} == dict.fromkeys(names, 1), page
        if page == AGREEMENT_PAGE:  # an org refuses the page with fields on it, and shows nothing for a dynamic list
            assert "<fieldInstance>" not in text and "lst:dynamicRelatedList" not in text


def test_the_contract_document_tab_needs_clm(tmp_path):
    values = _page_values(_assemble_with(tmp_path, "mfg_core=true", "clm=false"), "RLM_Contract_Record_Page")
    assert "runtime_industries_clm:contractDocument" not in values
    assert "runtime_revenue_foundation:contractPricingConfigurator" in values


def test_the_mfg_parts_sit_beside_the_one_they_name(tmp_path):
    """add_component puts a component last, without a warning, when it does not find its neighbor."""
    from scripts.ux._flags import load_yaml

    pages = _assemble_with(tmp_path, "mfg_core=true", "mfg_rebates=true") / "flexipages"

    def neighbors(page, region):
        found = next(r for r in ET.parse(pages / f"{page}.flexipage-meta.xml").getroot().iter(f"{{{NS}}}flexiPageRegions")
                     if r.findtext(f"{{{NS}}}name") == region)
        return [i.text for i in found.iter(f"{{{NS}}}identifier")]
    tabs = neighbors("RLM_Contract_Record_Page", "maintabs")
    at = tabs.index("detailTab")
    assert tabs[at:at + 3] == ["detailTab", "flexipage_tab_contract_document", "flexipage_tab_pricing_schedule"]
    for path in sorted((REPO_ROOT / "templates" / "flexipages" / "patches").glob("mfg_*/*.yml")):
        for patch in load_yaml(path)["patches"]:
            if patch["type"] == "add_component":
                neighbor = patch.get("after_identifier") or patch["before_identifier"]
                assert neighbor in neighbors(path.stem, patch["region"]), (path.stem, patch["identifier"])


def test_the_manufacturing_set_shows_every_tab_the_app_patch_adds():
    patch = (REPO_ROOT / "templates/applications/patches/mfg_core/RLM_Revenue_Cloud.patch.xml").read_text(encoding="utf-8")
    tabs = set(re.findall(r"<tabs[^>]*>([^<]+)</tabs>", patch))
    perms = ET.parse(REPO_ROOT / "unpackaged/post_manufacturing_core/permissionsets/RLM_MFG_RCA.permissionset-meta.xml")
    shown = {t.findtext(f"{{{NS}}}tab") for t in perms.getroot().iter(f"{{{NS}}}tabSettings")
             if t.findtext(f"{{{NS}}}visibility") == "Visible"}
    assert tabs and tabs <= shown


@pytest.mark.parametrize("extra", [(), ("quantumbit=false",), ("tso=true",)])
def test_mfg_core_adds_the_agreement_tab_and_page_to_every_version_of_the_app(tmp_path, extra):
    """The tso app too, which no patch but the manufacturing ones applies to."""
    off, on = (_assemble_with(tmp_path / f, f"mfg_core={f}", *extra) / "applications" / MAIN_APP for f in ("false", "true"))
    tabs = _app_tabs_and_mappings(off)[0]
    at = tabs.index("standard-Quote") + 1
    assert _app_tabs_and_mappings(on)[0] == [*tabs[:at], "standard-SalesAgreement", *tabs[at:]]
    added = [("SalesAgreement", form, AGREEMENT_PAGE) for form in ("Large", "Small")]
    # Sorted: a patched app has its page choices in order, and the tso template does not.
    assert sorted(o for o in _app_overrides(on) if o not in added) == sorted(_app_overrides(off))
    assert [o for o in _app_overrides(on) if o in added] == added
    assert _app_brand(on) == _app_brand(off)


def test_the_tso_app_is_its_template_without_mfg_core(tmp_path):
    out = _assemble_with(tmp_path, "tso=true", "badger=true", "quantumbit=false", "mfg_core=false")
    assert (out / "applications" / MAIN_APP).read_bytes() == (
        REPO_ROOT / "templates" / "applications" / "tso" / MAIN_APP).read_bytes()


@pytest.mark.parametrize("apply", ["_apply_app_nav_patch", "_apply_app_action_overrides_patch"])
def test_an_app_patch_puts_a_tab_after_the_one_it_names(tmp_path, apply):
    from scripts.ux._assemble import UxAssembler

    app = _console_app(tmp_path)
    run = getattr(UxAssembler(_ctx()), apply)
    patch = _nav_patch(tmp_path, '<tabs after="standard-Account">RLM_X</tabs><tabs>RLM_Y</tabs>')
    run(app, patch)
    first = app.read_text(encoding="utf-8")
    run(app, patch)
    assert app.read_text(encoding="utf-8") == first
    assert _app_tabs_and_mappings(app)[0] == ["standard-Account", "RLM_X", "standard-home", "RLM_Y"]
    assert "after=" not in first   # the patch's own attribute never reaches the org


@pytest.mark.parametrize("apply", ["_apply_app_nav_patch", "_apply_app_action_overrides_patch"])
def test_an_app_patch_refuses_a_tab_after_one_the_app_lacks(tmp_path, apply):
    from scripts.ux._assemble import UxAssembler

    app = _console_app(tmp_path)
    before = app.read_text(encoding="utf-8")
    with pytest.raises(UxError, match="standard-Gone"):
        getattr(UxAssembler(_ctx()), apply)(app, _nav_patch(tmp_path, '<tabs after="standard-Gone">RLM_X</tabs>'))
    assert app.read_text(encoding="utf-8") == before


@pytest.mark.parametrize("extra", [(), ("personas=false",)])
def test_mfg_core_lists_the_entitlements_of_a_service_contract(tmp_path, extra):
    """No page showed them. Without the assignment a profile keeps the platform's layout, which has no such list."""
    for value in ("true", "false"):
        out = _assemble_with(tmp_path / value, f"mfg_core={value}", *extra)
        layouts = {name: [a.findtext(f"{{{NS}}}layout") for a in ET.parse(path).getroot().iter(f"{{{NS}}}layoutAssignments")]
                   for path in (out / "profiles").iterdir() for name in [path.name.split(".")[0]]}
        given = {name for name, found in layouts.items() if found.count(SERVICE_CONTRACT_LAYOUT) == 1}
        assert given == (set(SERVICE_CONTRACT_PROFILES) & set(layouts) if value == "true" else set())
        assert ("RLM Sales Representative" in layouts) == (not extra)
        assert not any(name.startswith("ServiceContract-") and name != SERVICE_CONTRACT_LAYOUT
                       for found in layouts.values() for name in found)
        assert (out / "layouts" / f"{SERVICE_CONTRACT_LAYOUT}.layout-meta.xml").exists() == (value == "true")
    root = ET.parse(REPO_ROOT / "templates/layouts/mfg_core" / f"{SERVICE_CONTRACT_LAYOUT}.layout-meta.xml").getroot()
    lists = {r.findtext(f"{{{NS}}}relatedList"): [f.text for f in r.iter(f"{{{NS}}}fields")] for r in root.iter(f"{{{NS}}}relatedLists")}
    assert list(lists) == ["RelatedContractLineItemList", "RelatedEntitlementList"]
    assert {"ENTITLEMENT.NAME", "ENTITLEMENT.STATUS", "ENTITLEMENT.STARTDATE"} <= set(lists["RelatedEntitlementList"])


def test_mfg_core_gates_mirror_the_deploy_steps():
    from scripts.ux import _flags

    for task in ("deploy_post_manufacturing_core", "deploy_post_manufacturing_flows"):
        assert set(_flags.MFG_CORE_GATE) == _deploy_gate("prepare_manufacturing", task)
    assert dict(_flags._STANDALONE_ORDER)["mfg_core"] == _flags.MFG_CORE_GATE
    patches = {d: g for g, d in _flags.FLEXIPAGE_PATCH_ORDER}
    assert patches["mfg_core"] == _flags.MFG_CORE_GATE
    assert patches["mfg_core_clm"] == _flags.MFG_CORE_GATE + ("clm",)
    # Only the manufacturing patches reach the tso app.
    assert [d for g, d in _flags.APP_PATCH_ORDER if "!tso" not in g] == ["mfg_core", "mfg_aaf"]


@pytest.mark.parametrize("gate_name, feature, task", [
    ("MFG_REBATES_GATE", "mfg_rebates", "deploy_post_manufacturing_rebates"),
    ("MFG_AAF_GATE", "mfg_aaf", "deploy_post_manufacturing_aaf_forecast_set")])
def test_the_mfg_feature_gates_are_the_deploy_step_and_mfg_core(gate_name, feature, task):
    """The deploy step names its own flag only; config/flag_rules.yml stops a build that has it without mfg_core."""
    from scripts.ux import _flags

    gate = getattr(_flags, gate_name)
    assert gate == _flags.MFG_CORE_GATE + (feature,)
    assert _deploy_gate("prepare_manufacturing", task) == {feature}
    tables = (_flags.FLEXIPAGE_PATCH_ORDER, _flags.APP_PATCH_ORDER, _flags.PROFILE_PATCH_ORDER)
    assert {g for table in tables for g, d in table if d == feature} == {gate}


REBATES_APP = "RLM_MFG_Rebates"
REBATES_FILES = {f"flexipages/{QUOTE_PAGE}", f"flexipages/{AGREEMENT_PAGE}.flexipage-meta.xml",
                 f"applications/{REBATES_APP}.app-meta.xml", "profiles/Admin.profile-meta.xml"}


def _changed_files(before, after):
    files = [{p.relative_to(out).as_posix(): p.read_bytes() for p in out.rglob("*.xml")} for out in (before, after)]
    return {name for name in files[0].keys() | files[1].keys() if files[0].get(name) != files[1].get(name)}


@pytest.mark.parametrize("extra", [(), ("quantumbit=false", "badger=true"), ("tso=true",)])
def test_mfg_rebates_adds_the_card_the_app_and_its_access(tmp_path, extra):
    off, on = (_assemble_with(tmp_path / f, "mfg_core=true", f"mfg_rebates={f}", *extra) for f in ("false", "true"))
    assert _changed_files(off, on) == REBATES_FILES
    for path in off.rglob("*.xml"):   # with the flag off nothing names the app or the card
        text = path.read_text(encoding="utf-8")
        assert REBATES_APP not in text and "industries_mfg_rebates" not in text, path.name
    for page in (QUOTE_PAGE, f"{AGREEMENT_PAGE}.flexipage-meta.xml"):
        text = (on / "flexipages" / page).read_text(encoding="utf-8")
        assert text.count(">industries_mfg_rebates:rebatesCard<") == 1
        assert re.findall(r"<name>(applied|eligible)RebateTypeTabCheckbox</name>\s*<value>(\w+)<", text) == [
            ("applied", "true"), ("eligible", "false")]
    app = on / "applications" / f"{REBATES_APP}.app-meta.xml"
    assert _app_tabs_and_mappings(app)[0] == [f"standard-{name}" for name in (
        "RebateProgram", "Account", "Opportunity", "Quote", "SalesAgreement", "Order", "RebateClaim", "TransactionJournal")]
    # The app opens the main app's pages. It leaves a journal on the platform's page, which shows the rebate's fields.
    theirs = {o for o in _app_overrides(on / "applications" / MAIN_APP) if o[0] in ("Account", "Opportunity", "SalesAgreement")}
    assert {o[0] for o in theirs} == {"Account", "Opportunity", "SalesAgreement"} and set(_app_overrides(app)) == theirs
    seen = [(a.findtext(f"{{{NS}}}default"), a.findtext(f"{{{NS}}}visible"))
            for a in ET.parse(on / "profiles" / "Admin.profile-meta.xml").getroot().iter(f"{{{NS}}}applicationVisibilities")
            if a.findtext(f"{{{NS}}}application") == REBATES_APP]
    assert seen == [("false", "true")]


@pytest.mark.parametrize("extra", [(), ("quantumbit=false",), ("tso=true",)])
def test_mfg_aaf_adds_only_the_forecast_tab(tmp_path, extra):
    off, on = (_assemble_with(tmp_path / f, "mfg_core=true", f"mfg_aaf={f}", *extra) for f in ("false", "true"))
    assert _changed_files(off, on) == {f"applications/{MAIN_APP}"}
    before, after = (_app_tabs_and_mappings(out / "applications" / MAIN_APP)[0] for out in (off, on))
    at = before.index("standard-Product2") + 1
    assert after == [*before[:at], "standard-AdvAcctForecastSetPartner", *before[at:]]


def test_the_mfg_features_add_nothing_without_mfg_core(tmp_path):
    off = _assemble_with(tmp_path / "off")
    assert _changed_files(off, _assemble_with(tmp_path / "on", "mfg_rebates=true", "mfg_aaf=true")) == set()


RECEIVABLES_APP = "RLM_Receivables_Management"


@pytest.mark.parametrize("extra, added", [
    ((), {RECEIVABLES_APP}),
    (("quantumbit=false",), {RECEIVABLES_APP}),
    (("tso=true",), {RECEIVABLES_APP}),
    (("collections=false",), set()),
    (("mfg_core=true", "mfg_rebates=true"), {RECEIVABLES_APP, REBATES_APP}),
], ids=lambda v: ",".join(sorted(v)) or "none")
def test_administrators_can_open_every_app_of_ours(tmp_path, extra, added):
    """An app the UX step creates is open to no profile until one names it. A name without its app fails the deploy."""
    out = _assemble_with(tmp_path, *extra)
    apps = {p.name.split(".")[0] for p in (out / "applications").iterdir() if not p.name.startswith("standard__")}
    assert apps == {"RLM_Revenue_Cloud"} | added
    seen = [tuple(a.findtext(f"{{{NS}}}{tag}") for tag in ("application", "default", "visible"))
            for a in ET.parse(out / "profiles" / "Admin.profile-meta.xml").getroot().iter(f"{{{NS}}}applicationVisibilities")]
    assert sorted(seen) == sorted((app, "true" if app == "RLM_Revenue_Cloud" else "false", "true") for app in apps)


def test_an_app_visibility_goes_after_the_ones_the_profile_has():
    """The Metadata API refuses a profile whose elements of one type are not together."""
    from scripts.ux._assemble import UxAssembler

    one = "<applicationVisibilities><application>A</application></applicationVisibilities>"
    for body, order in ((f"{one}<custom>false</custom>", ["A", "RLM_App", None]), ("<custom>false</custom>", ["RLM_App", None])):
        root = ET.fromstring(f'<Profile xmlns="{NS}">{body}</Profile>')
        UxAssembler(_ctx())._apply_profile_patch(root, {"type": "add_app_visibility", "application": "RLM_App"})
        assert [e.findtext(f"{{{NS}}}application") for e in root] == order


def test_every_assembled_profile_keeps_the_elements_of_one_type_together(tmp_path):
    """A layout assignment added after the profile's tabs would split its layout assignments."""
    profiles = sorted((_assemble_with(tmp_path, "personas=true", "prm=true", "mfg_core=true") / "profiles").iterdir())
    assert len(profiles) == 3
    for path in profiles:
        runs = [tag for tag, _ in itertools.groupby(e.tag for e in ET.parse(path).getroot())]
        assert len(runs) == len(set(runs)), path.name


def test_a_tab_visibility_goes_after_the_ones_the_profile_has():
    """The Metadata API refuses a profile whose elements of one type are not together."""
    from scripts.ux._assemble import UxAssembler

    one = "<tabVisibilities><tab>A</tab><visibility>DefaultOff</visibility></tabVisibilities>"
    root = ET.fromstring(f'<Profile xmlns="{NS}">{one}<custom>false</custom></Profile>')
    UxAssembler(_ctx())._apply_profile_patch(root, {"type": "add_tab_visibility", "tab": "standard-Asset"})
    assert [(e.findtext(f"{{{NS}}}tab"), e.findtext(f"{{{NS}}}visibility")) for e in root] == [
        ("A", "DefaultOff"), ("standard-Asset", "DefaultOn"), (None, None)]


def test_a_tab_the_profile_has_a_setting_for_keeps_one_setting():
    from scripts.ux._assemble import UxAssembler

    tabs = "".join(f"<tabVisibilities><tab>{t}</tab><visibility>DefaultOff</visibility></tabVisibilities>" for t in "AB")
    root = ET.fromstring(f'<Profile xmlns="{NS}">{tabs}<custom>false</custom></Profile>')
    UxAssembler(_ctx())._apply_profile_patch(root, {"type": "add_tab_visibility", "tab": "A"})
    assert [(e.findtext(f"{{{NS}}}tab"), e.findtext(f"{{{NS}}}visibility")) for e in root] == [
        ("A", "DefaultOn"), ("B", "DefaultOff"), (None, None)]


@pytest.mark.parametrize("tab", [None, "", "   "], ids=["missing", "empty", "spaces"])
def test_a_tab_visibility_needs_a_tab_name(tab):
    from scripts.ux._assemble import UxAssembler

    with pytest.raises(UxError, match="add_tab_visibility profile patch missing 'tab'"):
        UxAssembler(_ctx())._apply_profile_patch(ET.fromstring(f'<Profile xmlns="{NS}"/>'),
                                                 {"type": "add_tab_visibility", "tab": tab})


@pytest.mark.parametrize("extra, tabs", [
    ([], ["standard-Asset", "standard-CreditMemo", "standard-Invoice", "standard-LegalEntity", "standard-Payment"]),
    # An org without billing may not have the billing tabs, and naming a tab the org lacks fails the deploy.
    (["billing=false", "billing_ui=false"], ["standard-Asset"]),
], ids=["billing", "no-billing"])
def test_the_administrator_gets_the_tabs_an_org_has_off(tmp_path, extra, tabs):
    out = _assemble_with(tmp_path, *extra)
    root = ET.parse(out / "profiles" / "Admin.profile-meta.xml").getroot()
    seen = [(t.findtext(f"{{{NS}}}tab"), t.findtext(f"{{{NS}}}visibility")) for t in root.iter(f"{{{NS}}}tabVisibilities")]
    assert sorted(seen) == [(tab, "DefaultOn") for tab in tabs]


MFG_ON = ["--flag", "mfg_core=true"]
MFG_QUOTE_PATCH = Path("templates") / "flexipages" / "patches" / "mfg_core" / "RLM_Quote_Record_Page.yml"
FOOTER_COST = """                        <valueListItems>
                            <value>Quote.RLM_MFG_Total_Cost__c</value>
                        </valueListItems>
"""


@pytest.fixture
def mfg_org(repo_copy):
    """A copy of the repository, and an org that holds what it assembles with mfg_core on."""
    root, out = repo_copy
    assert ux_tool.main(["assemble", "--repo-root", str(root), "--output-path", str(out), *MFG_ON]) == 0
    write_org_state(out, (f.name for f in (out / "flexipages").iterdir()))
    return root, out


def _mfg_writeback(root, out):
    return ux_tool.main(["writeback", "--apply", "--repo-root", str(root), "--output-path", str(out), *MFG_ON])


def test_writeback_takes_the_manufacturing_parts_off_again(mfg_org):
    root, out = mfg_org
    before = _snapshot(root)
    assert _mfg_writeback(root, out) == 0
    assert _snapshot(root) == before


def test_writeback_carries_an_edited_footer_into_its_patch(mfg_org):
    """The org dropped one field from the footer: only that line of the patch file goes."""
    root, out = mfg_org
    page = out / "flexipages" / QUOTE_PAGE
    xml = page.read_text(encoding="utf-8")
    assert xml.count(FOOTER_COST) == 1
    page.write_text(xml.replace(FOOTER_COST, ""), encoding="utf-8")
    before = _snapshot(root)
    assert _mfg_writeback(root, out) == 0
    after = _snapshot(root)
    assert [p for p in before if before[p] != after.get(p)] == [MFG_QUOTE_PATCH]
    assert after[MFG_QUOTE_PATCH] == before[MFG_QUOTE_PATCH].replace(b'      - "Quote.RLM_MFG_Total_Cost__c"\n', b"")


@pytest.mark.parametrize("old, new", [
    # The component was renamed: the footer cannot be told from the template's own content.
    ("<identifier>runtime_revenue_foundation_transactionSummary<", "<identifier>renamed_summary<"),
    # A field of the footer got a visibility rule, which the patch cannot hold.
    (FOOTER_COST, FOOTER_COST.replace("</value>\n", "</value>\n<visibilityRule><criteria><leftValue>{!Record.Status}</leftValue>"
                                      "<operator>EQUAL</operator><rightValue>Draft</rightValue></criteria></visibilityRule>\n")),
])
def test_writeback_aborts_when_the_footer_cannot_go_back_into_its_patch(mfg_org, old, new):
    root, out = mfg_org
    page = out / "flexipages" / QUOTE_PAGE
    xml = page.read_text(encoding="utf-8")
    assert xml.count(old) == 1
    page.write_text(xml.replace(old, new), encoding="utf-8")
    before = _snapshot(root)
    assert _mfg_writeback(root, out) == ux_tool.EXIT_ERROR
    assert _snapshot(root) == before


SUMMARY_ITEM = re.compile(r" *<itemInstances>\n *<componentInstance>\n(?:(?!</itemInstances>).)*?"
                          r"<identifier>runtime_revenue_foundation_transactionSummary<.*?</itemInstances>\n", re.S)


def test_writeback_keeps_a_footer_the_template_has_itself(repo_copy):
    """Assembly leaves such a footer alone, so writeback must not take it off the template."""
    root, out = repo_copy
    template = root / "templates" / "flexipages" / "base" / QUOTE_PAGE
    xml = template.read_text(encoding="utf-8")
    end = "                <componentName>runtime_revenue_foundation:transactionSummary</componentName>\n"
    assert xml.count(end) == 1
    footer = "".join(f"                            <valueListItems>\n                                <value>{v}</value>\n"
                     "                            </valueListItems>\n" for v in ("Quote.Subtotal", "Quote.GrandTotal"))
    template.write_text(xml.replace(end, "                <componentInstanceProperties>\n"
                        f"                    <name>footerFields</name>\n                    <valueList>\n{footer}"
                        "                    </valueList>\n                </componentInstanceProperties>\n" + end),
                        encoding="utf-8")
    assert ux_tool.main(["assemble", "--repo-root", str(root), "--output-path", str(out), *MFG_ON]) == 0
    write_org_state(out, (f.name for f in (out / "flexipages").iterdir()))
    patch = (root / MFG_QUOTE_PATCH).read_bytes()
    assert _mfg_writeback(root, out) == 0
    assert "<name>footerFields</name>" in template.read_text(encoding="utf-8")
    assert (root / MFG_QUOTE_PATCH).read_bytes() == patch


def test_writeback_drops_the_footer_patch_when_the_org_deleted_the_summary(mfg_org):
    root, out = mfg_org
    page = out / "flexipages" / QUOTE_PAGE
    xml, count = SUMMARY_ITEM.subn("", page.read_text(encoding="utf-8"))
    assert count == 1
    page.write_text(xml, encoding="utf-8")
    assert _mfg_writeback(root, out) == 0
    assert "footerFields" not in (root / MFG_QUOTE_PATCH).read_text(encoding="utf-8")
    template = (root / "templates" / "flexipages" / "base" / QUOTE_PAGE).read_text(encoding="utf-8")
    assert "transactionSummary" not in template


def test_writeback_drops_both_entries_of_a_related_list_the_org_deleted(mfg_org):
    """The Service Contracts list is two entries, the component and its columns."""
    root, out = mfg_org
    page = out / "flexipages" / QUOTE_PAGE
    item = re.compile(r"[ \t]*<itemInstances>(?:(?!</?itemInstances>).)*_service_contracts<.*?</itemInstances>\n?", re.S)
    xml, count = item.subn("", page.read_text(encoding="utf-8"))
    assert count == 1
    page.write_text(xml, encoding="utf-8")
    assert _mfg_writeback(root, out) == 0
    patch = (root / MFG_QUOTE_PATCH).read_text(encoding="utf-8")
    assert "_service_contracts" not in patch and "footerFields" in patch
    assert "_service_contracts" not in (root / "templates" / "flexipages" / "base" / QUOTE_PAGE).read_text(encoding="utf-8")


@pytest.mark.parametrize("page_name, removed, lost", [
    ("RLM_Quote_Record_Page", "CreateContract", ["Quote.RLM_Submit_for_Approval"]),
    ("RLM_Account_Record_Page", "Edit", ["Account.RLM_QuickQuote", "Account.RLM_Reset_Account"]),
])
def test_writeback_keeps_other_patches_buttons_off_the_manufacturing_ones(mfg_org, page_name, removed, lost):
    """The org drops the button that another patch and mfg_core both come after. Placed after a
    manufacturing button, the other patch's own would be on no page, with the flag on or off."""
    root, out = mfg_org
    page = out / "flexipages" / f"{page_name}.flexipage-meta.xml"
    item = re.compile(rf"[ \t]*<valueListItems>\s*<value>{removed}</value>\s*</valueListItems>\n")
    xml, count = item.subn("", page.read_text(encoding="utf-8"))
    assert count == 1
    page.write_text(xml, encoding="utf-8")
    assert _mfg_writeback(root, out) == 0
    for flag in ("true", "false"):
        again = root.parent / f"again-{flag}"
        assert ux_tool.main(["assemble", "--repo-root", str(root), "--output-path", str(again), "--flag", f"mfg_core={flag}"]) == 0
        text = (again / "flexipages" / page.name).read_text(encoding="utf-8")
        assert f">{removed}<" not in text
        assert [name for name in lost if f">{name}<" not in text] == []


def test_writeback_keeps_an_edit_of_a_component_that_also_has_a_list_property(mfg_org):
    """The label is in the component's entry, the columns are in an entry of their own."""
    root, out = mfg_org
    page = out / "flexipages" / QUOTE_PAGE
    xml = page.read_text(encoding="utf-8")
    for old, new in ((">Service Contracts<", ">Service Agreements<"), (">CONTRACT.ENDDATE<", ">CONTRACT.APPROVALSTATUS<")):
        assert xml.count(old) == 1
        xml = xml.replace(old, new)
    page.write_text(xml, encoding="utf-8")
    assert _mfg_writeback(root, out) == 0
    patch = (root / MFG_QUOTE_PATCH).read_text(encoding="utf-8")
    assert "relatedListLabel: Service Agreements" in patch and "Service Contracts\n" not in patch.split("patches:")[1]
    assert "CONTRACT.APPROVALSTATUS" in patch and "CONTRACT.ENDDATE" not in patch


# --- the Incentives tab of the Quote page (mfg_rebates), written back -------------------------------

REBATES_ON = [*MFG_ON, "--flag", "mfg_rebates=true"]
INCENTIVES, APPROVALS_TAB = "flexipage_tab_incentives", "flexipage_tab2"
INCENTIVES_REGION = re.compile(r"    <flexiPageRegions>(?:(?!</flexiPageRegions>).)*?<name>Facet-3d7c1e60-.*?</flexiPageRegions>\n", re.S)
ORG_TAB = """        <itemInstances>
            <componentInstance>
                <componentInstanceProperties>
                    <name>title</name>
                    <value>Org tab</value>
                </componentInstanceProperties>
                <componentName>flexipage:tab</componentName>
                <identifier>flexipage_tab_org</identifier>
            </componentInstance>
        </itemInstances>
"""


def _item(xml, identifier):
    found = re.findall(rf"[ \t]*<itemInstances>\n(?:(?!</?itemInstances>).)*?<identifier>{identifier}</identifier>.*?</itemInstances>\n",
                       xml, re.S)
    assert len(found) == 1, identifier
    return found[0]


def _put(xml, item, identifier, after=True):
    """``item`` beside the one with this identifier; when it is on the page already, moved there."""
    xml, anchor = xml.replace(item, ""), _item(xml, identifier)
    return xml.replace(anchor, anchor + item if after else item + anchor)


@pytest.fixture
def rebates_org(repo_copy):
    root, out = repo_copy
    assert ux_tool.main(["assemble", "--repo-root", str(root), "--output-path", str(out), *REBATES_ON]) == 0
    write_org_state(out, (f.name for f in (out / "flexipages").iterdir()))
    return root, out


def _quote_shapes(root):
    """The Quote page assembled again from ``root``, with mfg_rebates on and off."""
    pages = []
    for name, flags in (("on", REBATES_ON), ("off", MFG_ON)):
        assert ux_tool.main(["assemble", "--repo-root", str(root), "--output-path", str(root / name), *flags]) == 0
        pages.append((root / name / "flexipages" / QUOTE_PAGE).read_text(encoding="utf-8"))
    return pages


@pytest.mark.parametrize("edit", [
    pytest.param(lambda x: x, id="untouched"),
    pytest.param(lambda x: x.replace("<value>Incentives</value>", "<value>Rebates</value>"), id="incentives renamed"),
    pytest.param(lambda x: _put(x, ORG_TAB, INCENTIVES), id="tab added after incentives"),
    pytest.param(lambda x: _put(x, ORG_TAB, "detailTab"), id="tab added after details"),
    pytest.param(lambda x: INCENTIVES_REGION.sub("", x.replace(_item(x, INCENTIVES), "")), id="incentives removed"),
    pytest.param(lambda x: x.replace(_item(x, APPROVALS_TAB), ""), id="approvals removed"),
    pytest.param(lambda x: _put(x, ORG_TAB, INCENTIVES, after=False), id="tab added between approvals and incentives"),
    pytest.param(lambda x: _put(x, _item(x, INCENTIVES), "detailTab"), id="incentives moved"),
    pytest.param(lambda x: _put(x, _item(x, APPROVALS_TAB), "relatedListsTab", after=False), id="approvals moved"),
])
def test_writeback_of_a_change_beside_the_incentives_tab(rebates_org, edit):
    """The page comes back as the org has it, and nothing of the tab reaches a build without the flag."""
    root, out = rebates_org
    page = out / "flexipages" / QUOTE_PAGE
    org = edit(page.read_text(encoding="utf-8"))
    page.write_text(org, encoding="utf-8")
    assert ux_tool.main(["writeback", "--apply", "--repo-root", str(root), "--output-path", str(out), *REBATES_ON]) == 0
    on, off = _quote_shapes(root)
    assert re.sub(r"\s+", "", on) == re.sub(r"\s+", "", org)
    assert not any(part in off for part in (INCENTIVES, "industries_mfg_rebates", "Facet-3d7c1e60-"))
    assert ("Org tab" in off) == ("Org tab" in org)


def test_add_component_property_adds_once_and_warns_when_it_cannot(caplog):
    from scripts.ux._patch_ops import apply_patch

    log = logging.getLogger("add_component_property")
    root = ET.fromstring(f"""<FlexiPage xmlns="{NS}"><flexiPageRegions><itemInstances><componentInstance>
        <componentInstanceProperties><name>a</name><value>1</value></componentInstanceProperties>
        <componentName>x:y</componentName><identifier>x_y</identifier>
        </componentInstance></itemInstances><name>main</name><type>Region</type></flexiPageRegions></FlexiPage>""")
    patch = {"type": "add_component_property", "component_identifier": "x_y", "property": "b", "values": ["Q.A", "Q.B"]}
    for _ in range(2):
        apply_patch(root, patch, log)
    component = root.find(f".//{{{NS}}}componentInstance")
    assert [e.tag.split("}")[1] for e in component] == [
        "componentInstanceProperties", "componentInstanceProperties", "componentName", "identifier"]
    assert [e.text for e in component[1].iter(f"{{{NS}}}value")] == ["Q.A", "Q.B"]
    assert caplog.records == []
    apply_patch(root, {**patch, "property": "0", "values": ["Q.D"]}, log)
    assert [p.findtext(f"{{{NS}}}name") for p in component.findall(f"{{{NS}}}componentInstanceProperties")] == ["0", "a", "b"]
    before = ET.tostring(root)
    apply_patch(root, {**patch, "values": ["Q.C"]}, log)
    apply_patch(root, {**patch, "component_identifier": "gone"}, log)
    assert ET.tostring(root) == before
    assert ["already has 'b'" in r.getMessage() or "'gone' not found" in r.getMessage() for r in caplog.records] == [True, True]
    with pytest.raises(UxError, match="missing"):
        apply_patch(root, {**patch, "values": []}, log)
    with pytest.raises(UxError, match="needs a list"):
        apply_patch(root, {**patch, "property": "c", "values": "Q.A"}, log)


@pytest.mark.parametrize("name, page_list, layout_list", [
    ("Order", "RelatedInvoices", "All_Invoices"),
    ("Quote", "ReferenceEntityAsyncOperationTrackers", "AsyncOperationTrackerRecords"),
])
def test_a_list_that_shows_only_from_the_layout_is_on_both(assembled, name, page_list, layout_list):
    """Without the layout entry, or in another component, the page shows no such list, and no deploy reports it."""
    page = ET.parse(assembled / f"flexipages/RLM_{name}_Record_Page.flexipage-meta.xml").getroot()
    shown_by = [c.findtext(f"{{{NS}}}componentName") for c in page.iter(f"{{{NS}}}componentInstance")
                if page_list in [v.text for v in c.iter(f"{{{NS}}}value")]]
    assert shown_by == ["force:relatedListSingleContainer"]
    layout = ET.parse(assembled / f"layouts/{name}-RLM {name} Layout.layout-meta.xml").getroot()
    assert layout_list in [r.text for r in layout.iter(f"{{{NS}}}relatedList")]


def test_the_quote_page_has_one_quote_line_groups_list_and_it_needs_no_layout_entry(assembled):
    """A second one, of the kind that shows only from the layout, never showed: the layout does not hold the list."""
    page = ET.parse(assembled / "flexipages/RLM_Quote_Record_Page.flexipage-meta.xml").getroot()
    shown_by = [c.findtext(f"{{{NS}}}componentName") for c in page.iter(f"{{{NS}}}componentInstance")
                if "QuoteLineGroups" in [v.text for v in c.iter(f"{{{NS}}}value")]]
    assert shown_by == ["lst:dynamicRelatedList"]


# --- a page edit is written back whole, or the write-back stops and names it -----------------------

RULE = ("<visibilityRule><criteria><leftValue>{!Record.Name}</leftValue><operator>EQUAL</operator>"
        "<rightValue>x</rightValue></criteria></visibilityRule>")
ORDER_PAGE, PRODUCT_PAGE, ASSET_PAGE, CONTRACT_PAGE = (
    f"RLM_{name}_Record_Page.flexipage-meta.xml" for name in ("Order", "Product", "Asset", "Contract"))
CARD = "runtime_revenue_invoice_settlement_settlementAndAdjustments"
SCHEDULES = "runtime_revenue_billingschedules_billingScheduleGroupsOverview"


def _tag(name):
    return f"{{{NS}}}{name}"


def _xml_items(xml):
    return list(ET.fromstring(f'<x xmlns="{NS}" xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">{xml}</x>'))


def _new_component(identifier, component="flexipage:richText", properties="", rule=""):
    return _xml_items(f"<itemInstances><componentInstance>{properties}<componentName>{component}</componentName>"
                      f"<identifier>{identifier}</identifier>{rule}</componentInstance></itemInstances>")[0]


def _find_item(page, key):
    """The region and item with this identifier, or this field."""
    return next((r, i) for r in page.findall(_tag("flexiPageRegions")) for i in r.findall(_tag("itemInstances"))
                if key in [e.text for c in i for e in c if e.tag in (_tag("identifier"), _tag("fieldItem"))])


def _instance(page, key):
    return _find_item(page, key)[1][0]


def _take(page, key):
    region, item = _find_item(page, key)
    region.remove(item)
    return item


def _place(page, item, key, after=True):
    region, beside = _find_item(page, key)
    region.insert(list(region).index(beside) + after, item)


def _region(page, name):
    return next(r for r in page.findall(_tag("flexiPageRegions")) if r.findtext(_tag("name")) == name)


def _shapes(page):
    """Every region with its items in order, exact but for indentation."""
    return sorted((r.findtext(_tag("name")), re.sub(r">\s+<", "><", ET.tostring(r, encoding="unicode")).strip())
                  for r in page.findall(_tag("flexiPageRegions")))


class _OnePage:
    """A repository with the templates of one page, and an org that holds what they assemble to."""

    def __init__(self, tmp_path, page, *flags, prepare=None):
        self.root, self.page, self.flags = tmp_path / "repo", page, flags
        self.flexipages = self.root / "templates/flexipages"
        source = REPO_ROOT / "templates/flexipages"
        stem = page.split(".")[0]
        for path in [*source.rglob(page), *source.rglob(f"{stem}.yml")]:
            copy_ = self.flexipages / path.relative_to(source)
            copy_.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(path, copy_)
        (self.flexipages / "base").mkdir(exist_ok=True)
        shutil.copy2(REPO_ROOT / "cumulusci.yml", self.root)
        if prepare:
            prepare(self.flexipages)
        self.org = self.assembled("org")

    def patch(self, feature):
        return (self.flexipages / "patches" / feature / f"{self.page.split('.')[0]}.yml").read_text(encoding="utf-8")

    def template(self):
        return next(self.flexipages.glob(f"[bs]*/**/{self.page}")).read_text(encoding="utf-8")

    def _ctx(self, flags):
        features, api_version = resolve_features(self.root)
        features.update({name: value == "true" for name, value in (flag.split("=") for flag in flags)})
        return UxContext(repo_root=self.root, features=features, api_version=api_version, logger=logging.getLogger("one_page"))

    def assembled(self, out="again", flags=None):
        """The page that the templates give now."""
        from scripts.ux._assemble import UxAssembler

        UxAssembler(self._ctx(self.flags if flags is None else flags)).assemble_flexipages(self.root / out, self.page)
        return ET.parse(self.root / out / "flexipages" / self.page).getroot()

    def write_back(self, edit, apply=True, stops=True):
        """Edit the org's page and write it back. True: written; False (or, without ``stops``, the error):
        stopped, with every file as it was."""
        from scripts.ux._writeback import writeback
        from scripts.ux._xml import write_xml

        edit(self.org)
        write_xml(self.org, self.root / "org/flexipages" / self.page)
        write_org_state(self.root / "org", [self.page])
        before = _snapshot(self.root)
        try:
            writeback(self._ctx(self.flags), self.root / "org", self.page, apply=apply)
        except UxError:
            assert _snapshot(self.root) == before
            if not stops:
                raise
            return False
        assert apply or _snapshot(self.root) == before
        return True

    def comes_back(self):
        return _shapes(self.assembled()) == _shapes(self.org)


def _remove_button(name):
    def edit(page):
        for values in page.iter(_tag("valueList")):
            for value in [v for v in values if v.findtext(_tag("value")) == name]:
                values.remove(value)
    return edit


def _moved(key, beside, after=True):
    return lambda page: _place(page, _take(page, key), beside, after)


def _added(beside, after=True, component="flexipage:richText"):
    return lambda page: _place(page, _new_component("org_new", component), beside, after)


@pytest.mark.parametrize("page, flags, edit", [
    pytest.param(ORDER_PAGE, (), _moved("RecordBilling_Profile__cField", "Record.OpportunityId"), id="patched field moved"),
    pytest.param(ORDER_PAGE, (), _added("RecordBilling_Profile__cField", after=False), id="component added before it"),
    pytest.param(ORDER_PAGE, (), _added("RecordBilling_Profile__cField"), id="component added after it"),
    pytest.param(ORDER_PAGE, (), _moved("Record.OpportunityId", "RecordBilling_Profile__cField", False), id="field put before it"),
    pytest.param(ORDER_PAGE, (), lambda p: _take(p, "Record.OpportunityId"), id="another field removed"),
    pytest.param(PRODUCT_PAGE, (), _moved("flexipage_fieldSectionGuidedSelling", "flexipage_fieldSection4", False),
                 id="patched section moved"),
    pytest.param(PRODUCT_PAGE, (), lambda p: _take(p, "flexipage_fieldSection4"), id="section before it removed"),
    pytest.param(ORDER_PAGE, ("mfg_core=true",), _moved("Record.SalesAgreementId", "RecordFulfillmentPlanIdField"),
                 id="patched field moved in its column"),
    pytest.param(ORDER_PAGE, ("mfg_core=true",), _moved("Record.SalesAgreementId", "RecordBilling_Arrangement_cField", False),
                 id="patched field moved to another column"),
    pytest.param(ORDER_PAGE, ("large_stx=true",), _moved("Record.RLM_Preprocessing_Complete__c", "Record.PreprocessingStatus"),
                 id="patched field moved after another one of its feature"),
    pytest.param(ACCOUNT_PAGE, ("large_stx=true",), _remove_button("Account.RLM_QuickQuote"), id="button another patch follows"),
    pytest.param(ACCOUNT_PAGE, (), _moved("flexipage_tab4", "flexipage_tab11"), id="two tabs of patches swapped"),
    pytest.param(CONTRACT_PAGE, ("mfg_core=true",), lambda p: _take(p, "detailTab"),
                 id="patched tab beside one of a patch it needs"),
])
def test_an_edit_beside_a_patched_item_comes_back(tmp_path, page, flags, edit):
    """A patch puts its item after the one it names. When the org's item stands elsewhere, the patch names
    the item it is now beside."""
    one = _OnePage(tmp_path, page, *flags)
    assert one.write_back(edit)
    assert one.comes_back()


def _renamed(identifier):
    def edit(page):
        _instance(page, identifier).find(_tag("identifier")).text = "org_name"
    return edit


def _reused(identifier, facet, beside):
    """The tab and what it shows are deleted, and a new tab gets its identifier."""
    def edit(page):
        _take(page, identifier)
        region = next(r for r in page.findall(_tag("flexiPageRegions")) if r.findtext(_tag("name"), "").startswith(facet))
        for item in region.findall(_tag("itemInstances")):
            region.remove(item)
        region.insert(0, _new_component("org_text"))
        region.find(_tag("name")).text = "Facet-orgnew"
        _place(page, _new_component(
            identifier, "flexipage:tab",
            "<componentInstanceProperties><name>body</name><value>Facet-orgnew</value></componentInstanceProperties>"), beside)
    return edit


def _copied(identifier, beside):
    def edit(page):
        item = copy.deepcopy(_find_item(page, identifier)[1])
        item[0].find(_tag("identifier")).text = "org_copy"
        _place(page, item, beside)
    return edit


def _second_region(page):
    facet = next(r.findtext(_tag("name")) for r in page.findall(_tag("flexiPageRegions"))
                 if r.findtext(_tag("name"), "").startswith(PAYMENTS_FACET))
    region = copy.deepcopy(_region(page, facet))
    for item in region.findall(_tag("itemInstances")):
        region.remove(item)
    region.insert(0, _new_component("org_second"))
    page.insert(list(page).index(_region(page, facet)) + 1, region)


@pytest.mark.parametrize("page, flags, edit, named", [
    pytest.param(ORDER_PAGE, (), _moved("flexipage_tab5", "detailTab", False), "billing_ui: .* flexipage_tab5",
                 id="one of the tabs of an entry moved"),
    pytest.param(ORDER_PAGE, (), _added("flexipage_tab5", component="flexipage:tab"), "billing_ui: .* org_new",
                 id="a tab put between the tabs of an entry"),
    pytest.param(PRODUCT_PAGE, (), lambda p: _take(p, "runtime_industries_pricing_pricingDiscountCalendar"),
                 "constraints: .* runtime_industries_cfg_productConstraintModelsWrapper would be lost",
                 id="the only neighbor removed"),
    pytest.param(ORDER_PAGE, ("mfg_core=true",), _moved("Record.SalesAgreementId", "RecordBilling_Profile__cField"),
                 "mfg_core: .* Record.SalesAgreementId", id="moved beside another feature's field"),
    pytest.param(ACCOUNT_PAGE, (), _second_region, "payments: .* org_second", id="two regions of one name"),
    pytest.param(ACCOUNT_PAGE, (), _moved("runtime_payments_savedPaymentMethod", "flexipage_fieldSection2"),
                 "payments: .* in another tab or section, or on the page twice: runtime_payments_savedPaymentMethod", id="item of a patched region moved"),
    pytest.param(ACCOUNT_PAGE, (), _renamed("flexipage_tab4"),
                 "utils: add component: flexipage:tab flexipage_tab4; .* under another identifier: flexipage_tab4", id="patched tab renamed"),
    pytest.param(ACCOUNT_PAGE, (), _reused("flexipage_tab7", PAYMENTS_FACET, "flexipage_tab5"),
                 "flexipage_tab7 would be part of payments, and Facet-orgnew, which it shows, of the template", id="new tab with the identifier of a deleted one"),
    pytest.param(ORDER_PAGE, (), _reused("flexipage_tab3", "Facet-2c22c5ac", "flexipage_tab5"),
                 "flexipage_tab3 would be part of billing_ui, and Facet-orgnew, which it shows, of the template",
                 id="the same for a tab of an entry of several"),
    pytest.param(ORDER_PAGE, (), _copied("flexipage_tab5", "relatedListsTab"),
                 "org_copy would be part of the template, and Facet-.*, which it shows, of billing_ui", id="copy of a patched tab"),
])
def test_an_edit_no_patch_can_hold_stops_and_is_named(tmp_path, caplog, page, flags, edit, named):
    one = _OnePage(tmp_path, page, *flags)
    with pytest.raises(UxError) as stopped:
        one.write_back(edit, stops=False)
    assert re.search(named, f"{caplog.text}{stopped.value}")


def test_a_patched_tab_under_a_new_identifier_beside_a_removed_one_stops(tmp_path):
    """The page has as many tabs as the template: the renamed one is not one of the template's."""
    one = _OnePage(tmp_path, ORDER_PAGE)

    def edit(root):
        _instance(root, "flexipage_tab3").find(_tag("identifier")).text = "org_tab"
        _take(root, "relatedListsTab")
    assert not one.write_back(edit)


FACET_FIELDS = [
    (QUOTE_PAGE, (), "approvals", "RLM_Payment_Terms__c"),
    (ORDER_PAGE, ("large_stx=true",), "large_stx", "IsLargeDeal"),
    (ASSET_PAGE, ("asset_lifecycle_actions=true",), "asset_lifecycle_actions", "RLM_Renewal_Quantity__c"),
]


@pytest.mark.parametrize("page, flags, feature, field", FACET_FIELDS)
def test_a_patched_fields_rule_and_setting_come_back(tmp_path, page, flags, feature, field):
    """Both go into the patch, and come off it again."""
    one = _OnePage(tmp_path, page, *flags)

    def edit(root):
        instance = _instance(root, f"Record.{field}")
        instance.find(f"{_tag('fieldInstanceProperties')}/{_tag('value')}").text = "required"
        instance.extend(_xml_items(RULE))
    import yaml

    original = yaml.safe_load(one.patch(feature))
    assert one.write_back(edit)
    assert one.comes_back()
    assert {"name": field, "uiBehavior": "required",
            "visibility": [{"field": "Record.Name", "operator": "EQUAL", "value": "x"}]} in [
        f for entry in yaml.safe_load(one.patch(feature))["patches"] for f in entry.get("fields", [])]

    def undo(root):
        instance = _instance(root, f"Record.{field}")
        instance.find(f"{_tag('fieldInstanceProperties')}/{_tag('value')}").text = "none"
        instance.remove(instance.find(_tag("visibilityRule")))
    assert one.write_back(undo)
    assert one.comes_back()
    assert yaml.safe_load(one.patch(feature)) == original


SETTINGS = {"uiBehavior": "readonly", "visibility": [
    {"field": "Record.Name", "operator": "EQUAL", "value": "x"}, {"field": "Record.Name", "operator": "NE", "value": "y"}]}


@pytest.mark.parametrize("page, flags, feature, field", FACET_FIELDS)
@pytest.mark.parametrize("keys", [(), ("uiBehavior",), ("visibility",), ("uiBehavior", "visibility")],
                         ids=["name only", "setting", "rule", "both"])
def test_assembly_reads_a_patched_fields_settings_and_the_write_back_keeps_them(tmp_path, page, flags, feature, field, keys):
    """A patch written by hand: the page has what it says, and that page written back changes no file."""
    import yaml

    settings = {key: SETTINGS[key] for key in keys}

    def prepare(flexipages):
        path = flexipages / "patches" / feature / f"{page.split('.')[0]}.yml"
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
        for entry in data["patches"]:
            if field in entry.get("fields", []):
                entry["fields"] = [{"name": f, **settings} if f == field else f for f in entry["fields"]]
        path.write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")
    one = _OnePage(tmp_path, page, *flags, prepare=prepare)
    instance = _instance(one.org, f"Record.{field}")
    assert instance.findtext(f"{_tag('fieldInstanceProperties')}/{_tag('value')}") == settings.get("uiBehavior", "none")
    assert [[c.findtext(_tag(part)) for part in ("leftValue", "operator", "rightValue")] for c in instance.iter(_tag("criteria"))] == [
        ["{!" + c["field"] + "}", c["operator"], c["value"]] for c in settings.get("visibility", [])]
    before = _snapshot(one.root)
    assert before
    assert one.write_back(lambda root: None)
    assert _snapshot(one.root) == before


@pytest.mark.parametrize("field", [
    {"uiBehavior": "readonly"}, {"name": "X", "uibehavior": "readonly"}, {"name": "X", "uiBehavior": "hidden"},
    {"name": "X", "visibility": {"field": "Record.Name"}}, {"name": "X", "visibility": None},
    {"name": "X", "visibility": ["Record.Name"]},
    {"name": "X", "visibility": [{"operator": "EQUAL", "value": "x"}]},
    {"name": "X", "visibility": [{"field": "Record.Name", "op": "NE", "value": "x"}]},
    {"name": "X", "visibility": [{"field": "Record.Name", "operator": "EQUAL"}]},
    {"name": "X", "visibility": [{"field": "Record.Name", "value": True}]},
    {"name": "X", "visibility": [{"field": "Record.Name", "operator": None, "value": "x"}]},
    None, True, ["X"], {"name": ["X"]}, {"name": " "},
    {"name": "X", "visibility": [{"field": "Record.Name", "operator": "IS", "value": "x"}]}, "", " ",
], ids=["no name", "unknown key", "unknown setting", "not a list", "blank rule", "not a criterion", "no field", "unknown criterion key", "no value",
        "true without quotes", "blank operator", "blank entry", "true", "list", "name not text", "blank name with a key", "unknown operator",
        "empty name", "blank name"])
def test_assembly_refuses_settings_it_would_not_apply(field):
    from scripts.ux._patch_ops import apply_patch

    page = ET.fromstring(f'<FlexiPage xmlns="{NS}"/>')
    for patch in ({"type": "add_facet_field", "after": "Name", "fields": ["Y", field]},
                  {"type": "insert_action", "after": "Edit", "actions": ["Y", field]}):
        with pytest.raises(UxError, match="an entry is a name, or"):
            apply_patch(page, patch, logging.getLogger("x"))


@pytest.mark.parametrize("value", [None, ""], ids=["null", "empty"])
@pytest.mark.parametrize("entry", [
    {"type": "add_facet_field", "after": "Name", "fields": [{"name": "New1__c"}]},
    {"type": "insert_action", "after": "Edit", "actions": [{"name": "New1"}]}], ids=["field", "button"])
def test_a_rule_with_a_blank_value_tests_for_blank_and_stays_as_it_is_written(tmp_path, entry, value):
    entry = copy.deepcopy(entry)
    (entry.get("fields") or entry["actions"])[0]["visibility"] = [{"field": "Record.Name", "operator": "EQUAL", "value": value}]
    one = _OnePage(tmp_path, QUOTE_PAGE, prepare=_with_entry(entry))
    blank = [c for c in one.org.iter(_tag("criteria")) if c.find(_tag("rightValue")) is None]
    assert [c.findtext(_tag("leftValue")) for c in blank] == ["{!Record.Name}"]
    before = _snapshot(one.root)
    assert one.write_back(lambda page: None)
    assert _snapshot(one.root) == before


def _drop_blank_right_values(page):
    """What a retrieve does with them."""
    for criteria in page.iter(_tag("criteria")):
        for right in [r for r in criteria.findall(_tag("rightValue")) if not r.text]:
            criteria.remove(right)


def test_an_entry_with_an_empty_right_value_is_the_blank_rule_a_retrieve_gives(tmp_path):
    rule = ("<visibilityRule><criteria><leftValue>{!Record.Name}</leftValue><operator>EQUAL</operator>"
            "<rightValue/></criteria></visibilityRule>")
    one = _OnePage(tmp_path, ACCOUNT_PAGE, prepare=_with_entry(
        {"type": "insert_after_xml", "anchor": "<identifier>flexipage_tab4</identifier>", "xml": rule}, page=ACCOUNT_PAGE))
    assert len([r for r in one.org.iter(_tag("rightValue")) if not r.text]) == 1
    before = _snapshot(one.root)
    assert one.write_back(_drop_blank_right_values)
    assert _snapshot(one.root) == before


def test_an_org_file_with_an_empty_right_value_is_the_blank_rule(tmp_path):
    one = _OnePage(tmp_path, ASSET_PAGE, "asset_lifecycle_actions=true")

    def blank(page):
        _right_value(page, "Asset.RLM_AmendAsset", None)
        item = next(i for i in page.iter(_tag("valueListItems")) if i.findtext(_tag("value")) == "Asset.RLM_AmendAsset")
        ET.SubElement(next(item.iter(_tag("criteria"))), _tag("rightValue"))

    assert one.write_back(blank)
    assert "value: ''" in one.patch("asset_lifecycle_actions") or 'value: ""' in one.patch("asset_lifecycle_actions")


def _right_value(page, name, value):
    """Gives the one criterion of a button's or field's rule in the org another value; None: blank, as a page has it."""
    item = next((i for i in page.iter(_tag("valueListItems")) if i.findtext(_tag("value")) == name), None)
    criteria = next((_instance(page, f"Record.{name}") if item is None else item).iter(_tag("criteria")))
    for right in criteria.findall(_tag("rightValue")):
        criteria.remove(right)
    if value:
        ET.SubElement(criteria, _tag("rightValue")).text = value


@pytest.mark.parametrize("page, flags, feature, name", [
    (ASSET_PAGE, ("asset_lifecycle_actions=true",), "asset_lifecycle_actions", "Asset.RLM_AmendAsset"),
    (QUOTE_PAGE, (), "utils", "New1__c"),
], ids=["shipped button", "field"])
def test_a_blank_value_changed_in_the_org_and_back_is_written_back(tmp_path, page, flags, feature, name):
    import yaml

    field = {"type": "add_facet_field", "after": "Name", "fields": [
        {"name": name, "visibility": [{"field": "Record.Name", "operator": "EQUAL", "value": ""}]}]}
    one = _OnePage(tmp_path, page, *flags, prepare=None if feature != "utils" else _with_entry(field))

    def values():
        return [c["value"] for e in yaml.safe_load(one.patch(feature))["patches"]
                for i in e.get("actions", []) + e.get("fields", []) if isinstance(i, dict) and i["name"] == name
                for c in i["visibility"]]
    before, template = one.patch(feature), one.template()
    assert values() == [""]
    assert one.write_back(lambda root: _right_value(root, name, "Acme"))
    assert values() == ["Acme"] and one.comes_back()
    assert one.write_back(lambda root: _right_value(root, name, None))
    assert values() == [""] and one.comes_back()
    assert (yaml.safe_load(one.patch(feature)), one.template()) == (yaml.safe_load(before), template)


def test_assembly_refuses_a_required_button_and_a_list_without_dashes():
    from scripts.ux._patch_ops import apply_patch

    page = ET.fromstring(f'<FlexiPage xmlns="{NS}"/>')
    with pytest.raises(UxError, match="an entry is a name, or {name, visibility"):
        apply_patch(page, {"type": "insert_action", "after": "Edit", "actions": [{"name": "X", "uiBehavior": "required"}]},
                    logging.getLogger("x"))
    for patch in ({"type": "add_facet_field", "after": "Name", "fields": {"name": "X", "uiBehavior": "readonly"}},
                  {"type": "insert_action", "after": "Edit", "actions": {"name": "X"}}):
        with pytest.raises(UxError, match="is a list, with a dash before each entry"):
            apply_patch(page, patch, logging.getLogger("x"))


DRAFT, OTHER = ([{"field": "Record.Status", "operator": "EQUAL", "value": value}] for value in ("Draft", "Other"))


def _patched_with(*patches):
    """Adds the patches (feature, type, the entry's names) to the Quote page's files, each after its feature's others."""
    import yaml

    def prepare(flexipages):
        for feature, kind, entry in patches:
            path = flexipages / "patches" / feature / QUOTE_PAGE.replace(".flexipage-meta.xml", ".yml")
            data = yaml.safe_load(path.read_text(encoding="utf-8"))
            after, key = {"insert_action": ("Edit", "actions"), "add_facet_field": ("Description", "fields")}[kind]
            data["patches"].append({"type": kind, "after": after, key: entry})
            path.write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")
    return prepare


@pytest.mark.parametrize("kind, first, second", [
    ("insert_action", None, {"name": "Edit", "visibility": DRAFT}),
    ("insert_action", {"name": "New2", "visibility": OTHER}, {"name": "New2", "visibility": DRAFT}),
    ("insert_action", "New2", {"name": "New2", "visibility": DRAFT}),
    ("add_facet_field", None, {"name": "ExpirationDate", "visibility": DRAFT}),
    ("add_facet_field", "RLM_New__c", {"name": "RLM_New__c", "uiBehavior": "readonly"}),
])
def test_assembly_refuses_other_settings_for_what_the_page_has(tmp_path, kind, first, second):
    """They would not be applied: a button meant for some users would show to everyone."""
    with pytest.raises(UxError, match=f"approvals/RLM_Quote_Record_Page.yml: {kind}: the page has '.*' already, with other settings"):
        _OnePage(tmp_path, QUOTE_PAGE, prepare=_patched_with(*[("approvals", kind, [e]) for e in (first, second) if e]))


def _set_rule(name, value):
    """Gives the button or field a rule in the org, or takes it off."""
    def edit(root):
        item = next((i for i in root.iter(_tag("valueListItems")) if i.findtext(_tag("value")) == name), None)
        item = _instance(root, f"Record.{name}") if item is None else item
        for rule in item.findall(_tag("visibilityRule")):
            item.remove(rule)
        if value:
            item.extend(_xml_items(RULE.replace("Record.Name", "Record.Status").replace(">x<", f">{value}<")))
    return edit


@pytest.mark.parametrize("kind, name", [("insert_action", "New2"), ("add_facet_field", "RLM_New__c")])
@pytest.mark.parametrize("start", [None, DRAFT], ids=["bare", "with a rule"])
def test_an_edit_reaches_every_patch_that_names_the_button_or_field(tmp_path, kind, name, start):
    """A build can have either feature without the other."""
    import yaml

    def entry(rule):
        return {"name": name, "visibility": rule} if rule else name

    def said():
        return [e for feature in ("utils", "approvals") for p in yaml.safe_load(one.patch(feature))["patches"]
                for e in p.get("actions", p.get("fields", [])) if name in (e, isinstance(e, dict) and e["name"])]
    one = _OnePage(tmp_path, QUOTE_PAGE, prepare=_patched_with(*[(f, kind, [entry(start)]) for f in ("utils", "approvals")]))
    before = _snapshot(one.root)
    assert one.write_back(lambda root: None)
    assert _snapshot(one.root) == before
    for value, rule in (("Other", OTHER), (None, None), ("Draft", DRAFT)):
        assert one.write_back(_set_rule(name, value))
        assert said() == [entry(rule)] * 2
        assert one.comes_back()


@pytest.mark.parametrize("kind, first, second", [
    ("insert_action", {"name": "New2", "visibility": DRAFT}, "New2"),
    ("add_facet_field", {"name": "RLM_New__c", "visibility": DRAFT}, "RLM_New__c"),
])
def test_a_name_alone_beside_an_entry_with_a_rule_stays_a_name(tmp_path, kind, first, second):
    """One feature shows it to everyone, the other to some: the page has the rule of the first."""
    import yaml

    one = _OnePage(tmp_path, QUOTE_PAGE, prepare=_patched_with(*[("approvals", kind, [e]) for e in (first, second)]))
    before = _snapshot(one.root)
    assert one.write_back(lambda root: None)
    assert _snapshot(one.root) == before
    assert one.write_back(_set_rule(second, "Other"))
    assert [p.get("actions", p.get("fields")) for p in yaml.safe_load(one.patch("approvals"))["patches"][-2:]] == [
        [{**first, "visibility": OTHER}], [second]]


# --- an entry that assembly could not place was never on the page: the org did not remove it --------


def test_an_entry_whose_neighbor_is_gone_is_not_deleted_by_the_next_write_back(tmp_path, caplog):
    """One org loses the neighbor while the entry's flag is off. Another is built with the flag on, and nobody edits it."""
    one = _OnePage(tmp_path, QUOTE_PAGE)
    assert one.write_back(lambda page: _take(page, "Record.Description"))
    one.flags = ("asset_lifecycle_actions=true",)
    one.org = one.assembled("org")
    before = _snapshot(one.root)
    with caplog.at_level(logging.WARNING):
        assert one.write_back(lambda page: None)
    assert _snapshot(one.root) == before
    assert "RLM_Renewal_Quantity_Applied__c" in one.patch("asset_lifecycle_actions")
    assert re.search(r"could not apply asset_lifecycle_actions: add fields to Quote Information: RLM_Renewal_Quantity_Applied__c "
                     r".*anchor 'Description' not found.* stays as it is", caplog.text)


#: What a message must say of an entry that is to stay: a write-back removes what the org does not have yet.
DEPLOY_FIRST = "reassemble and deploy, and only then retrieve and write back again: until the org has this change, a write-back removes it"


def test_the_advice_of_the_warning_keeps_the_entry(tmp_path, caplog):
    """After the write-back: correct the entry, reassemble, deploy, retrieve, write back. `ux_tool.py deploy` alone sends
    the page as it was retrieved."""
    one = _OnePage(tmp_path, QUOTE_PAGE, prepare=_with_entry(UNPLACED["field"]))
    with caplog.at_level(logging.WARNING):
        assert one.write_back(_added("Record.Name"))
    assert re.search(f"stays as it is. Delete it, or, once the org's edits are written back, correct it, {DEPLOY_FIRST}", caplog.text)
    corrected = {**UNPLACED["field"], "after": "Name"}
    _set_last_entry(one, corrected)
    one.org = one.assembled("org")
    assert _find_item(one.org, "org_new") and _find_item(one.org, "Record.New1__c")
    assert one.write_back(lambda page: None)
    assert _last_entry(one) == corrected
    _set_last_entry(one, {**corrected, "fields": ["New1__c", "New2__c"]})
    assert one.write_back(lambda page: None)  # without the deploy
    assert _last_entry(one) == corrected


def _set_last_entry(one, entry):
    """Puts ``entry`` in the place of the last one of utils; None takes that one out."""
    import yaml

    path = one.flexipages / "patches" / "utils" / one.page.replace(".flexipage-meta.xml", ".yml")
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    data["patches"][-1:] = [entry] if entry else []
    path.write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")


def _with_entry(entry, feature="utils", page=QUOTE_PAGE):
    """Adds ``entry`` as the last of the page's patch file of ``feature``."""
    import yaml

    def prepare(flexipages):
        path = flexipages / "patches" / feature / page.replace(".flexipage-meta.xml", ".yml")
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
        data["patches"].append(entry)
        path.write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")
    return prepare


def _last_entry(one, feature="utils"):
    import yaml

    return yaml.safe_load(one.patch(feature))["patches"][-1]


NEW_ITEM = ("<itemInstances><componentInstance><componentName>flexipage:richText</componentName>"
            "<identifier>new_item</identifier></componentInstance></itemInstances>")
GONE = "<identifier>gone</identifier>"
ORG_NEW_ANCHOR = "<identifier>org_new</identifier>\n            </componentInstance>\n        </itemInstances>"
QUOTE_NAME_ANCHOR = ("<identifier>RecordNameField</identifier>\n            </fieldInstance>\n        </itemInstances>")
#: One entry of each type, with a neighbor that the page does not have.
UNPLACED = {
    "button": {"type": "insert_action", "after": "Gone", "actions": ["New1"]},
    "button, one there": {"type": "insert_action", "after": "Gone", "actions": ["Edit", "New1"]},
    "line column": {"type": "add_sales_txn_line_editor_field", "after": "Gone", "fields": ["New1__c"]},
    "field": {"type": "add_facet_field", "after": "Gone", "fields": ["New1__c"]},
    "field with settings": {"type": "add_facet_field", "after": "Gone", "fields": [
        {"name": "New1__c", "uiBehavior": "readonly", "visibility": [{"field": "Record.Name", "operator": "NE", "value": ""}]}]},
    "field, one there": {"type": "add_facet_field", "after": "Gone", "fields": ["RLM_Payment_Terms__c", "New1__c"]},
    "component": {"type": "add_component", "region": "gone", "component": "flexipage:richText", "identifier": "new_item"},
    "property": {"type": "add_component_property", "component_identifier": "gone", "property": "p", "values": ["a"]},
    "item": {"type": "insert_after_xml", "anchor": GONE, "xml": NEW_ITEM},
    "rule": {"type": "insert_after_xml", "anchor": GONE, "xml": RULE},
    "removal": {"type": "remove_action", "action": "Gone"},
}


@pytest.mark.parametrize("field", ["Record.X", {"name": "Record.X"}, " Record.X", "{!Record.X}"])
def test_a_patched_field_is_named_without_record(field):
    """It would become Record.Record.X."""
    from scripts.ux._patch_ops import apply_patch

    with pytest.raises(UxError, match="needs the API name of a field, without 'Record.' before it"):
        apply_patch(ET.fromstring(f'<FlexiPage xmlns="{NS}"/>'), {"type": "add_facet_field", "after": "Name", "fields": [field]},
                    logging.getLogger("x"))


@pytest.mark.parametrize("value", [True, 3])
def test_a_property_that_yaml_does_not_read_as_text_is_refused(tmp_path, value):
    entry = {**UNPLACED["component"], "region": "header", "properties": {"wide": value, "body": None}}
    with pytest.raises(UxError, match="utils/RLM_Quote_Record_Page.yml: .*needs the value of wide in quotes"):
        _OnePage(tmp_path, QUOTE_PAGE, prepare=_with_entry(entry))


def _ruled(key, rule=RULE):
    return lambda page: _instance(page, key).extend(_xml_items(rule))


def _with_values(root, key, values):
    prop = next(p for p in _instance(root, key) if p.findtext(_tag("name")) == "p")
    for child in list(prop)[1:]:
        prop.remove(child)
    prop.extend(_xml_items(values))


@pytest.mark.parametrize("entry, edit, reason", [
    ({}, _ruled("flexipage_tab4"), "flexipage_tab4 has a visibility rule in the org, which an add_component entry cannot hold"),
    ({"type": "add_component_property", "component_identifier": "flexipage_tab4", "property": "p", "values": ["a"]},
     lambda page: _with_values(page, "flexipage_tab4", "<value>a</value>"), "the org gave 'p' a single value"),
    ({"type": "insert_after_xml", "anchor": "<identifier>flexipage_tab4</identifier>", "xml": RULE},
     lambda page: next(_instance(page, "flexipage_tab4").iter(_tag("rightValue"))).__setattr__("text", "y"),
     "the org changed the visibilityRule of the entry"),
], ids=["a rule on a patched tab", "one value for a list", "a patched rule edited"])
def test_a_stop_gives_the_reason_and_the_next_step(tmp_path, entry, edit, reason):
    one = _OnePage(tmp_path, ACCOUNT_PAGE, prepare=_with_entry(entry, page=ACCOUNT_PAGE) if entry else None)
    with pytest.raises(UxError) as stopped:
        one.write_back(edit, stops=False)
    said = str(stopped.value)
    assert f"{ACCOUNT_PAGE}: utils: " in said
    assert reason in said
    assert "What to do: change the entry in templates/flexipages/patches/<feature>/<page>.yml by hand" in said
    assert "writeback --name <page file> --apply" in said
    guide, heading = re.search(r'(docs/\S+\.md), "(.*)"', said).groups()
    assert f"### {heading}\n" in (REPO_ROOT / guide).read_text(encoding="utf-8")


@pytest.mark.parametrize("patched", [True, False])
def test_a_carriage_return_in_a_value_comes_back(tmp_path, patched):
    def no_patches(flexipages):
        shutil.rmtree(flexipages / "patches")
    one = _OnePage(tmp_path, QUOTE_PAGE, prepare=None if patched else no_patches)
    assert one.write_back(_with_property("force_highlightsPanel", "<value>a&#13;\nb&#13;c</value>"))
    assert one.comes_back()
    assert "a\r\nb\rc" in [v.text for v in one.assembled().iter(_tag("value"))]


def test_a_carriage_return_in_a_patched_item_comes_back(tmp_path):
    text = "<componentInstanceProperties><name>richTextValue</name><value>a&#13;b</value></componentInstanceProperties>"
    entry = {"type": "insert_after_xml", "anchor": QUOTE_NAME_ANCHOR,
             "xml": NEW_ITEM.replace("<componentName>", text.replace("a&#13;b", "x") + "<componentName>")}
    one = _OnePage(tmp_path, QUOTE_PAGE, prepare=_with_entry(entry))

    def edit(page):
        _take(page, "new_item")
        _place(page, _new_component("new_item", properties=text), "RecordNameField")
    assert one.write_back(edit)
    assert one.comes_back()
    assert "a\rb" in [v.text for v in one.assembled().iter(_tag("value"))]
    assert "new_item" not in one.template()


def test_a_value_that_yaml_does_not_give_back_stops(tmp_path, monkeypatch):
    from scripts.ux import _writeback

    monkeypatch.setattr(_writeback, "rewrite_patch_entries", lambda *_: None)
    monkeypatch.setattr(_writeback, "_dump", lambda data, flush=False: "patches: []\n")
    one = _OnePage(tmp_path, ORDER_PAGE)
    with pytest.raises(UxError, match="RLM_Order_Record_Page.*would not give a value of this file back"):
        one.write_back(_moved("RecordBilling_Profile__cField", "Record.OpportunityId"), stops=False)


@pytest.mark.parametrize("entry", UNPLACED.values(), ids=list(UNPLACED))
def test_an_unplaced_entry_stays_as_it_is_and_the_edits_beside_it_are_written_back(tmp_path, caplog, entry):
    # The approvals patch adds the field that "one there" names too.
    one = _OnePage(tmp_path, QUOTE_PAGE, prepare=_with_entry(entry, "personas"))
    before = _snapshot(one.root)
    with caplog.at_level(logging.WARNING):
        assert one.write_back(lambda page: None)
    assert _snapshot(one.root) == before
    assert "stays as it is" in caplog.text
    assert one.write_back(lambda page: _place(page, _new_component("org_new", "c:org"), "Record.Name"))
    assert "org_new" in one.template()
    assert one.comes_back()
    assert _last_entry(one, "personas") == entry


def test_a_patched_component_placed_without_its_neighbor_goes_when_the_org_removes_it(tmp_path):
    """Assembly warns, but the component was on the page."""
    entry = {**UNPLACED["component"], "region": "header", "after_identifier": "gone"}
    one = _OnePage(tmp_path, QUOTE_PAGE, prepare=_with_entry(entry))
    assert one.write_back(lambda page: _take(page, "new_item"))
    assert one.comes_back()
    assert "new_item" not in one.patch("utils")


def test_an_unplaced_property_that_would_fit_again_stops(tmp_path):
    """The org got the component, without the property."""
    one = _OnePage(tmp_path, QUOTE_PAGE, prepare=_with_entry(UNPLACED["property"]))
    with pytest.raises(UxError, match="so the org did not remove the property p\\."):
        one.write_back(lambda page: _place(page, _new_component("gone", "c:org"), "Record.Name"), stops=False)


def test_an_unplaced_entry_names_only_what_was_never_there(tmp_path):
    """The org has the neighbor now, but not the button or field; it removed the one that was there before."""
    one = _OnePage(tmp_path / "1", QUOTE_PAGE, prepare=_with_entry({**UNPLACED["button"], "actions": ["Delete", "New1"]}))

    def edit(page):
        _add_value(page, "Gone")
        buttons = _list_of(page, "force_highlightsPanel", "actionNames")
        buttons.remove(next(b for b in buttons if b.findtext(_tag("value")) == "Delete"))
    with pytest.raises(UxError, match="so the org did not remove New1\\."):
        one.write_back(edit, stops=False)
    fields = {**UNPLACED["field, one there"], "after": "New2__c"}
    two = _OnePage(tmp_path / "2", QUOTE_PAGE, prepare=_with_entry(fields, "personas"))

    def edit(page):
        _take(page, "Record.RLM_Payment_Terms__c")
        _place(page, _new_field("New2__c"), "Record.Name")
    with pytest.raises(UxError, match="so the org did not remove Record.New1__c\\."):
        two.write_back(edit, stops=False)


@pytest.mark.parametrize("known", ["template", "later patch"])
def test_an_unplaced_item_whose_identifier_the_page_has_for_another_component_stays(tmp_path, known):
    other = NEW_ITEM.replace("flexipage:richText", "c:other")

    def prepare(flexipages):
        _with_entry(UNPLACED["item"])(flexipages)
        if known == "template":
            path = flexipages / "base" / QUOTE_PAGE
            root = ET.parse(path).getroot()
            _place(root, _xml_items(other)[0], "RecordNameField")
            ET.register_namespace("", _tag("")[1:-1])
            path.write_text(ET.tostring(root, encoding="unicode"), encoding="utf-8")
        else:
            _with_entry({**UNPLACED["item"], "anchor": QUOTE_NAME_ANCHOR, "xml": other}, "personas")(flexipages)
    one = _OnePage(tmp_path, QUOTE_PAGE, prepare=prepare)
    assert one.write_back(lambda page: None)
    assert one.comes_back()
    assert _last_entry(one) == UNPLACED["item"]


def test_an_unplaced_item_does_not_go_with_another_component_under_its_identifier(tmp_path):
    """The org removed the template's component, and has the neighbor that the entry names."""
    neighbor = _new_component("org_new", "c:org")
    entry = {**UNPLACED["item"], "anchor": ORG_NEW_ANCHOR}

    def prepare(flexipages):
        path = flexipages / "base" / QUOTE_PAGE
        text = path.read_text(encoding="utf-8")
        path.write_text(text.replace(QUOTE_NAME_ANCHOR, QUOTE_NAME_ANCHOR + NEW_ITEM.replace("flexipage:richText", "c:other")),
                        encoding="utf-8")
        _with_entry(entry)(flexipages)
    one = _OnePage(tmp_path, QUOTE_PAGE, prepare=prepare)

    def edit(page):
        _take(page, "new_item")
        _place(page, neighbor, "RecordNameField")
    with pytest.raises(UxError, match="so the org did not remove new_item\\."):
        one.write_back(edit, stops=False)


def test_a_related_lists_button_that_a_patch_adds_too_can_move_to_another_list(tmp_path):
    entry = {**UNPLACED["button"], "after": "Edit", "actions": ["NewQuote"]}
    one = _OnePage(tmp_path, ACCOUNT_PAGE, prepare=_with_entry(entry, page=ACCOUNT_PAGE))

    def edit(page):
        source = _list_of(page, "lst_dynamicRelatedList4", "actionNames")
        button = next(b for b in source if b.findtext(_tag("value")) == "NewQuote")
        source.remove(button)
        _list_of(page, "lst_dynamicRelatedList", "actionNames").append(button)
    assert one.write_back(edit)
    assert one.comes_back()
    assert _last_entry(one) == entry


def test_a_placed_item_that_the_org_replaced_under_its_identifier_is_written_back(tmp_path):
    one = _OnePage(tmp_path, QUOTE_PAGE, prepare=_with_entry({**UNPLACED["item"], "anchor": QUOTE_NAME_ANCHOR}))

    def edit(page):
        _take(page, "new_item")
        _place(page, _new_component("new_item", "c:other"), "RecordNameField")
    assert one.write_back(edit)
    assert one.comes_back()
    assert "c:other" in one.patch("utils") and "new_item" not in one.template()


def test_a_placed_item_that_the_template_has_too_does_not_stop_an_unedited_page(tmp_path):
    def prepare(flexipages):
        path = flexipages / "base" / QUOTE_PAGE
        text = path.read_text(encoding="utf-8")
        assert text.count(QUOTE_NAME_ANCHOR) == 1
        path.write_text(text.replace(QUOTE_NAME_ANCHOR, QUOTE_NAME_ANCHOR + NEW_ITEM), encoding="utf-8")
        _with_entry({**UNPLACED["item"], "anchor": QUOTE_NAME_ANCHOR})(flexipages)
    one = _OnePage(tmp_path, QUOTE_PAGE, prepare=prepare)
    assert one.write_back(lambda page: None, stops=False)
    assert one.comes_back()


def test_an_unplaced_display_field_stays_as_it_is(tmp_path):
    """The Asset page has no displayFields list."""
    entry = {"type": "add_display_field", "field": "New1__c"}
    one = _OnePage(tmp_path, ASSET_PAGE, "asset_lifecycle_actions=true",
                   prepare=_with_entry(entry, "asset_lifecycle_actions", ASSET_PAGE))
    assert not [p for p in one.org.iter(_tag("componentInstanceProperties")) if p.findtext(_tag("name")) == "displayFields"]
    before = _snapshot(one.root)
    assert one.write_back(lambda page: None)
    assert _snapshot(one.root) == before


def test_an_unplaced_display_field_that_another_list_got_is_not_lost(tmp_path):
    one = _OnePage(tmp_path, ASSET_PAGE, "asset_lifecycle_actions=true",
                   prepare=_with_entry({"type": "add_display_field", "field": "Name"}, "asset_lifecycle_actions", ASSET_PAGE))

    def edit(page):
        for key, prop, value in (("org_1", "displayFields", "Status"), ("org_2", "relatedListFieldAliases", "Name")):
            page.find(_tag("flexiPageRegions")).insert(0, _new_component(key, "c:org", (
                f"<componentInstanceProperties><name>{prop}</name><valueList><valueListItems><value>{value}</value>"
                "</valueListItems></valueList></componentInstanceProperties>")))
    with pytest.raises(UxError, match="so the org did not remove Name"):
        one.write_back(edit, stops=False)


def test_a_property_that_an_earlier_patch_set_is_not_copied_into_a_later_one(tmp_path):
    """The later entry was not applied: what the org has is the earlier one's."""
    entry = {"type": "add_component_property", "component_identifier": "flexipage_richText_new", "property": "p"}
    component = {"type": "add_component", "region": "header", "component": "flexipage:richText",
                 "identifier": "flexipage_richText_new"}

    def prepare(flexipages):
        for new in (component, {**entry, "values": ["a"]}):
            _with_entry(new)(flexipages)
        _with_entry({**entry, "values": ["b"]}, "personas")(flexipages)
    one = _OnePage(tmp_path, QUOTE_PAGE, prepare=prepare)
    before = _snapshot(one.root)
    assert one.write_back(lambda page: None)
    assert _snapshot(one.root) == before

    def edit(page):
        next(v for v in _instance(page, "flexipage_richText_new").iter(_tag("value"))).text = "c"
    assert one.write_back(edit)
    assert (_last_entry(one)["values"], _last_entry(one, "personas")["values"]) == (["c"], ["b"])
    assert one.comes_back()


BACK_VALUE = "<value>Back1</value>\n                        </valueListItems>"


def _add_value(page, value):
    """One more button in the highlights panel, after Edit."""
    buttons = _list_of(page, "force_highlightsPanel", "actionNames")
    place = next(i for i, b in enumerate(buttons) if b.findtext(_tag("value")) == "Edit") + 1
    buttons.insert(place, _xml_items(f"<valueListItems><value>{value}</value></valueListItems>")[0])


def _new_field(name):
    return _xml_items(f"<itemInstances><fieldInstance><fieldInstanceProperties><name>uiBehavior</name><value>none</value>"
                      f"</fieldInstanceProperties><fieldItem>Record.{name}</fieldItem><identifier>Record{name}Field</identifier>"
                      "</fieldInstance></itemInstances>")[0]


def test_an_unplaced_field_that_the_org_has_gets_its_new_neighbor(tmp_path):
    """The org was built before the neighbor was lost, or someone added the field by hand."""
    one = _OnePage(tmp_path, QUOTE_PAGE, prepare=_with_entry(UNPLACED["field"]))
    assert one.write_back(lambda page: _place(page, _new_field("New1__c"), "Record.Name"))
    assert _last_entry(one) == {**UNPLACED["field"], "after": "Name"}
    assert one.comes_back()


@pytest.mark.parametrize("entry, edit", [
    ({"type": "insert_after_xml", "anchor": BACK_VALUE, "xml": "<valueListItems><value>New1</value></valueListItems>"},
     lambda page: _add_value(page, "Back1")),
    # The neighbor is back without the field: with the entry the next build would show it, without it the entry is lost.
    ({"type": "add_facet_field", "after": "Back__c", "fields": ["New1__c"]},
     lambda page: _place(page, _new_field("Back__c"), "Record.Name")),
    ({"type": "add_facet_field", "after": "Gone", "fields": ["New2__c", "New1__c"]},
     lambda page: _place(page, _new_field("New2__c"), "Record.Name")),
    ({"type": "insert_after_xml", "anchor": "<identifier>org_new</identifier>", "xml": RULE}, _added("Record.Name")),
    ({"type": "add_component", "region": "header", "component": "flexipage:richText", "identifier": "new_item"},
     lambda page: None),
], ids=["button's neighbor back", "neighbor back", "only one of two", "rule's component back", "control: a component with a region is placed"])
def test_an_entry_that_was_never_on_the_page_is_not_taken_for_removed(tmp_path, caplog, entry, edit):
    one = _OnePage(tmp_path, QUOTE_PAGE, prepare=_with_entry(entry))
    if entry["type"] == "add_component":
        assert one.write_back(lambda page: _take(page, "new_item"))
        assert _last_entry(one) != entry
        return
    with pytest.raises(UxError, match="was not on the page before the edit.*so the org did not remove"):
        one.write_back(edit, stops=False)


def _texts(page):
    return Counter(e.text for e in page.iter() if (e.text or "").strip())


@pytest.mark.parametrize("entry, edit, less, again", [
    ({"type": "add_facet_field", "after": "Back__c", "fields": ["New1__c"]},
     lambda page: _place(page, _new_field("Back__c"), "Record.Name"), None, {}),
    ({"type": "add_facet_field", "after": "Gone", "fields": ["New2__c", "New1__c"]},
     lambda page: _place(page, _new_field("New2__c"), "Record.Name"), {"fields": ["New2__c"]}, {"after": "Name"}),
    ({"type": "insert_action", "after": "Back1", "actions": ["New1"]}, lambda page: _add_value(page, "Back1"), None, {}),
    ({"type": "insert_action", "after": "Back1", "actions": ["New"]}, lambda page: _add_value(page, "Back1"), None, {}),
    ({"type": "insert_after_xml", "anchor": "<identifier>org_new</identifier>", "xml": RULE}, _added("Record.Name"), None, {}),
    ({"type": "insert_after_xml", "anchor": ORG_NEW_ANCHOR, "xml": NEW_ITEM.replace("flexipage:richText", "c:x")},
     _added("Record.Name"), None, {}),
    ({"type": "add_component", "region": "gone", "component": "c:x", "identifier": "new_item"},
     lambda page: page.insert(0, _xml_items("<flexiPageRegions><name>gone</name><type>Facet</type></flexiPageRegions>")[0]), None, {}),
    ({"type": "add_component_property", "component_identifier": "org_new", "property": "p", "values": ["a"]},
     _added("Record.Name"), None, {}),
], ids=["neighbor back", "only one of two", "button's neighbor back", "button that other lists have", "rule's component back",
        "item's neighbor back", "component's region back", "property's component back"])
def test_the_advice_of_the_stop_keeps_the_entry_and_the_orgs_edit(tmp_path, entry, edit, less, again):
    """Take out what the org lacks, write back, put it back, reassemble, deploy, retrieve, write back."""
    one = _OnePage(tmp_path, QUOTE_PAGE, prepare=_with_entry(entry))
    with pytest.raises(UxError, match="Take it out of the entry .* run the write-back again. To keep it, then put it back with a "
                                      f"neighbor that is there, {DEPLOY_FIRST}. A deploy before the org's edits are written back undoes them"):
        one.write_back(edit, stops=False)
    _set_last_entry(one, less and {**entry, **less})
    assert one.write_back(lambda page: None)
    assert one.comes_back()
    if less:
        _set_last_entry(one, {**entry, **again})
    else:
        _with_entry({**entry, **again})(one.flexipages)
    had = _texts(one.org)
    one.org = one.assembled("org")
    assert not had - _texts(one.org) and _texts(one.org) - had
    before = _snapshot(one.root)
    assert one.write_back(lambda page: None)
    assert _snapshot(one.root) == before


def _back(*properties, rule=""):
    """The component that the unplaced entry names is in the org."""
    return lambda page: _place(page, _new_component("back", properties="".join(properties), rule=rule), "Record.Name")


BACK = "<identifier>back</identifier>"
PROPERTY = {"type": "add_component_property", "component_identifier": "back", "property": "p", "values": ["a", "b"]}


def _p(*values):
    return ("<componentInstanceProperties><name>p</name><valueList>"
            + "".join(f"<valueListItems><value>{v}</value></valueListItems>" for v in values)
            + "</valueList></componentInstanceProperties>")


@pytest.mark.parametrize("entry, edit, expected", [
    ({"type": "insert_after_xml", "anchor": BACK, "xml": RULE}, _back(rule=RULE), {}),
    (PROPERTY, _back(_p("a", "b")), {}),
    (PROPERTY, _back(_p("a")), {"values": ["a"]}),
    (PROPERTY, _back(_p("z")), {"values": ["z"]}),
    ({"type": "add_facet_field", "after": "Gone", "fields": ["Description", "New1__c"]},
     lambda page: _place(page, _new_field("New1__c"), "Record.Name"), {"after": "Name", "fields": ["New1__c"]}),
    (UNPLACED["field with settings"], lambda page: _place(page, _new_field("New1__c"), "Record.Name"),
     {"after": "Name", "fields": ["New1__c"]}),
], ids=["rule", "property", "property, one value", "property, other value", "field beside a template field", "field, no rule"])
def test_an_unplaced_entry_whose_content_the_org_has_follows_the_org(tmp_path, entry, edit, expected):
    one = _OnePage(tmp_path, QUOTE_PAGE, prepare=_with_entry(entry))
    rules = one.template().count("<visibilityRule>")
    assert one.write_back(edit)
    assert _last_entry(one) == {**entry, **expected}
    assert one.comes_back()
    assert one.template().count("<visibilityRule>") == rules  # the feature's content is not in the template
    assert "<name>p</name>" not in one.template() and "New1__c" not in one.template()


@pytest.mark.parametrize("page, flags, key", [
    (QUOTE_PAGE, (), "runtime_sales_pathassistant_pathAssistant"),
    (ACCOUNT_PAGE, (), "runtime_revenue_invoice_settlement_settlementAndAdjustments"),
])
def test_a_shipped_rule_whose_component_left_the_template_comes_back_from_an_older_org(tmp_path, page, flags, key):
    older = _OnePage(tmp_path / "older", page, *flags).org

    def without(flexipages):
        path = flexipages / "base" / page
        root = ET.fromstring(path.read_text(encoding="utf-8"))
        _take(root, key)
        path.write_text(ET.tostring(root, encoding="unicode"), encoding="utf-8")
    one = _OnePage(tmp_path / "now", page, *flags, prepare=without)
    patches = {p: p.read_text(encoding="utf-8") for p in one.flexipages.glob("patches/*/*.yml")}

    def edit(root):
        root[:] = list(older)
    assert one.write_back(edit)
    assert one.comes_back()
    assert patches == {p: p.read_text(encoding="utf-8") for p in patches}


@pytest.mark.parametrize("entry, edit, reason", [
    ({"type": "insert_after_xml", "anchor": BACK, "xml": RULE},
     lambda page: _place(page, _new_component("other", rule=RULE), "Record.Name"), "is on another component in the org"),
    ({"type": "insert_after_xml", "anchor": "<!--gone-->", "xml": "<valueListItems><value>New1</value></valueListItems>"},
     lambda page: _add_value(page, "New1"), "without .*New1"),
    (PROPERTY, _back("<componentInstanceProperties><name>p</name><value>z</value></componentInstanceProperties>"),
     "a single value"),
], ids=["rule on another component", "bare value", "one value for a list"])
def test_what_an_unplaced_entry_adds_does_not_go_into_the_template(tmp_path, entry, edit, reason):
    one = _OnePage(tmp_path, QUOTE_PAGE, prepare=_with_entry(entry))
    with pytest.raises(UxError, match=reason):
        one.write_back(edit, stops=False)


@pytest.mark.parametrize("entry, properties", [
    (UNPLACED["item"], "<componentInstanceProperties><name>richTextValue</name><value>mine</value></componentInstanceProperties>"),
    ({**UNPLACED["component"], "properties": {"richTextValue": "ours"}}, ""),
], ids=["item", "component"])
def test_an_unplaced_entry_is_not_replaced_by_other_content_under_its_identifier(tmp_path, entry, properties):
    one = _OnePage(tmp_path, QUOTE_PAGE, prepare=_with_entry(entry))

    def edit(page):
        region = _xml_items("<flexiPageRegions><name>gone</name><type>Facet</type></flexiPageRegions>")[0]
        region.insert(0, _new_component("new_item", properties=properties))
        page.insert(0, region)
    with pytest.raises(UxError, match="utils: .*the org has its item with other content"):
        one.write_back(edit, stops=False)


FEATURE_ITEM = NEW_ITEM.replace("flexipage:richText", "c:rlmFeature")


@pytest.mark.parametrize("entry, component", [
    ({**UNPLACED["component"], "component": "c:rlmFeature"}, "c:rlmFeature"),
    ({**UNPLACED["item"], "xml": FEATURE_ITEM}, "c:rlmFeature"),
    (UNPLACED["item"], "flexipage:richText"),
], ids=["component", "item", "standard part"])
def test_a_features_component_put_on_the_page_by_hand_does_not_go_into_the_template(tmp_path, entry, component):
    """Lightning App Builder gives it an identifier of its own."""
    one = _OnePage(tmp_path, QUOTE_PAGE, prepare=_with_entry(entry))
    with pytest.raises(UxError, match="utils: .*a new item that can be the one it adds: by_hand"):
        one.write_back(lambda page: _place(page, _new_component("by_hand", component), "Record.Name"), stops=False)


@pytest.mark.parametrize("entry", [
    {**UNPLACED["component"], "region": "header", "component": "c:rlmFeature", "identifier": "by_hand"},
    {**UNPLACED["item"], "xml": FEATURE_ITEM.replace("new_item", "by_hand")},
], ids=["component", "item"])
def test_an_entry_given_the_identifier_of_the_one_put_there_by_hand_holds_it(tmp_path, entry):
    """What the guide says to do about that stop."""
    one = _OnePage(tmp_path, QUOTE_PAGE, prepare=_with_entry(entry))
    if entry["type"] == "add_component":
        _take(one.org, "by_hand")
    assert one.write_back(lambda page: _place(page, _new_component("by_hand", "c:rlmFeature"), "force_highlightsPanel"))
    assert one.comes_back()
    assert "by_hand" in one.patch("utils") and "by_hand" not in one.template()


@pytest.mark.parametrize("entry, later", [
    ({**UNPLACED["component"], "component": "c:rlmFeature"},
     {"type": "add_component", "region": "header", "component": "c:rlmFeature", "identifier": "other"}),
    ({**UNPLACED["item"], "xml": FEATURE_ITEM},
     {"type": "add_component", "region": "header", "component": "c:rlmFeature", "identifier": "other"}),
    ({**UNPLACED["item"], "xml": NEW_ITEM + NEW_ITEM.replace("new_item", "other")},
     {"type": "add_component", "region": "header", "component": "flexipage:richText", "identifier": "other"}),
    ({"type": "insert_after_xml", "anchor": "<!--gone-->", "xml": "<valueListItems><value>New</value></valueListItems>"},
     {"type": "insert_action", "after": "Edit", "actions": ["New"]}),
    (UNPLACED["removal"], {"type": "insert_action", "after": "Edit", "actions": ["Gone"]}),
], ids=["component", "item", "one of two items", "button", "removed button"])
def test_what_a_later_patch_adds_is_not_new_in_the_org(tmp_path, entry, later):
    def prepare(flexipages):
        _with_entry(entry)(flexipages)
        _with_entry(later)(flexipages)
    one = _OnePage(tmp_path, QUOTE_PAGE, prepare=prepare)
    before = _snapshot(one.root)
    assert one.write_back(lambda page: None)
    assert _snapshot(one.root) == before


@pytest.mark.parametrize("kind, after, names, edit", [
    ("add_facet_field", "ExpirationDate", ["F1__c", "G1__c"], lambda page: _place(page, _new_field("F1__c"), "Record.Name")),
    ("insert_action", "Delete", ["F1", "G1"], lambda page: _add_value(page, "F1")),
])
def test_an_unplaced_entry_keeps_what_a_later_patch_adds_too(tmp_path, kind, after, names, edit):
    """A build without personas would never get it."""
    key = "fields" if kind == "add_facet_field" else "actions"

    def prepare(flexipages):
        _with_entry({"type": kind, "after": "Gone", key: names})(flexipages)
        _with_entry({"type": kind, "after": after, key: names[1:]}, "personas")(flexipages)
    one = _OnePage(tmp_path, QUOTE_PAGE, prepare=prepare)
    with pytest.raises(UxError, match=f"utils: .*so the org did not remove .*{names[1]}"):
        one.write_back(edit, stops=False)


@pytest.mark.parametrize("names", [["New"], ["New", "MyButton"]])
def test_a_button_that_other_lists_have_does_not_go_into_the_template(tmp_path, names):
    one = _OnePage(tmp_path, QUOTE_PAGE, prepare=_with_entry({"type": "insert_action", "after": "Back1", "actions": names}))

    def edit(page):
        for name in [*reversed(names), "Back1"]:
            _add_value(page, name)
    with pytest.raises(UxError, match="utils: .*cannot be told to be the entry's: New is new in actionNames of force_highlightsPanel"):
        one.write_back(edit, stops=False)


def test_the_orgs_new_button_can_be_moved_from_the_template_into_the_entry(tmp_path):
    """What the guide says to do about that stop. The button keeps its rule, and the entry its other button."""
    from scripts.ux._xml import write_xml

    entry = {"type": "insert_action", "after": "Gone", "actions": ["New", "New1"]}
    one = _OnePage(tmp_path, QUOTE_PAGE, prepare=_with_entry(entry))

    def panel(page):
        return _list_of(page, "force_highlightsPanel", "actionNames")

    def new(page):
        return [b for b in panel(page) if b.findtext(_tag("value")) == "New"]

    def edit(page):
        _add_value(page, "New")
        new(page)[0].extend(_xml_items(RULE))
    with pytest.raises(UxError, match="cannot be told to be the entry's"):
        one.write_back(edit, stops=False)
    _set_last_entry(one, None)
    assert one.write_back(lambda page: None)
    assert one.comes_back()
    template = ET.fromstring(one.template())
    assert len(new(template)) == 1 and new(template)[0].find(_tag("visibilityRule")) is not None

    panel(template).remove(new(template)[0])
    write_xml(template, one.flexipages / "base" / QUOTE_PAGE)
    rule = [{"field": "Record.Name", "operator": "EQUAL", "value": "x"}]
    _with_entry({**entry, "after": "Edit", "actions": [{"name": "New", "visibility": rule}, "New1"]})(one.flexipages)
    had = _texts(one.org)
    one.org = one.assembled("org")
    assert _texts(one.org) - had == Counter(["New1"]) and not had - _texts(one.org)
    before = _snapshot(one.root)
    assert one.write_back(lambda page: None)
    assert _snapshot(one.root) == before


RELATED = ("<componentInstanceProperties><name>relatedListApiName</name><value>{}</value></componentInstanceProperties>")


@pytest.mark.parametrize("component, properties", [
    ("force:relatedListSingleContainer", RELATED.format("Contacts")), ("c:other", ""),
], ids=["another list", "another component"])
def test_an_unplaced_item_is_not_replaced_by_what_got_its_identifier(tmp_path, component, properties):
    own = NEW_ITEM.replace("<componentName>flexipage:richText", RELATED.format("Approvals__r")
                           + "<componentName>force:relatedListSingleContainer")
    one = _OnePage(tmp_path, QUOTE_PAGE, prepare=_with_entry({**UNPLACED["item"], "xml": own}))
    with pytest.raises(UxError, match="utils: .*another component under its identifier: new_item"):
        one.write_back(lambda page: _place(page, _new_component("new_item", component, properties), "Record.Name"), stops=False)


def test_a_profile_patch_file_whose_entries_are_all_commented_out_adds_nothing(tmp_path):
    from scripts.ux._assemble import UxAssembler

    shutil.copytree(REPO_ROOT / "templates/profiles", tmp_path / "templates/profiles")
    (tmp_path / "templates/profiles/patches/billing/Admin.yml").write_text("patches:\n", encoding="utf-8")
    done = UxAssembler(_ctx())._assemble_profiles(
        tmp_path / "templates", tmp_path / "unpackaged/post_ux", {"billing": True}, "Admin.profile-meta.xml")
    assert [(profile["name"], profile["patches"]) for profile in done] == [("Admin.profile-meta.xml", [])]


def test_a_patch_file_whose_entries_are_all_commented_out_adds_nothing(tmp_path):
    def prepare(flexipages):
        (flexipages / "patches" / "utils" / QUOTE_PAGE.replace(".flexipage-meta.xml", ".yml")).write_text("patches:\n")
    one = _OnePage(tmp_path, QUOTE_PAGE, prepare=prepare)
    assert one.write_back(_added("Record.Name"))
    assert one.comes_back()
    assert one.patch("utils") == "patches:\n"


def _add_columns(*columns):
    from scripts.ux._flags import SALES_TXN_LINE_EDITOR_IDENTIFIER

    return lambda page: _list_of(page, SALES_TXN_LINE_EDITOR_IDENTIFIER, "displayFields").extend(
        _xml_items("".join(f"<valueListItems><value>{c}</value></valueListItems>" for c in columns)))


LINE_COLUMNS = {"type": "add_sales_txn_line_editor_field", "after": "Gone", "fields": ["New1__c", "QuoteLineItem.BillingFrequency"]}


@pytest.mark.parametrize("entry, edit, lost", [
    ({"type": "insert_action", "after": "Back1", "actions": ["New"]}, lambda page: _add_value(page, "Back1"), "New"),
    (LINE_COLUMNS, _add_columns("New1__c"), "QuoteLineItem.BillingFrequency"),
    ({**LINE_COLUMNS, "after": "Back__c"}, _add_columns("Back__c"), "New1__c, QuoteLineItem.BillingFrequency"),
    ({"type": "insert_action", "after": "Back1", "actions": ["New"]}, lambda page: (
        _add_value(page, "Back1"),
        _list_of(page, "lst_dynamicRelatedList", "actionNames").extend(
            _xml_items("<valueListItems><value>Back1</value></valueListItems>"))), "New"),
], ids=["button of the related lists", "column of the side panel", "both columns", "neighbor on two lists"])
def test_an_unplaced_button_or_column_that_another_list_has_is_not_lost(tmp_path, entry, edit, lost):
    one = _OnePage(tmp_path, QUOTE_PAGE, prepare=_with_entry(entry))
    assert len([v for v in one.org.iter(_tag("value")) if v.text == lost.split(", ")[-1]]) > 0
    with pytest.raises(UxError, match=f"so the org did not remove {lost}\\."):
        one.write_back(edit, stops=False)


NAMELESS = "<itemInstances><componentInstance><componentName>c:nameless</componentName></componentInstance></itemInstances>"


@pytest.mark.parametrize("anchor", [QUOTE_NAME_ANCHOR, GONE], ids=["placed", "unplaced"])
@pytest.mark.parametrize("xml, named", [
    (NAMELESS, "c:nameless"),
    (NEW_ITEM + NAMELESS, "c:nameless"),
    (f"<flexiPageRegions>{NAMELESS}<name>r</name><type>Facet</type></flexiPageRegions>", "c:nameless"),
    ("<itemInstances/>", "an empty item"),
], ids=["alone", "beside a named one", "in a region", "empty"])
def test_assembly_refuses_an_item_without_a_name_of_its_own(anchor, xml, named):
    """The write-back put it into the template, and so into every build."""
    from scripts.ux._patch_ops import apply_patch

    page = ET.parse(REPO_ROOT / "templates/flexipages/base" / QUOTE_PAGE).getroot()
    with pytest.raises(UxError, match=f"insert_after_xml: {named} needs an <identifier>"):
        apply_patch(page, {"type": "insert_after_xml", "anchor": anchor, "xml": xml}, logging.getLogger("x"))


def test_a_field_needs_an_identifier_too():
    """The write-back finds an item that it takes off the page by its identifier only."""
    from scripts.ux._patch_ops import apply_patch

    page = ET.parse(REPO_ROOT / "templates/flexipages/base" / QUOTE_PAGE).getroot()
    xml = "<itemInstances><fieldInstance><fieldItem>Record.New1__c</fieldItem></fieldInstance></itemInstances>"
    with pytest.raises(UxError, match="needs an <identifier>"):
        apply_patch(page, {"type": "insert_after_xml", "anchor": QUOTE_NAME_ANCHOR, "xml": xml}, logging.getLogger("x"))


def _related_list(prop, *values):
    items = "".join(f"<valueListItems><value>{v}</value></valueListItems>" for v in values)
    return _new_component("by_hand", "lst:dynamicRelatedList", "<componentInstanceProperties>"
                          f"<name>{prop}</name><valueList>{items}</valueList></componentInstanceProperties>")


COLUMNS = {"type": "add_component_property", "component_identifier": "gone", "property": "relatedListFieldAliases",
           "values": ["Name", "Status"]}


@pytest.mark.parametrize("values", [("Name", "Status"), ("Status", "Name")], ids=["same order", "other order"])
def test_the_list_of_an_unplaced_entry_built_again_by_hand_stops(tmp_path, values):
    """It went into the template, and the entry stayed."""
    one = _OnePage(tmp_path, QUOTE_PAGE, prepare=_with_entry(COLUMNS))
    with pytest.raises(UxError, match="utils: .*the org has the same list on by_hand. If that is the entry's, give the entry "
                                      ".*If not, delete the entry.*To keep it, then put it back with a component that is there, reassemble"):
        one.write_back(lambda page: _place(page, _related_list("relatedListFieldAliases", *values), "Record.Name"), stops=False)
    _set_last_entry(one, {**COLUMNS, "component_identifier": "by_hand"})  # what the message says to do
    assert one.write_back(lambda page: None)
    assert _last_entry(one) == {**COLUMNS, "component_identifier": "by_hand"}  # another order is only warned about
    assert _texts(one.assembled()) == _texts(one.org)
    assert "by_hand" in one.template() and not _list_values_of(one.template(), "by_hand")


def test_an_entry_on_a_component_that_has_the_property_in_the_template_stops(tmp_path):
    """Taken as it is, the entry did nothing, and its values were in every build."""
    entry = {**COLUMNS, "values": ["Name", "Type"]}
    one = _OnePage(tmp_path, QUOTE_PAGE, prepare=_with_entry(entry))

    def edit(page):
        values = _list_of(page, "lst_dynamicRelatedList6", "relatedListFieldAliases")
        values.remove(next(item for item in values if item.findtext(_tag("value")) == "SummarySubtotal"))
    with pytest.raises(UxError, match="the org has the same list on lst_dynamicRelatedList6, which has "
                                      "relatedListFieldAliases in the template") as first:
        one.write_back(edit, stops=False)
    assert "component_identifier" not in str(first.value)
    _set_last_entry(one, {**entry, "component_identifier": "lst_dynamicRelatedList6"})
    with pytest.raises(UxError, match="utils: .*lst_dynamicRelatedList6 has relatedListFieldAliases in the template, so the entry does nothing"):
        one.write_back(lambda page: None, stops=False)


@pytest.mark.parametrize("identifier, prop", [
    ("runtime_rca_salesTxnLineTable", "displayFields"), ("force_highlightsPanel", "actionNames"),
])
def test_what_another_entry_adds_to_the_templates_list_is_not_read_as_an_edit(tmp_path, identifier, prop):
    """The entry repeats the template's list, and a shipped patch extends it."""
    import yaml

    def prepare(flexipages):
        base = ET.parse(flexipages / "base" / QUOTE_PAGE).getroot()
        entry = {"type": "add_component_property", "component_identifier": identifier, "property": prop,
                 "values": [v.text for v in _list_of(base, identifier, prop).iter(_tag("value"))]}
        path = flexipages / "patches" / "utils" / QUOTE_PAGE.replace(".flexipage-meta.xml", ".yml")
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
        data["patches"].insert(0, entry)
        path.write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")
    one = _OnePage(tmp_path, QUOTE_PAGE, prepare=prepare)
    before = _snapshot(one.root)
    assert one.write_back(lambda page: None, stops=False)
    assert _snapshot(one.root) == before


@pytest.mark.parametrize("prop, values", [
    ("relatedListFieldAliases", ("Name",)), ("relatedListFieldAliases", ("Name", "Status", "Id")), ("actionNames", ("Name", "Status")),
], ids=["fewer columns", "more columns", "another property"])
def test_another_list_beside_an_unplaced_entry_is_the_orgs(tmp_path, prop, values):
    one = _OnePage(tmp_path, QUOTE_PAGE, prepare=_with_entry(COLUMNS))
    assert one.write_back(lambda page: _place(page, _related_list(prop, *values), "Record.Name"))
    assert one.comes_back()
    assert _last_entry(one) == COLUMNS and _list_values_of(one.template(), "by_hand") == list(values)


def test_a_copy_beside_the_list_of_an_unplaced_entry_is_the_orgs(tmp_path):
    """The entry's own component has the list, so that the copy is not the list built again."""
    one = _OnePage(tmp_path, QUOTE_PAGE, prepare=_with_entry(COLUMNS))
    own = copy.deepcopy(_related_list("relatedListFieldAliases", "Name", "Status"))
    next(own.iter(_tag("identifier"))).text = "gone"

    def edit(page):
        _place(page, own, "Record.Name")
        _place(page, _related_list("relatedListFieldAliases", "Name", "Status"), "Record.Name")
    assert one.write_back(edit) and one.comes_back()
    assert _last_entry(one) == COLUMNS and _list_values_of(one.template(), "by_hand") == ["Name", "Status"]
    assert "gone" in one.template() and not _list_values_of(one.template(), "gone")


def test_the_list_of_another_entry_does_not_stop_an_unplaced_one(tmp_path):
    other = {**COLUMNS, "component_identifier": "by_hand"}

    def prepare(flexipages):
        _with_entry(other)(flexipages)
        _with_entry(COLUMNS)(flexipages)
    one = _OnePage(tmp_path, QUOTE_PAGE, prepare=prepare)
    assert one.write_back(lambda page: _place(page, _related_list("relatedListFieldAliases", "Name", "Status"), "Record.Name"))
    assert one.comes_back() and _last_entry(one) == COLUMNS
    assert not _list_values_of(one.template(), "by_hand")


def _list_values_of(text, identifier):
    return [v.text for v in _instance(ET.fromstring(text), identifier).iter(_tag("value"))]


def test_a_list_that_the_page_had_before_does_not_stop_an_unplaced_entry(tmp_path):
    def prepare(flexipages):
        path = flexipages / "base" / QUOTE_PAGE
        root = ET.parse(path).getroot()
        _place(root, _related_list("relatedListFieldAliases", "Name", "Status"), "Record.Name")
        ET.register_namespace("", _tag("")[1:-1])
        path.write_text(ET.tostring(root, encoding="unicode"), encoding="utf-8")
        _with_entry(COLUMNS)(flexipages)
    one = _OnePage(tmp_path, QUOTE_PAGE, prepare=prepare)
    assert one.write_back(lambda page: None)
    assert one.comes_back()
    assert _last_entry(one) == COLUMNS


@pytest.mark.parametrize("entry, edit, after", [
    (UNPLACED["button"], lambda page: _place(page, _related_list("actionNames", "OrgOnly", "New1"), "Record.Name"), "OrgOnly"),
    (UNPLACED["field"], lambda page: _place(page, _new_field("New1__c"), "Record.Name"), "Name"),
], ids=["button on a new related list", "field"])
def test_an_unplaced_entry_that_gets_the_orgs_place_is_named(tmp_path, caplog, entry, edit, after):
    one = _OnePage(tmp_path, QUOTE_PAGE, prepare=_with_entry(entry))
    with caplog.at_level(logging.WARNING):
        assert one.write_back(edit)
    assert _last_entry(one) == {**entry, "after": after} and one.comes_back()
    named = [r.getMessage() for r in caplog.records if "so the entry now has the org's after. " in r.getMessage()]
    assert len(named) == 1 and "utils: " in named[0]
    caplog.clear()
    assert one.write_back(lambda page: None)
    assert "so the entry now has the org's" not in caplog.text


def test_the_warning_names_a_setting_that_the_org_does_not_have(tmp_path, caplog):
    """The place is the same, so that someone who looks at the place only would miss it."""
    entry = {"type": "add_facet_field", "after": "Name", "fields": [{"name": "New1__c", "uiBehavior": "readonly"}]}
    one = _OnePage(tmp_path, QUOTE_PAGE, prepare=_with_entry({**entry, "after": "Gone__c"}))
    with caplog.at_level(logging.WARNING):
        assert one.write_back(lambda page: _place(page, _new_field("New1__c"), "Record.Name"))
    assert "so the entry now has the org's after, fields. " in caplog.text and "no rule or setting of the entry is lost" in caplog.text
    assert _last_entry(one) == {**entry, "fields": ["New1__c"]}


def test_an_unplaced_line_column_that_the_org_removed_does_not_stop_the_write_back(tmp_path):
    """The page had it without the entry, and the org has the entry's other column."""
    from scripts.ux._flags import SALES_TXN_LINE_EDITOR_IDENTIFIER

    entry = {**LINE_COLUMNS, "fields": ["New1__c", "QuoteLineItem.Discount"]}
    one = _OnePage(tmp_path, QUOTE_PAGE, prepare=_with_entry(entry))

    def edit(page):
        columns = _list_of(page, SALES_TXN_LINE_EDITOR_IDENTIFIER, "displayFields")
        columns.remove(next(c for c in columns if c.findtext(_tag("value")) == "QuoteLineItem.Discount"))
        _add_columns("New1__c")(page)
    assert one.write_back(edit)
    assert _last_entry(one)["fields"] == ["New1__c"]
    assert _texts(one.assembled()) == _texts(one.org)  # the order of the columns is only warned about


PATH = "runtime_sales_pathassistant_pathAssistant"


def _path_item(extra=""):
    return ("<itemInstances><componentInstance><componentName>runtime_sales_pathassistant:pathAssistant</componentName>"
            f"<identifier>{PATH}</identifier></componentInstance></itemInstances>{extra}")


@pytest.mark.parametrize("entry", [
    {**UNPLACED["item"], "xml": _path_item()},
    {"type": "insert_after_xml", "anchor": "<!--gone-->", "xml": "<valueListItems><value>New</value></valueListItems>"},
    {"type": "remove_action", "action": "Gone", "ignore_missing": True},
], ids=["item of the template", "button of the related lists", "optional removal"])
def test_an_unedited_page_changes_nothing_whatever_an_unplaced_entry_names(tmp_path, entry):
    one = _OnePage(tmp_path, QUOTE_PAGE, prepare=_with_entry(entry))
    before = _snapshot(one.root)
    assert one.write_back(lambda page: None)
    assert _snapshot(one.root) == before


def test_an_unplaced_entry_does_not_take_an_item_from_the_template(tmp_path):
    one = _OnePage(tmp_path, QUOTE_PAGE, prepare=_with_entry({**UNPLACED["item"], "xml": _path_item(NEW_ITEM)}))
    with pytest.raises(UxError, match=f"the page had {PATH} without this entry"):
        one.write_back(lambda page: _place(page, _new_component("new_item"), "Record.Name"), stops=False)


def test_what_the_org_did_remove_is_not_called_lost(tmp_path):
    """The template had Edit, and the property. The entries name them too, and one was not placed."""
    def prepare(flexipages):
        _with_entry(UNPLACED["button, one there"])(flexipages)
        _with_entry({"type": "add_component_property", "component_identifier": "runtime_rca_salesTxnLineTable",
                     "property": "groupRampFields", "values": ["x"]})(flexipages)
    one = _OnePage(tmp_path, QUOTE_PAGE, prepare=prepare)

    def edit(page):
        _add_value(page, "New1")
        buttons = _list_of(page, "force_highlightsPanel", "actionNames")
        buttons.remove(next(b for b in buttons if b.findtext(_tag("value")) == "Edit"))
        table = _instance(page, "runtime_rca_salesTxnLineTable")
        table.remove(next(p for p in table if p.findtext(_tag("name")) == "groupRampFields"))
    assert one.write_back(edit)
    assert one.comes_back()
    assert _last_entry(one)["actions"] == ["New1"]


def test_entries_that_clash_only_in_another_build_do_not_stop_this_one(tmp_path):
    field = {"name": "F1__c", "uiBehavior": "readonly"}

    def prepare(flexipages):
        for feature, name in (("approvals", field), ("personas", "F1__c"), ("personas", field), ("personas", "F2__c")):
            _with_entry({"type": "add_facet_field", "after": "Name", "fields": [name]}, feature)(flexipages)
    one = _OnePage(tmp_path, QUOTE_PAGE, prepare=prepare)
    before = _snapshot(one.root)
    assert one.write_back(lambda page: None)
    assert _snapshot(one.root) == before


@pytest.mark.parametrize("entry", [
    "insert_action", {"type": ["insert_action"]}, {**UNPLACED["component"], "region": "header", "properties": ["a"]}, {**UNPLACED["component"], "identifier": 5},
    {**UNPLACED["item"], "anchor": 5},
], ids=["no mapping", "a list of types", "properties with dashes", "a number", "anchor"])
def test_an_entry_of_another_form_is_named(tmp_path, entry):
    with pytest.raises(UxError, match="utils/RLM_Quote_Record_Page.yml: "):
        _OnePage(tmp_path, QUOTE_PAGE, prepare=_with_entry(entry))


def test_xml_that_is_not_well_formed_is_named(tmp_path):
    with pytest.raises(UxError, match="utils/RLM_Quote_Record_Page.yml: the xml of the entry is not well formed"):
        _OnePage(tmp_path, QUOTE_PAGE, prepare=_with_entry({**UNPLACED["item"], "xml": "<itemInstances>"}))


def test_an_unplaced_entry_with_the_old_setting_stops_by_name(tmp_path):
    field = {"name": "F1__c", "uiBehavior": "readonly"}

    def prepare(flexipages):
        _with_entry({"type": "add_facet_field", "after": "Name", "fields": [field]})(flexipages)
        _with_entry({"type": "add_facet_field", "after": "Gone", "fields": [field, "G1__c"]}, "personas")(flexipages)
    one = _OnePage(tmp_path, QUOTE_PAGE, prepare=prepare)

    def edit(page):
        next(_instance(page, "Record.F1__c").iter(_tag("value"))).text = "required"
    with pytest.raises(UxError, match="personas: add fields .*did not remove Record.G1__c"):
        one.write_back(edit, stops=False)


def test_an_unplaced_entry_gives_no_neighbor(tmp_path):
    """Without approvals F1__c is not on the page: the personas entry for it finds no neighbor, and says so only then."""
    entry = {"type": "add_facet_field", "after": "Gone", "fields": ["F1__c"]}

    def prepare(flexipages):
        _with_entry({**entry, "after": "Name"}, "approvals")(flexipages)
        _with_entry(entry, "personas")(flexipages)
        _with_entry({**entry, "after": "Description", "fields": ["F2__c"]}, "personas")(flexipages)
    one = _OnePage(tmp_path, QUOTE_PAGE, prepare=prepare)
    with pytest.raises(UxError, match="F1__c, which a build with this feature can lack"):
        one.write_back(lambda page: _place(page, _take(page, "Record.F2__c"), "Record.F1__c"), stops=False)


@pytest.mark.parametrize("entry", [
    {"type": "add_display_field", "field": " "}, {"type": "remove_action", "action": ""},
    {"type": "add_sales_txn_line_editor_field", "after": "X", "fields": [""]},
    {"type": "add_component_property", "component_identifier": "force_highlightsPanel", "property": "p", "values": [True]},
    {"type": "add_component_property", "component_identifier": "force_highlightsPanel", "property": "p", "values": 5},
], ids=["display field", "removed button", "line column", "a value that is not text", "no list"])
def test_an_empty_name_or_a_value_that_is_not_text_is_refused(tmp_path, entry):
    with pytest.raises(UxError, match="utils/RLM_Quote_Record_Page.yml: .*(an empty name|in quotes|needs a list of 'values')"):
        _OnePage(tmp_path, QUOTE_PAGE, prepare=_with_entry(entry))


def test_a_template_buttons_rule_does_not_stay_in_a_patch_that_names_it(tmp_path):
    one = _OnePage(tmp_path, QUOTE_PAGE, prepare=_patched_with(("approvals", "insert_action", ["Edit"])))
    before = one.patch("approvals")
    assert one.write_back(_set_rule("Edit", "Draft"))
    assert one.comes_back()
    assert one.write_back(_set_rule("Edit", None))
    assert one.comes_back()
    assert one.patch("approvals") == before


def test_a_rule_that_an_off_patch_can_not_apply_any_more_is_named(tmp_path, caplog):
    """The org got the field without the rule: with the flag on, everyone would see it."""
    import yaml

    def prepare(flexipages):
        path = flexipages / "patches" / "large_stx" / "RLM_Order_Record_Page.yml"
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
        for entry in data["patches"]:
            if "IsLargeDeal" in entry.get("fields", []):
                entry["fields"] = [{"name": f, **SETTINGS} if f == "IsLargeDeal" else f for f in entry["fields"]]
        path.write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")
    one = _OnePage(tmp_path, ORDER_PAGE, prepare=prepare)

    def edit(root):
        region = next(r for r in root.iter(_tag("flexiPageRegions")) if r.find(f".//{_tag('fieldItem')}") is not None)
        item = copy.deepcopy(next(i for i in region.findall(_tag("itemInstances")) if i.find(_tag("fieldInstance")) is not None))
        item.find(f".//{_tag('fieldItem')}").text = "Record.IsLargeDeal"
        item.find(f".//{_tag('identifier')}").text = "RecordIsLargeDealField"
        region.insert(1, item)
    assert one.write_back(edit)
    assert re.search("large_stx patch of .*, whose flag is off here, would stop assembly: add_facet_field: the page has "
                     "'IsLargeDeal' already, with other settings", caplog.text)


def test_a_button_or_field_listed_twice_is_added_once():
    from scripts.ux._patch_ops import apply_patch

    page = ET.fromstring(f'<FlexiPage xmlns="{NS}"><flexiPageRegions><itemInstances><fieldInstance><fieldItem>Record.Name'
                         '</fieldItem></fieldInstance></itemInstances><type>Facet</type></flexiPageRegions></FlexiPage>')
    apply_patch(page, {"type": "add_facet_field", "after": "Name", "fields": ["X", "X"]}, logging.getLogger("x"))
    assert [f.text for f in page.iter(_tag("fieldItem"))] == ["Record.Name", "Record.X"]
    page = ET.fromstring(f'<FlexiPage xmlns="{NS}"><p><name>actionNames</name><valueList><valueListItems><value>Edit</value>'
                         '</valueListItems></valueList></p></FlexiPage>'.replace("<p>", "<componentInstanceProperties>")
                         .replace("</p>", "</componentInstanceProperties>"))
    apply_patch(page, {"type": "insert_action", "after": "Edit", "actions": ["X", "X"]}, logging.getLogger("x"))
    assert [f.text for f in page.iter(_tag("value"))] == ["Edit", "X"]


@pytest.mark.parametrize("step", ["assemble", "write back"])
def test_a_mistake_in_a_patch_names_its_file(tmp_path, step):
    def mistake(flexipages):
        path = flexipages / "patches" / "approvals" / "RLM_Quote_Record_Page.yml"
        text = path.read_text(encoding="utf-8")
        assert text.count('- "RLM_Payment_Terms__c"') == 1
        path.write_text(text.replace('- "RLM_Payment_Terms__c"', '- {name: "RLM_Payment_Terms__c", uibehavior: "readonly"}'),
                        encoding="utf-8")
    with pytest.raises(UxError, match="approvals/RLM_Quote_Record_Page.yml: an entry is a name, or"):
        if step == "assemble":
            _OnePage(tmp_path, QUOTE_PAGE, prepare=mistake)
        else:
            one = _OnePage(tmp_path, QUOTE_PAGE)
            mistake(one.flexipages)
            one.write_back(lambda root: None, stops=False)


def test_a_field_setting_that_a_patch_can_not_hold_stops(tmp_path, caplog):
    one = _OnePage(tmp_path, QUOTE_PAGE)

    def edit(root):
        _instance(root, "Record.RLM_Payment_Terms__c").find(f"{_tag('fieldInstanceProperties')}/{_tag('value')}").text = "hidden"
    assert not one.write_back(edit)
    assert re.search("FAILED: approvals: .* cannot be written back: an entry is a name, or .*'hidden'", caplog.text)


def test_a_patched_fields_rule_with_a_filter_logic_stops(tmp_path, caplog):
    """A patch has no place for a rule's logic (1 OR 2): without it, the rule would say 1 AND 2."""
    one = _OnePage(tmp_path, QUOTE_PAGE)

    def edit(root):
        rule = _xml_items(RULE)[0]
        rule.insert(0, _xml_items("<booleanFilter>1 OR 2</booleanFilter>")[0])
        rule.append(copy.deepcopy(rule[1]))
        _instance(root, "Record.RLM_Payment_Terms__c").append(rule)
    assert not one.write_back(edit)
    assert re.search("approvals: .* Record.RLM_Payment_Terms__c .* without visibilityRule/booleanFilter 1 OR 2", caplog.text)


@pytest.mark.parametrize("page, where", [(ASSET_PAGE, "header"), (ACCOUNT_PAGE, PAYMENTS_FACET)])
def test_a_property_only_the_org_can_write_does_not_end_the_write_back_halfway(tmp_path, page, where):
    """An empty value of the kind ``xsi:nil`` needs its namespace; the refresh of a patch read it without.
    In the template's region, and in one that a patch adds."""
    one = _OnePage(tmp_path, page)

    def edit(root):
        region = next(r for r in root.findall(_tag("flexiPageRegions")) if r.findtext(_tag("name")).startswith(where))
        next(region.iter(_tag("componentInstance"))).insert(0, _xml_items(
            '<componentInstanceProperties><name>aa</name><value xsi:nil="true"/></componentInstanceProperties>')[0])
    assert one.write_back(edit)
    assert one.comes_back()


def test_a_region_name_that_xml_escapes_can_be_an_anchor(tmp_path):
    """The payments patch puts its region after this one."""
    one = _OnePage(tmp_path, ACCOUNT_PAGE)

    def edit(root):
        for element in root.iter():
            if (element.text or "").startswith("Facet-19bf466d"):
                element.text = "Facet-A&B"
    assert one.write_back(edit)
    assert one.comes_back()


@pytest.mark.parametrize("fails", ["the refresh", "the last write", "the deletion"])
def test_an_error_leaves_no_template_half_written(repo_copy, monkeypatch, fails):
    """The template was written first, and the patches read the page after: an error between the two lost
    what the reversal had taken off."""
    from scripts.ux import _writeback

    root, out = repo_copy
    for name in (ACCOUNT_PAGE, ORDER_PAGE):
        path = out / "flexipages" / name
        text = path.read_text(encoding="utf-8")
        path.write_text(re.sub("(<fieldItem>Record.)(Fax|OrderNumber)<", r"\1Org__c<", text), encoding="utf-8")
        assert path.read_text(encoding="utf-8") != text
    before = _snapshot(root)

    calls = []

    def fails_at(count, real):
        def call(*args, **kwargs):
            calls.append(args)
            if len(calls) == count:
                raise OSError("disk full")
            return real(*args, **kwargs)
        return call
    if fails == "the refresh":
        monkeypatch.setattr(_writeback, "refresh_patch", fails_at(30, _writeback.refresh_patch))
        assert _apply_drift(root, out) == ux_tool.EXIT_ERROR
    else:
        files = {path: "new" for path in sorted((root / "templates").rglob("*.yml"))[:3]}
        files[root / "templates/new.xml"] = "new"
        files[sorted((root / "templates").rglob("*.yml"))[3]] = None
        if fails == "the last write":
            monkeypatch.setattr(Path, "write_text", fails_at(4, Path.write_text))
        else:
            monkeypatch.setattr(Path, "unlink", fails_at(1, Path.unlink))
        with pytest.raises(OSError):
            _writeback._write_all(files)
    monkeypatch.undo()
    assert _snapshot(root) == before


def test_a_dry_run_writes_nothing_and_stops_where_the_real_one_does(tmp_path):
    one = _OnePage(tmp_path, ORDER_PAGE)
    assert one.write_back(_added("RecordBilling_Profile__cField"), apply=False)
    assert not one.write_back(_added("flexipage_tab5", component="flexipage:tab"), apply=False)


def test_the_order_of_buttons_that_a_patch_cannot_keep_is_named(tmp_path, caplog):
    """The button is on the page, one place off: the patch puts its own right after the one it names."""
    one = _OnePage(tmp_path, ACCOUNT_PAGE)

    def edit(root):
        values = next(v for v in root.iter(_tag("valueList"))
                      if "Account.RLM_QuickQuote" in [i.findtext(_tag("value")) for i in v])
        at = [i.findtext(_tag("value")) for i in values].index("Account.RLM_QuickQuote")
        values.insert(at, _xml_items("<valueListItems><value>Org.Button</value></valueListItems>")[0])
    assert one.write_back(edit)
    assert "the order of the buttons or columns of force_highlightsPanel in region header is not written back" in caplog.text
    assert "Org.Button" in ET.tostring(one.assembled(), encoding="unicode")


def test_a_copy_of_a_patched_field_does_not_reach_the_template(tmp_path, caplog):
    """A build without the feature would show the field, or fail for want of it."""
    one = _OnePage(tmp_path, PRODUCT_PAGE)

    def edit(root):
        item = copy.deepcopy(_find_item(root, "Record.RLM_Timeline__c")[1])
        item[0].find(_tag("identifier")).text = "org_copy"
        next(r for r in root.findall(_tag("flexiPageRegions")) if r.findtext(_tag("type")) == "Region").insert(0, item)
    assert not one.write_back(edit)
    assert "Record.RLM_Timeline__c comes from guidedselling and would become part of the template" in caplog.text


def _with_property(identifier, xml):
    return lambda page: _instance(page, identifier).insert(
        0, _xml_items(f"<componentInstanceProperties><name>aa</name>{xml}</componentInstanceProperties>")[0])


def test_a_patched_components_property_without_a_value_comes_back(tmp_path):
    one = _OnePage(tmp_path, ACCOUNT_PAGE)
    assert one.write_back(_with_property("flexipage_tab7", ""))
    assert one.comes_back()
    assert "aa: null" in one.patch("payments")
    assert one.write_back(lambda page: None)  # and stays as it is
    assert "aa: null" in one.patch("payments")


def test_a_patched_components_property_with_a_type_stops(tmp_path, caplog):
    one = _OnePage(tmp_path, ACCOUNT_PAGE)
    with pytest.raises(UxError, match="flexipage_tab7; flexipage_tab7 has a property '.*' that has a list or a type in the org"):
        one.write_back(_with_property("flexipage_tab7", "<type>decorator</type><value>x</value>"), stops=False)


def test_one_edited_item_is_named_once(tmp_path, caplog):
    """The tab beside it, which another entry adds, is where the org has it."""
    one = _OnePage(tmp_path, ACCOUNT_PAGE)

    def edit(root):
        _moved("flexipage_tab4", "flexipage_tab11")(root)
        _instance(root, "flexipage_tab4").extend(_xml_items(RULE))
    with pytest.raises(UxError) as stopped:
        one.write_back(edit, stops=False)
    assert "in another tab or section" not in str(stopped.value)
    assert "flexipage_tab4 has a visibility rule" in caplog.text
    assert caplog.text.count("FAILED to reverse") == 1


def _payments_region(page):
    return next(r for r in page.findall(_tag("flexiPageRegions"))
                if r.findtext(_tag("name"), "").startswith(PAYMENTS_FACET))


def test_a_new_component_with_the_identifier_of_a_deleted_one_goes_into_its_patch(tmp_path):
    """An org numbers a new related list as the one it deleted: it is not the template's, moved."""
    one = _OnePage(tmp_path, ACCOUNT_PAGE)

    def edit(root):
        _take(root, "lst_dynamicRelatedList7")
        _payments_region(root).insert(0, _new_component(
            "lst_dynamicRelatedList7", "lst:dynamicRelatedList",
            "<componentInstanceProperties><name>relatedListApiName</name><value>Cases</value></componentInstanceProperties>"))
    assert one.write_back(edit)
    assert one.comes_back()
    assert "lst_dynamicRelatedList7" in one.patch("payments") and "lst_dynamicRelatedList7" not in one.template()


def test_a_template_tab_put_back_in_a_patchs_region_under_a_new_identifier_stops(tmp_path, caplog):
    """What the tab shows stays in the template, and with payments off no tab would show it."""
    one = _OnePage(tmp_path, ACCOUNT_PAGE)

    def edit(root):
        tab = _take(root, "flexipage_tab5")
        tab[0].find(_tag("identifier")).text = "org_invoices"
        _payments_region(root).insert(0, tab)
    assert not one.write_back(edit)
    assert "Facet-19bf466d" in caplog.text


def test_what_a_patch_took_over_from_the_org():
    """put_into_patch and patch_items, on the parts no page of ours needs yet."""
    from scripts.ux._patch_ops import patch_items, put_into_patch

    def region(name, *items):
        return f"<flexiPageRegions>{''.join(items)}<name>{name}</name><type>Facet</type></flexiPageRegions>"

    def component(identifier, name="x:y", body=""):
        prop = f"<componentInstanceProperties><name>body</name><value>{body}</value></componentInstanceProperties>"
        return (f"<itemInstances><componentInstance>{prop if body else ''}<componentName>{name}</componentName>"
                f"<identifier>{identifier}</identifier></componentInstance></itemInstances>")

    def page(*regions):
        return ET.fromstring(f'<FlexiPage xmlns="{NS}">{"".join(regions)}</FlexiPage>')

    patch = {"type": "insert_after_xml", "anchor": "<name>main</name>", "xml": region("F", component("own"))}
    tab = {"type": "add_component", "region": "main", "component": "x:tab", "identifier": "tab"}
    assert patch_items(tab) == {("tab", ("componentInstance", "x:tab", None))}
    template = page(region("main", component("mine"), component("tabs", body="G")), region("G"))
    # The patch's own item, of the same identifier and kind as one of another patch: not moved in.
    same = {"type": "add_component", "region": "main", "component": "x:y", "identifier": "own"}
    org = page(region("main"), region("F", component("own")))
    assert put_into_patch(org, patch, [same, tab], template) == set()
    # Another patch's component, and the template's.
    org = page(region("main"), region("F", component("own"), component("tab", "x:tab"), component("mine")))
    assert put_into_patch(org, patch, [tab], template) == {"tab", "mine"}
    # A new one with the identifier of either.
    org = page(region("main"), region("F", component("own"), component("tab", "x:new"), component("mine", "x:new")))
    assert put_into_patch(org, patch, [tab], template) == set()
    # A region that only the patch's now shows; and one that the template still shows too.
    org = page(region("main"), region("F", component("own"), component("tabs2", body="G")), region("G"))
    assert put_into_patch(org, patch, [], template) == {"G"}
    org = page(region("main", component("tabs", body="G")), region("F", component("tabs2", body="G")), region("G"))
    assert put_into_patch(org, patch, [], template) == set()


def test_a_region_and_the_item_that_shows_it_stay_with_one_owner():
    from scripts.ux._writeback import _Entry, _split_regions

    def page(*shows, regions=("main",)):
        items = "".join(
            f"<itemInstances><componentInstance><componentInstanceProperties><name>body</name><value>{r}</value>"
            f"</componentInstanceProperties><componentName>x:tab</componentName><identifier>tab{n}</identifier>"
            f"</componentInstance></itemInstances>" for n, r in enumerate(shows))
        return ET.fromstring(f'<FlexiPage xmlns="{NS}">' + "".join(
            f"<flexiPageRegions>{items if r == 'main' else ''}<name>{r}</name><type>Facet</type></flexiPageRegions>"
            for r in regions) + "</FlexiPage>")

    def tab(body):
        return {"type": "add_component", "region": "main", "component": "x:tab", "identifier": "own", "properties": {"body": body}}
    region = {"type": "insert_after_xml", "anchor": "x", "xml": "<flexiPageRegions><name>F</name><type>Facet</type></flexiPageRegions>"}

    def split(before, after, was=page(), now=page(), features="aa"):
        entries = [_Entry(feature, Path(feature), patch) for feature, patch in zip(features, before)]
        return [re.sub(" If it is .*", "", problem) for problem in _split_regions(was, entries, now, after)]
    mine = [tab("F"), region]
    assert split(mine, mine) == []
    assert split([tab("G"), region], mine) == []
    assert split(mine, mine, now=page("F")) == ["tab0 would be part of the template, and F, which it shows, of a."]
    assert split(mine, mine, was=page("F"), now=page("F")) == []  # it was so before
    assert split([tab("x"), region], mine, features="ba") == ["own would be part of b, and F, which it shows, of a."]
    assert split(mine, [tab("G"), None], now=page(regions=("main", "G"))) == ["own would be part of a, and G, which it shows, of the template."]
    assert split(mine, [tab("G"), None], now=page("G", regions=("main", "G"))) == []  # the template shows it too


def test_only_whole_regions_are_added_without_their_anchor(caplog):
    """A region is found by its name wherever it is; an item without its anchor has no place."""
    from scripts.ux._patch_ops import apply_patch

    region = "<flexiPageRegions><name>F</name><type>Facet</type></flexiPageRegions>"
    for xml, added in ((region, True), (region + NEW_ITEM, False), (RULE, False)):
        page = ET.fromstring(f'<FlexiPage xmlns="{NS}"><flexiPageRegions><name>main</name></flexiPageRegions></FlexiPage>')
        before = _shapes(page)
        caplog.clear()
        apply_patch(page, {"type": "insert_after_xml", "anchor": "<name>gone</name>", "xml": xml}, logging.getLogger("anchor"))
        assert "anchor" in caplog.text
        assert (_shapes(page) != before) == added
    page = ET.fromstring(f'<FlexiPage xmlns="{NS}"/>')
    apply_patch(page, {"type": "insert_after_xml", "anchor": "<name>gone</name>", "xml": region}, logging.getLogger("anchor"))
    assert page.findtext(f"{_tag('flexiPageRegions')}/{_tag('name')}") == "F"


def _list_property_on_a_card(flexipages):
    """The Order page with a card in the template, a second one from billing_ui, and columns for the first."""
    from scripts.ux._xml import write_xml

    path = flexipages / "base" / ORDER_PAGE
    page = ET.parse(path).getroot()
    _region(page, "header").insert(0, _new_component("x_card", "x:card"))
    write_xml(page, path)
    for feature, entry in (
        ("billing_ui", "type: add_component\n    region: header\n    component: x:card\n    identifier: x_card2\n"),
        ("large_stx", "type: add_component_property\n    component_identifier: x_card\n    property: cols\n    values: [a]\n"),
    ):
        patch = flexipages / "patches" / feature / f"{ORDER_PAGE.split('.')[0]}.yml"
        patch.write_text(f"patches:\n  - {entry}", encoding="utf-8")


def test_a_deleted_component_is_told_from_a_renamed_one_beside_a_patched_one(tmp_path):
    """An earlier patch adds one of the same type: the template as it was then has two, not one."""
    one = _OnePage(tmp_path, ORDER_PAGE, "large_stx=true", prepare=_list_property_on_a_card)
    assert one.write_back(lambda page: _take(page, "x_card"))
    assert one.comes_back()
    assert not (one.flexipages / "patches/large_stx" / f"{ORDER_PAGE.split('.')[0]}.yml").exists()


def test_a_renamed_component_with_a_patched_list_stops(tmp_path):
    one = _OnePage(tmp_path, ORDER_PAGE, "large_stx=true", prepare=_list_property_on_a_card)

    def edit(root):
        _instance(root, "x_card").find(_tag("identifier")).text = "org_card"
    assert not one.write_back(edit)


def test_a_component_patch_that_lost_its_neighbor_gets_a_new_one(tmp_path, caplog):
    """It came last in its region, without a word."""
    from scripts.ux._patch_ops import apply_patch

    one = _OnePage(tmp_path, f"{AGREEMENT_PAGE}.flexipage-meta.xml", "mfg_core=true", "mfg_rebates=true")

    def edit(root):
        _take(root, "force_relatedListSingleContainer")
    assert one.write_back(edit)
    assert one.comes_back()
    assert "force_relatedListSingleContainer" not in one.patch("mfg_rebates").split("patches:")[1]
    page = ET.fromstring(f'<FlexiPage xmlns="{NS}"><flexiPageRegions><name>main</name></flexiPageRegions></FlexiPage>')
    caplog.clear()
    apply_patch(page, {"type": "add_component", "region": "main", "component": "x:y", "after_identifier": "gone"},
                logging.getLogger("neighbor"))
    assert "after_identifier 'gone' of x:y is not in region 'main'" in caplog.text


@pytest.mark.parametrize("page, flags, neighbor", [
    (ACCOUNT_PAGE, (), "flexipage_tab11"), (ACCOUNT_PAGE, (), "flexipage_tab5"),
    (QUOTE_PAGE, ("mfg_rebates=true",), "flexipage_tab2")])
def test_a_patched_tab_that_is_last_anyway_gets_a_new_neighbor(tmp_path, caplog, page, flags, neighbor):
    """Or none, when it is alone (without flexipage_tab5). The page came back right, and every assembly
    warned that the neighbor is not there."""
    one = _OnePage(tmp_path, page, *flags)
    assert one.write_back(lambda root: _take(root, neighbor))
    caplog.clear()
    assert one.comes_back()
    assert "is not in region" not in caplog.text


def test_a_patch_that_does_not_fit_the_page_any_more_is_named(tmp_path, caplog):
    """Without the line editor, its patched columns have no place: assembly would say so each time."""
    one = _OnePage(tmp_path, QUOTE_PAGE, "mfg_core=true")
    assert one.write_back(lambda root: _take(root, "runtime_rca_salesTxnLineTable"))
    assert "the mfg_core patch does not fit the page" in caplog.text


@pytest.mark.parametrize("changes, ruled", [
    (("billing_ui=false",), True), ("quantumbit=false billing_ui=false payments=false".split(), True),
    ((), None), (("billing=false", "billing_ui=false"), None)],
    ids=["billing_ui off", "brand and payments off too", "defaults", "billing off"])
def test_the_schedule_groups_box_asks_for_a_billing_permission(tmp_path, changes, ruled):
    """Any one of them shows the box: a user without them cannot read the groups, and it never finishes loading."""
    page = ET.parse(_assemble_with(tmp_path, *changes) / "flexipages" / ACCOUNT_PAGE).getroot()
    boxes = [c for c in page.iter(_tag("componentInstance")) if c.findtext(_tag("identifier")) == SCHEDULES]
    assert len(boxes) == bool(ruled)
    if ruled:
        rule, = boxes[0].findall(_tag("visibilityRule"))
        assert rule.findtext(_tag("booleanFilter")) == "1 OR 2 OR 3 OR 4"
        assert [[c.findtext(_tag(part)) for part in ("leftValue", "operator", "rightValue")]
                for c in rule.iter(_tag("criteria"))] == [
            [f"{{!$Permission.StandardPermission.{name}}}", "EQUAL", "true"] for name in (
                "InvoicePreview", "InvoiceOrErrorRecoveryAPI", "BillingTransactionToBSApiUser", "ViewAllData")]


@pytest.mark.parametrize("edit, kept", [
    ("nothing", 2), ("component removed", 0), ("rule removed", 1), ("rule edited", None)])
def test_an_entry_that_gives_a_patched_component_its_rule(tmp_path, edit, kept):
    """The entry went when the page was written back unchanged, and the component lost its rule."""
    one = _OnePage(tmp_path, ACCOUNT_PAGE, "billing_ui=false")
    text = one.patch("billing_core")
    assert text.count("visibilityRule>") == 2

    def change(root):
        instance = _instance(root, SCHEDULES)
        if edit == "component removed":
            _take(root, SCHEDULES)
        elif edit == "rule removed":
            instance.remove(instance.find(_tag("visibilityRule")))
        elif edit == "rule edited":
            next(instance.iter(_tag("leftValue"))).text = "{!Record.Phone}"
    assert one.write_back(change) == (kept is not None)
    if kept is None:
        return
    assert one.comes_back()
    if edit == "nothing":
        assert one.patch("billing_core") == text
    elif kept:
        assert SCHEDULES in one.patch("billing_core") and "visibilityRule" not in one.patch("billing_core")
    else:
        assert SCHEDULES not in one.patch("billing_core")


def test_an_anchor_does_not_hold_another_features_rule(tmp_path):
    """Without that feature the anchor would not be on the page, and the item neither."""
    def rule_on_a_section(flexipages):
        patch = flexipages / "patches/billing" / f"{PRODUCT_PAGE.split('.')[0]}.yml"
        patch.parent.mkdir(exist_ok=True)
        patch.write_text('patches:\n  - type: insert_after_xml\n    anchor: "<identifier>flexipage_fieldSection3</identifier>"\n'
                         f"    xml: |\n      {RULE}\n", encoding="utf-8")
    one = _OnePage(tmp_path, PRODUCT_PAGE, prepare=rule_on_a_section)
    assert _instance(one.org, "flexipage_fieldSection3").find(_tag("visibilityRule")) is not None
    assert not one.write_back(_moved("runtime_industries_cfg_productConstraintModelsWrapper", "flexipage_fieldSection3"))


def _second_card(flexipages):
    from scripts.ux._xml import write_xml

    path = flexipages / "base" / ACCOUNT_PAGE
    page = ET.parse(path).getroot()
    card = copy.deepcopy(_find_item(page, CARD)[1])
    card[0].find(_tag("identifier")).text = "second_card"
    _place(page, card, CARD)
    write_xml(page, path)


def test_a_renamed_card_beside_a_removed_one_does_not_take_its_rule_into_the_template(tmp_path):
    """The page has one card fewer, as when the patched one was removed."""
    one = _OnePage(tmp_path, ACCOUNT_PAGE, prepare=_second_card)

    def edit(root):
        card = _instance(root, CARD)
        next(card.iter(_tag("leftValue"))).text = "{!Record.Phone}"
        card.find(_tag("identifier")).text = "org_card"
        _take(root, "second_card")
    assert not one.write_back(edit)


def test_a_patch_whose_flag_is_off_is_named_when_the_page_loses_its_anchor(tmp_path, caplog):
    """This org does not have the patch's content, so the entry stays; a build with the flag would miss it."""
    one = _OnePage(tmp_path, ACCOUNT_PAGE, "billing=false", "billing_ui=false")
    text = one.patch("billing")
    caplog.clear()
    assert one.write_back(lambda page: None)
    assert "no longer fits the page" not in caplog.text
    assert one.write_back(lambda page: _take(page, CARD))
    assert re.search("the billing patch of .*, whose flag is off here, no longer fits the page: insert_after_xml anchor not found",
                     caplog.text)
    assert one.patch("billing") == text


def _list_of(root, identifier, prop):
    """A list of a component, made when it has none."""
    ci = next(c for c in root.iter(_tag("componentInstance")) if c.findtext(_tag("identifier")) == identifier)
    found = next(p for p in ci.findall(_tag("componentInstanceProperties")) if p.findtext(_tag("name")) == prop)
    values = found.find(_tag("valueList"))
    if values is None:
        values = ET.Element(_tag("valueList"))
        found.insert(0, values)
    return values


def _relisted(value, source, target, copied=False):
    """A value moved or copied from a list ``(component, property)`` to another one."""
    def edit(root):
        old = _list_of(root, *source)
        item = next(i for i in old if i.findtext(_tag("value")) == value)
        if not copied:
            old.remove(item)
        _list_of(root, *target).append(copy.deepcopy(item))
    return edit


HIGHLIGHTS, LINES = "force_highlightsPanel", "runtime_rca_salesTxnLineTable"
SUMMARY = "runtime_revenue_foundation_transactionSummary"


@pytest.mark.parametrize("copied", [False, True], ids=["moved", "copied"])
@pytest.mark.parametrize("page, flags, value, source, target, owners", [
    pytest.param(ACCOUNT_PAGE, (), "Account.RLM_Reset_Account", (HIGHLIGHTS, "actionNames"),
                 ("lst_dynamicRelatedList9", "actionNames"), ("utils", "payments"), id="button to another feature's region"),
    pytest.param(QUOTE_PAGE, (), "QuoteLineItem.RLM_Approval__c", (LINES, "displayFields"),
                 (LINES, "sidepanelDetailFields"), ("approvals", "the template"), id="column to the template"),
    pytest.param(QUOTE_PAGE, ("mfg_core=true",), "Quote.RLM_MFG_Margin__c", (SUMMARY, "footerFields"),
                 (LINES, "sidepanelDetailFields"), ("mfg_core", "the template"), id="property value to the template"),
    pytest.param(QUOTE_PAGE, ("mfg_core=true",), "QuoteLineItem.RLM_Approval__c", (LINES, "displayFields"),
                 (SUMMARY, "footerFields"), ("approvals", "mfg_core"), id="column to another feature's property"),
])
def test_a_button_or_column_stays_with_its_feature(tmp_path, caplog, page, flags, value, source, target, owners, copied):
    one = _OnePage(tmp_path, page, *flags)
    assert not one.write_back(_relisted(value, source, target, copied))
    assert f"{value} comes from {owners[0]} and would become part of {owners[1]}" in caplog.text


def test_a_button_or_column_that_is_no_features_own_can_go_into_any_list():
    from scripts.ux._writeback import _changed_owners, _Entry

    def page(*values):
        listed = "".join(f"<valueListItems><value>{v}</value></valueListItems>" for v in values)
        return ET.fromstring(f'<FlexiPage xmlns="{NS}"><componentInstance><componentInstanceProperties><name>l</name>'
                             f"<valueList>{listed}</valueList></componentInstanceProperties></componentInstance></FlexiPage>")

    def region(*values):
        return {"type": "add_component_property", "component_identifier": "c", "property": "l", "values": list(values)}
    button = {"type": "insert_action", "after": "Edit", "actions": ["Mine"]}

    def problems(feature, old, new, template=("Edit",), base=None):
        entries = [_Entry("a", Path("a"), button), _Entry(feature, Path(feature), old)]
        return _changed_owners(page(*template), entries, page(*(template if base is None else base)), [button, new])
    assert problems("b", region("X"), region("X", "Mine")) == ["Mine comes from a and would become part of b"]
    assert problems("a", region("X"), region("X", "Mine")) == []
    assert problems("b", region("X", "Mine"), region("Mine")) == []
    assert problems("b", region("X", "X__c"), region("X"), base=("Edit", "X")) == []
    assert problems("b", region("X", "X__c"), region("X"), base=("Edit", "X__c")) == [
        "X__c comes from b and would become part of the template"]
    assert problems("b", region("X"), region("X", "Edit", "New")) == []
    assert problems("b", region("X"), region("X", "Mine"), template=("Edit", "Mine")) == []
    assert problems("b", region("X"), region("X", "Edit"), base=()) == []
    assert problems("b", region("X"), region("X"), base=("Edit", "Mine")) == ["Mine comes from a and would become part of the template"]


def test_a_button_whose_neighbor_moved_to_another_list_is_named_with_it(tmp_path, caplog):
    edit = _relisted("CreateContract", (HIGHLIGHTS, "actionNames"), ("lst_dynamicRelatedList6", "actionNames"))
    with pytest.raises(UxError, match="; CreateContract is in actionNames of lst_dynamicRelatedList6; "
                                      "Quote.RLM_Submit_for_Approval is in actionNames of force_highlightsPanel\n"):
        _OnePage(tmp_path / "on", QUOTE_PAGE).write_back(edit, stops=False)
    caplog.clear()
    assert _OnePage(tmp_path / "off", QUOTE_PAGE, "approvals=false").write_back(edit)
    assert re.search("the approvals patch of .*, whose flag is off here, no longer fits the page: "
                     "Quote.RLM_Submit_for_Approval would be in a list of lst:dynamicRelatedList", caplog.text)
    assert "Quote.RLM_MFG_Create_Sales_Agreement, Quote.RLM_MFG_Create_Service_Contract would be in a list of" in caplog.text


def test_the_stop_names_the_column_that_is_in_another_list(tmp_path):
    """And where the others of its entry are. A blank dash is no column."""
    from scripts.ux._patch_ops import patch_values

    one = _OnePage(tmp_path, QUOTE_PAGE, "mfg_core=true")
    edit = _relisted("QuoteLineItem.UnitCost", (LINES, "sidepanelDetailFields"), (LINES, "displayFields"))
    with pytest.raises(UxError) as stopped:
        one.write_back(edit, stops=False)
    assert "; QuoteLineItem.UnitCost is in displayFields of runtime_rca_salesTxnLineTable" in str(stopped.value)
    assert "; QuoteLineItem.TotalCost is in sidepanelDetailFields of runtime_rca_salesTxnLineTable;" in str(stopped.value)
    assert patch_values({"type": "insert_action", "after": "Edit", "actions": ["Mine", None, ""]}) == {"Mine"}


def test_an_off_patch_that_builds_on_an_active_one_is_named(tmp_path, caplog):
    """large_stx_utils puts its button after one that utils adds."""
    one = _OnePage(tmp_path, ACCOUNT_PAGE)

    def edit(root):
        for values in root.iter(_tag("valueList")):
            for item in list(values):
                if item.findtext(_tag("value")) == "Account.RLM_QuickQuote":
                    values.remove(item)
    assert one.write_back(edit)
    assert re.search("the large_stx_utils patch of .*, whose flag is off here, no longer fits the page: "
                     "insert_action anchor 'Account.RLM_QuickQuote'", caplog.text)


def test_an_off_patch_that_did_not_fit_before_is_not_named(tmp_path, caplog):
    """Without utils, the button that large_stx_utils names is not on the page. Nor is it a problem when the org adds it."""
    one = _OnePage(tmp_path, ACCOUNT_PAGE, "utils=false")
    assert one.write_back(lambda root: None)
    assert one.write_back(lambda root: _list_of(root, HIGHLIGHTS, "actionNames").append(
        _xml_items("<valueListItems><value>Account.RLM_QuickQuote</value></valueListItems>")[0]))
    assert "large_stx_utils patch" not in caplog.text


def test_a_patched_component_under_a_new_identifier_beside_a_removed_one_of_its_kind_stops():
    """The page has no more of the kind than the template: only the unknown identifier shows it."""
    from scripts.ux._patch_ops import FAILED, REMOVED, reverse_patch

    def page(*names):
        items = "".join(map(item, names))
        return ET.fromstring(f'<FlexiPage xmlns="{NS}"><flexiPageRegions>{items}<name>main</name></flexiPageRegions></FlexiPage>')

    def item(name):
        return (f"<itemInstances><componentInstance><componentName>x:card</componentName><identifier>{name}</identifier>"
                "</componentInstance></itemInstances>")
    patch = {"type": "insert_after_xml", "anchor": "x", "xml": item("own")}
    log = logging.getLogger("reverse")
    assert reverse_patch(page("a", "own"), patch, page("a"), log) == REMOVED
    assert reverse_patch(page("renamed"), patch, page("a"), log) == FAILED


@pytest.mark.parametrize("text", ["patches:\n", "patches:\n  - type: no_such_type\n",
                                  "patches:\n  - type: insert_after_xml\n    anchor: nowhere\n    xml: '<a>'\n",
                                  "patches:\n  - type: [", "patches:\n  - insert_action\n", "- type: insert_action\n"],
                         ids=["no entries", "unknown type", "broken XML", "broken YAML", "no keys", "no patches key"])
def test_an_off_patch_that_cannot_be_read_does_not_stop_the_write_back(tmp_path, caplog, text):
    one = _OnePage(tmp_path, ORDER_PAGE)
    (one.flexipages / "patches/mfg_core" / f"{ORDER_PAGE.split('.')[0]}.yml").write_text(text, encoding="utf-8")
    assert one.write_back(lambda root: _take(root, "Record.Status"))
    assert ("the mfg_core patch of" in caplog.text) == (text != "patches:\n")


def test_no_patch_is_blamed_for_what_the_org_has_twice(tmp_path, caplog):
    one = _OnePage(tmp_path, ACCOUNT_PAGE)

    def edit(root):
        item = copy.deepcopy(_find_item(root, "Record.Phone")[1])
        item[0].find(_tag("identifier")).text = "org_phone"
        _place(root, item, "Record.Fax")
    assert one.write_back(edit)
    assert "no longer fits the page" not in caplog.text


def test_a_field_left_beside_another_features_can_name_it_by_hand(tmp_path, caplog):
    """The deleted field was between the two. The message says what is gone and what is there now."""
    one = _OnePage(tmp_path, QUOTE_PAGE, "large_stx=true")
    assert not one.write_back(lambda root: _take(root, "Record.StartDate"))
    assert "anchor 'StartDate' not found; right before it the org has Record.RLM_Payment_Terms__c" in caplog.text
    patch = one.flexipages / "patches/large_stx" / f"{QUOTE_PAGE.split('.')[0]}.yml"
    text = patch.read_text(encoding="utf-8")
    assert text.count('"StartDate"') == 1
    patch.write_text(text.replace('"StartDate"', '"RLM_Payment_Terms__c"'), encoding="utf-8")
    assert one.write_back(lambda root: None)
    assert one.comes_back()


@pytest.mark.parametrize("page, flag, edit, said", [
    (QUOTE_PAGE, "personas", lambda root: _instance(root, "runtime_sales_pathassistant_pathAssistant").extend(_xml_items(RULE)),
     "runtime_sales_pathassistant_pathAssistant would have 2 visibility rules"),
    (ACCOUNT_PAGE, "payments", lambda root: _place(root, _new_component("flexipage_tab7", "flexipage:tab"), "flexipage_tab5"),
     "flexipage_tab7 would be on the page 2 times")])
def test_a_patch_whose_flag_is_off_is_named_when_the_page_now_has_its_content(tmp_path, caplog, page, flag, edit, said):
    one = _OnePage(tmp_path, page, f"{flag}=false")
    assert one.write_back(lambda root: None)
    assert "no longer fits the page" not in caplog.text
    assert one.write_back(edit)
    assert re.search(f"the {flag} patch of .*, whose flag is off here, no longer fits the page: {said}", caplog.text)


def test_the_comparison_sees_what_a_user_sees():
    from scripts.ux._compare import page_differences

    def page(*items, name="main", kind="Region", setting="1", values=("a", "b"), rest=""):
        fields = "".join(
            f"<itemInstances><fieldInstance><fieldItem>Record.{f}</fieldItem><identifier>{f}{setting}</identifier>"
            f"</fieldInstance></itemInstances>" for f in items)
        listed = "".join(f"<valueListItems><value>{v}</value></valueListItems>" for v in values)
        return ET.fromstring(
            f'<FlexiPage xmlns="{NS}"><flexiPageRegions>{fields}<itemInstances><componentInstance>'
            f"<componentInstanceProperties><name>l</name><valueList>{listed}</valueList></componentInstanceProperties>"
            f"<componentName>x:y</componentName><identifier>c</identifier></componentInstance></itemInstances>"
            f"<name>{name}</name><type>{kind}</type></flexiPageRegions>{rest}<type>RecordPage</type></FlexiPage>")

    org = page("A", "B")
    assert page_differences(org, page("A", "B", setting="2")) == ([], [])  # a field's identifier is the org's
    assert page_differences(org, page("A", "B", values="ba")) == ([], ["c in region main"])
    for other, words in (
        (page("A"), "Record.B would be lost from region main"),
        (page("A", "B", "C"), "Record.C would be added to region main"),
        (page("B", "A"), "region main has Record.A, Record.B in the org, and would come back as Record.B, Record.A"),
        (page("A", "B", values="a"), "c in region main would come back"),
        (page("A", "B", name="other"), "region main would be lost"),
        (page("A", "B", kind="Facet"), "the settings of region main would change"),
        (page("A", "B", rest="<masterLabel>x</masterLabel>"), "the page's own settings would change"),
        (page("A", "B", "B"), "Record.B would be added to region main"),
    ):
        assert any(words in found for found in page_differences(org, other).content), words
