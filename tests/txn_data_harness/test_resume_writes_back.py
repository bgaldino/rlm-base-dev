"""A resumed run saves back to the manifest file it was loaded from, never under the output root.

The output root (scripts/_output_root.py) only places NEW runs. A `cli step` or `cli unapply`
given a manifest saves every checkpoint to that same resolved file: otherwise the original stays
stale and the next `step` runs a finished stage again, creating duplicate records in the org.
Each case runs a fresh interpreter from a chosen folder (the run-file folder is fixed at import)
with stand-ins for the org client and the stage itself; RLM_TEST_CALLS records what they did.
"""

from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path

import pytest

from .test_manifest_dir import GUARD, _env, _exec

REPO_ROOT = Path(__file__).resolve().parents[2]
CHILD = GUARD + """
import json, sys
from scripts.txn_data_harness import auth, cli
from scripts.txn_data_harness.discovery import Account
def _note(what):
    with open(os.environ["RLM_TEST_CALLS"], "a", encoding="utf-8") as fh:
        fh.write(what + "\\n")
auth.SfRestClient.from_alias = classmethod(lambda *a, **k: _note("client") or object())
cli._resolve_step_account = lambda *a: Account(id="001A", name="Acme")
cli.discover = lambda *a, **k: None
cli._build_step_context = lambda *a, **k: None
def _execute(name, ctx, m):
    _note("stage " + name)
    m.reached_stage = "invoice_posted"
    return m
cli.execute_step = _execute
cli.lifecycle.read_applications = lambda client, kind, ids: [
    {"Id": i, "Type": "Applied", "_level": "line", "_unapplied": False, "PaymentId": "0a1",
     "Amount": 5} for i in ids]
cli.lifecycle.unapply_payment_line = lambda client, pid, rid: _note("unapply " + rid) or "NEWROW"
sys.exit(cli.main(sys.argv[1:]))
"""
RUN = "DEMO-RESUME"


def _manifest(path: Path, **fields) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    body = {"run_id": RUN, "kind": "invoice_ingestion", "account_id": "001A",
            "account_name": "Acme", "reached_stage": "invoice_draft", "invoice_id": "3tt1"}
    body.update(fields)
    path.write_text(json.dumps(body), encoding="utf-8")
    return path


def _cli(args: list[str], cwd: Path, root: Path | None = None):
    """Run the cli in a child; return (result, calls). ``root`` sets RLM_OUTPUT_ROOT."""
    with tempfile.TemporaryDirectory() as scratch:
        calls = Path(scratch, "calls")
        extra = {"RLM_TEST_CALLS": str(calls)}
        if root is not None:
            extra["RLM_OUTPUT_ROOT"] = str(root)
        run = _exec(["-c", CHILD, *args], cwd, _env(**extra))
        done = calls.read_text(encoding="utf-8").splitlines() if calls.exists() else []
    return run, done


def _step(ref: str, cwd: Path, root: Path | None = None):
    return _cli(["step", "--target-org", "x", "--manifest", ref, "--to-stage", "invoice_posted"],
                cwd, root)


def _stages(calls: list[str]) -> list[str]:
    return [c for c in calls if c.startswith("stage ")]


def _json_files(folder: Path) -> list[Path]:
    return sorted(folder.rglob("*.json")) if folder.exists() else []


def test_absolute_path_from_outside_the_clone_saves_back_and_a_second_step_runs_nothing(
        tmp_path: Path) -> None:
    source = _manifest(tmp_path / "clone" / "out" / f"{RUN}.json")
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()

    first, calls = _step(str(source), elsewhere)
    assert first.returncode == 0, first.stderr
    assert _stages(calls) == ["stage promote_to_posted"], calls
    assert json.loads(source.read_text())["reached_stage"] == "invoice_posted"
    assert json.loads(first.stdout)["path"] == str(source.resolve())
    assert _json_files(elsewhere) == [], "the resume wrote a second copy under the output root"

    second, calls = _step(str(source), elsewhere)
    assert second.returncode == 0, second.stderr
    assert _stages(calls) == [], "the second step ran the finished stage again"


def test_relative_path_from_inside_the_clone_saves_back(tmp_path: Path) -> None:
    source = _manifest(tmp_path / "runs" / f"{RUN}.json")
    root = tmp_path / "root"  # keeps any stray write out of the real clone
    relative = os.path.relpath(source, REPO_ROOT)

    run, calls = _step(relative, REPO_ROOT, root)
    assert run.returncode == 0, run.stderr
    assert json.loads(source.read_text())["reached_stage"] == "invoice_posted"
    assert _json_files(root) == []
    assert not (REPO_ROOT / "scripts" / "txn_data_harness" / "out" / f"{RUN}.json").exists()


def test_manifest_under_the_output_root_saves_back_by_run_id_and_by_path(tmp_path: Path) -> None:
    work = tmp_path / "work"
    source = _manifest(work / "scripts" / "txn_data_harness" / "out" / f"{RUN}.json")
    run, calls = _step(RUN, work)
    assert run.returncode == 0, run.stderr
    assert json.loads(source.read_text())["reached_stage"] == "invoice_posted"
    assert _json_files(work) == [source]

    _manifest(source)  # back to invoice_draft
    run, calls = _step(str(source), work)
    assert run.returncode == 0, run.stderr
    assert json.loads(source.read_text())["reached_stage"] == "invoice_posted"
    assert _json_files(work) == [source]


def test_symlinked_manifest_saves_to_the_file_it_points_at(tmp_path: Path) -> None:
    real = _manifest(tmp_path / "real" / f"{RUN}.json")
    link = tmp_path / "link.json"
    link.symlink_to(real)
    run, _ = _step(str(link), tmp_path)
    assert run.returncode == 0, run.stderr
    assert link.is_symlink(), "the save replaced the link instead of the file it points at"
    assert json.loads(real.read_text())["reached_stage"] == "invoice_posted"


@pytest.mark.skipif(os.geteuid() == 0, reason="root can write anywhere")
@pytest.mark.parametrize("what", ["file", "folder"])
def test_read_only_destination_stops_before_any_stage(tmp_path: Path, what: str) -> None:
    source = _manifest(tmp_path / "runs" / f"{RUN}.json")
    target = source if what == "file" else source.parent
    target.chmod(0o400 if what == "file" else 0o500)
    try:
        elsewhere = tmp_path / "elsewhere"
        elsewhere.mkdir()
        run, calls = _step(str(source), elsewhere)
    finally:
        target.chmod(0o600 if what == "file" else 0o700)
    assert run.returncode == 1, (run.stdout, run.stderr)
    assert calls == [], "the client was built or a stage ran before the save check"
    lines = [ln for ln in run.stderr.splitlines() if ln.strip() and ln != "Org: x"]
    assert len(lines) == 1 and str(source.resolve()) in run.stderr, run.stderr
    assert json.loads(source.read_text())["reached_stage"] == "invoice_draft"


def test_unapply_records_the_new_row_in_the_file_it_was_given(tmp_path: Path) -> None:
    source = _manifest(tmp_path / "clone" / f"{RUN}.json", reached_stage="payment_applied",
                       application_level="line", payment_ids=["0a1"],
                       payment_application_ids=["0b1"])
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    run, calls = _cli(["unapply", "--target-org", "x", "--manifest", str(source), "--only", "payment"],
                      elsewhere)
    assert run.returncode == 0, (run.stdout, run.stderr)
    assert "unapply 0b1" in calls
    assert json.loads(source.read_text())["unapplied_row_ids"] == ["NEWROW"]
    assert _json_files(elsewhere) == []


@pytest.mark.skipif(os.geteuid() == 0, reason="root can write anywhere")
@pytest.mark.parametrize("what", ["file", "folder"])
def test_unapply_with_a_read_only_destination_stops_before_the_org(
        tmp_path: Path, what: str) -> None:
    source = _manifest(tmp_path / "runs" / f"{RUN}.json", reached_stage="payment_applied",
                       payment_ids=["0a1"], payment_application_ids=["0b1"])
    target = source if what == "file" else source.parent
    target.chmod(0o400 if what == "file" else 0o500)
    try:
        run, calls = _cli(["unapply", "--target-org", "x", "--manifest", str(source)], tmp_path)
    finally:
        target.chmod(0o600 if what == "file" else 0o700)
    assert run.returncode == 2, (run.stdout, run.stderr)
    assert calls == []
    assert str(source.resolve()) in run.stderr


def test_a_new_run_still_writes_under_the_output_root(tmp_path: Path) -> None:
    from scripts.txn_data_harness.manifests import manifest_file, write_manifest
    from scripts.txn_data_harness.models import Manifest

    m = Manifest(run_id="DEMO-NEW")
    assert m.source_path is None
    path = write_manifest(m, manifest_dir=tmp_path)
    assert path == tmp_path / "DEMO-NEW.json"
    assert "source_path" not in json.loads(path.read_text())
    assert manifest_file(m, tmp_path) == path


def test_a_broken_output_root_does_not_block_a_resume_of_a_file_elsewhere(tmp_path: Path) -> None:
    source = _manifest(tmp_path / "runs" / f"{RUN}.json")
    work = tmp_path / "work"
    work.mkdir()
    (work / "scripts").write_text("x", encoding="utf-8")  # no run-file folder can be made here
    run, calls = _step(str(source), work)
    assert run.returncode == 0, run.stderr
    assert json.loads(source.read_text())["reached_stage"] == "invoice_posted"
    assert (work / "scripts").is_file()


def test_a_missing_manifest_stops_in_one_line_before_the_org(tmp_path: Path) -> None:
    run, calls = _step(str(tmp_path / "nope.json"), tmp_path)
    assert run.returncode == 2 and calls == [], (run.stdout, run.stderr)
    lines = [ln for ln in run.stderr.splitlines() if ln.strip() and ln != "Org: x"]
    assert len(lines) == 1 and "Traceback" not in run.stderr, run.stderr


@pytest.mark.skipif(os.geteuid() == 0, reason="root can write anywhere")
def test_a_step_with_nothing_left_runs_on_a_read_only_manifest(tmp_path: Path) -> None:
    """Nothing runs, so nothing is saved: the summary prints and the exit is 0, as before."""
    source = _manifest(tmp_path / "runs" / f"{RUN}.json", reached_stage="invoice_posted")
    source.chmod(0o400)
    try:
        run, calls = _step(str(source), tmp_path)
    finally:
        source.chmod(0o600)
    assert run.returncode == 0, (run.stdout, run.stderr)
    assert _stages(calls) == []
    assert json.loads(run.stdout)["reached_stage"] == "invoice_posted"


def test_a_save_keeps_the_file_mode_the_user_chose(tmp_path: Path) -> None:
    from scripts.txn_data_harness.manifests import load_manifest, write_manifest

    source = _manifest(tmp_path / "runs" / f"{RUN}.json")
    source.chmod(0o600)
    m = load_manifest(str(source))
    m.reached_stage = "invoice_posted"
    assert write_manifest(m) == source.resolve()
    assert (source.stat().st_mode & 0o777) == 0o600
    assert json.loads(source.read_text())["reached_stage"] == "invoice_posted"


def test_a_copy_of_a_loaded_manifest_keeps_its_file(tmp_path: Path) -> None:
    import dataclasses

    from scripts.txn_data_harness.manifests import load_manifest
    from scripts.txn_data_harness.models import Manifest

    source = _manifest(tmp_path / f"{RUN}.json")
    m = load_manifest(str(source))
    assert dataclasses.replace(m).source_path == source.resolve()
    assert dataclasses.replace(m, reached_stage="invoice_posted").source_path == source.resolve()
    # A saved manifest never carries the field, and from_dict ignores one that does.
    assert Manifest.from_dict({**m.to_dict(), "source_path": "/elsewhere"}).source_path is None
