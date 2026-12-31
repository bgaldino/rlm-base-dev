"""The CumulusCI probes in org_identity, run for real against a fake CumulusCI and keychain."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from scripts.build_harness.harness import org_identity

_ID = "00D000000000001AAA"
_OTHER = "00D000000000002AAA"

# Only what the probe scripts import. Touching `org_id` or `sfdx_info` on the config object
# could make the real CumulusCI create an org, so the fake refuses both.
_FAKE_MODULES = {
    "cumulusci/__init__.py": "",
    "cumulusci/cli/__init__.py": "",
    "cumulusci/core/__init__.py": "",
    "cumulusci/core/exceptions.py": "class OrgNotFound(Exception):\n    pass\n",
    "cumulusci/core/config.py": (
        "class ScratchOrgConfig:\n"
        "    def __init__(self, config):\n"
        "        self.config = dict(config)\n"
        "        self.scratch = config.get('scratch', True)\n"
        "        self.created = config.get('created', True)\n"
        "        self.expired = config.get('expired', False)\n"
        "        self.sfdx_alias = config.get('sfdx_alias')\n"
        "    @property\n"
        "    def org_id(self):\n"
        "        raise AssertionError('probe read org_id from the object')\n"
        "    @property\n"
        "    def sfdx_info(self):\n"
        "        raise AssertionError('probe read sfdx_info')\n"
    ),
    "cumulusci/cli/runtime.py": (
        "import json, os\n"
        "from cumulusci.core.config import ScratchOrgConfig\n"
        "from cumulusci.core.exceptions import OrgNotFound\n"
        "class _Keychain:\n"
        "    def get_org(self, name):\n"
        "        with open(os.environ['FAKE_CCI_KEYCHAIN']) as handle:\n"
        "            orgs = json.load(handle)\n"
        "        if name not in orgs:\n"
        "            raise OrgNotFound(name)\n"
        "        return ScratchOrgConfig(orgs[name])\n"
        "class CliRuntime:\n"
        "    def __init__(self):\n"
        "        self.keychain = _Keychain()\n"
    ),
}


@pytest.fixture
def keychain(tmp_path, monkeypatch):
    """Write the fake keychain's orgs; the real probe scripts run under this interpreter."""
    fake = tmp_path / "fake_cci"
    for name, text in _FAKE_MODULES.items():
        (fake / name).parent.mkdir(parents=True, exist_ok=True)
        (fake / name).write_text(text, encoding="utf-8")
    path = tmp_path / "keychain.json"
    monkeypatch.setenv("PYTHONPATH", str(fake))
    monkeypatch.setenv("FAKE_CCI_KEYCHAIN", str(path))
    monkeypatch.setenv("RLM_CCI_PYTHON", sys.executable)

    def _write(orgs):
        path.write_text(json.dumps(orgs), encoding="utf-8")
    return _write


def _sf_displays(monkeypatch, displayed_id):
    """Run the CCI probe for real; answer `sf org display` with `displayed_id`."""
    real_run = subprocess.run

    def _run(command, **kwargs):
        if command[1:2] == ["-c"]:
            return real_run(command, **kwargs)
        return subprocess.CompletedProcess(command, 0, stdout=json.dumps({"result": {"id": displayed_id}}), stderr="")
    monkeypatch.setattr(org_identity.subprocess, "run", _run)


def test_binding_probe_reads_the_stored_org_id(tmp_path, keychain) -> None:
    keychain({"a": {"org_id": _ID, "sfdx_alias": "rlm-base__a"}})
    assert org_identity.check_cci_binding(tmp_path, "a", _ID) == (None, False)


def test_binding_probe_reports_another_stored_org_as_a_mismatch(tmp_path, keychain) -> None:
    keychain({"a": {"org_id": _OTHER}})
    error, inconclusive = org_identity.check_cci_binding(tmp_path, "a", _ID)
    assert error and _OTHER in error and inconclusive is False


@pytest.mark.parametrize("orgs, inconclusive", [
    ({}, False),                                    # OrgNotFound is an answer: no registration
    ({"a": {"org_id": _ID, "expired": True}}, False),
    ({"a": {"sfdx_alias": "rlm-base__a"}}, True),   # live, but no stored id to tell which org
])
def test_binding_probe_refusals(tmp_path, keychain, orgs, inconclusive) -> None:
    keychain(orgs)
    error, answered_inconclusive = org_identity.check_cci_binding(tmp_path, "a", _ID)
    assert error and answered_inconclusive is inconclusive


def test_adoption_probe_confirms_a_matching_registration(tmp_path, keychain, monkeypatch) -> None:
    keychain({"a": {"org_id": _ID, "sfdx_alias": "sf-a"}})
    _sf_displays(monkeypatch, _ID[:15])
    assert org_identity.check_adopted_org(tmp_path, "a", "sf-a", _ID) == (None, False)


@pytest.mark.parametrize("orgs, displayed, inconclusive", [
    ({"a": {"org_id": _OTHER, "sfdx_alias": "sf-a"}}, _ID, False),
    ({"a": {"org_id": _ID, "sfdx_alias": "sf-other"}}, _ID, False),  # not the alias asked about
    ({"a": {"org_id": _ID, "sfdx_alias": "sf-a"}}, _OTHER, False),
    ({"a": {"sfdx_alias": "sf-a"}}, _ID, True),                      # no stored id
    ({"a": {"org_id": _ID, "sfdx_alias": "sf-a"}}, None, True),      # sf gave no id
])
def test_adoption_probe_refusals(tmp_path, keychain, monkeypatch, orgs, displayed, inconclusive) -> None:
    keychain(orgs)
    _sf_displays(monkeypatch, displayed)
    error, answered_inconclusive = org_identity.check_adopted_org(tmp_path, "a", "sf-a", _ID)
    assert error and answered_inconclusive is inconclusive


def _executable(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    path.chmod(0o755)
    return path


@pytest.mark.skipif(os.name == "nt", reason="shebang launchers and symlinks")
def test_cci_python_follows_a_pipx_style_symlinked_launcher(tmp_path, monkeypatch) -> None:
    venv_python = _executable(tmp_path / "pipx/venvs/cumulusci/bin/python", "#!/bin/sh\n")
    launcher = _executable(tmp_path / "pipx/venvs/cumulusci/bin/cci", f"#!{venv_python}\nimport sys\n")
    bin_dir = tmp_path / "local-bin"
    bin_dir.mkdir()
    (bin_dir / "cci").symlink_to(launcher)
    monkeypatch.delenv("RLM_CCI_PYTHON", raising=False)
    monkeypatch.setenv("PATH", str(bin_dir))
    assert org_identity.cci_python() == str(venv_python)


@pytest.mark.skipif(os.name == "nt", reason="shebang launchers")
def test_cci_python_uses_the_python_beside_a_non_python_launcher(tmp_path, monkeypatch) -> None:
    venv_bin = tmp_path / "venv/bin"
    _executable(venv_bin / "cci", "#!/bin/sh\nexec \"$(dirname \"$0\")/python3\" -m cumulusci \"$@\"\n")
    beside = _executable(venv_bin / "python3", "#!/bin/sh\n")
    monkeypatch.delenv("RLM_CCI_PYTHON", raising=False)
    monkeypatch.setenv("PATH", str(venv_bin))
    assert org_identity.cci_python() == str(beside)


@pytest.mark.skipif(os.name == "nt", reason="shebang launchers")
def test_cci_python_prefers_the_shebang_over_a_sibling_python(tmp_path, monkeypatch) -> None:
    venv_python = _executable(tmp_path / "venvs/cumulusci/python", "#!/bin/sh\n")
    bin_dir = tmp_path / "bin"
    _executable(bin_dir / "cci", f"#!{venv_python}\nimport sys\n")
    _executable(bin_dir / "python3", "#!/bin/sh\n")  # a different sibling that must lose
    monkeypatch.delenv("RLM_CCI_PYTHON", raising=False)
    monkeypatch.setenv("PATH", str(bin_dir))
    assert org_identity.cci_python() == str(venv_python)


@pytest.mark.skipif(os.name == "nt", reason="symlinks")
def test_cci_python_looks_beside_the_resolved_launcher_not_the_link(tmp_path, monkeypatch) -> None:
    real_bin = tmp_path / "venv/bin"
    _executable(real_bin / "cci", "#!/bin/sh\nexec python3 -m cumulusci \"$@\"\n")
    venv_python = _executable(real_bin / "python3", "#!/bin/sh\n")
    link_bin = tmp_path / "links"
    link_bin.mkdir()
    (link_bin / "cci").symlink_to(real_bin / "cci")
    _executable(link_bin / "python3", "#!/bin/sh\n")  # beside the link: the wrong one
    monkeypatch.delenv("RLM_CCI_PYTHON", raising=False)
    monkeypatch.setenv("PATH", str(link_bin))
    assert org_identity.cci_python() == str(venv_python)


def test_cci_python_prefers_the_override_then_falls_back_to_this_interpreter(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("PATH", str(tmp_path))  # no `cci` here
    monkeypatch.setenv("RLM_CCI_PYTHON", "/opt/worker/python")
    assert org_identity.cci_python() == "/opt/worker/python"
    monkeypatch.delenv("RLM_CCI_PYTHON")
    assert org_identity.cci_python() == sys.executable


def test_probe_runs_under_the_interpreter_behind_cci(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(org_identity, "cci_python", lambda: "/venv/bin/python")
    seen = []
    monkeypatch.setattr(org_identity.subprocess, "run", lambda command, **_k: (
        seen.append(command[0]) or subprocess.CompletedProcess(command, 3, stdout="", stderr="")))
    org_identity.check_cci_binding(tmp_path, "a", _ID)
    org_identity.check_adopted_org(tmp_path, "a", "sf-a", _ID)
    assert seen[0] == "/venv/bin/python" and seen[1] == "/venv/bin/python"


def test_created_org_id_reads_the_org_id_row_of_cci_org_info() -> None:
    table = ["  Org: a", " \u2500\u2500\u2500\u2500 ", "  \x1b[1minstance_url\x1b[0m   https://example.invalid",
             f"  \x1b[1morg_id\x1b[0m         {_ID}", "  \x1b[1mpassword\x1b[0m       <redacted>"]
    assert org_identity.created_org_id(table) == _ID
    assert org_identity.created_org_id(table + [f"  org_id  {_OTHER}"]) is None  # two answers: none
    assert org_identity.created_org_id(["  org_id  TOKEN-CANARY"]) is None
    assert org_identity.created_org_id(["Org: a"]) is None
