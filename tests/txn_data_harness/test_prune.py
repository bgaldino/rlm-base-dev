"""Tests for retention parsing and manifest pruning."""

from __future__ import annotations

import datetime as dt
import os

import pytest

from scripts.txn_data_harness.manifests import (
    parse_retention,
    prune_old_runs,
    write_manifest,
)
from scripts.txn_data_harness.models import Manifest


@pytest.mark.parametrize("text,expected", [
    ("30m", dt.timedelta(minutes=30)),
    ("24h", dt.timedelta(hours=24)),
    ("7d", dt.timedelta(days=7)),
    ("2w", dt.timedelta(weeks=2)),
    ("7D", dt.timedelta(days=7)),
    (" 45s ", dt.timedelta(seconds=45)),
])
def test_parse_retention_valid(text: str, expected: dt.timedelta) -> None:
    assert parse_retention(text) == expected


@pytest.mark.parametrize("text", ["", "0d", "-3d", "7x", "abc", "7"])
def test_parse_retention_invalid(text: str) -> None:
    with pytest.raises(ValueError):
        parse_retention(text)


def _out_dir(tmp_path):
    out = tmp_path / "out"
    out.mkdir()
    return out


def test_prune_refuses_unexpected_directory(tmp_path) -> None:
    bad = tmp_path / "datasets"
    bad.mkdir()
    with pytest.raises(ValueError, match="Refusing to prune"):
        prune_old_runs(dt.timedelta(days=1), manifest_dir=bad, dry_run=False)


def test_prune_dry_run_reports_but_keeps_files(tmp_path) -> None:
    out = _out_dir(tmp_path)
    old = write_manifest(Manifest(run_id="DEMO-OLD"), manifest_dir=out)
    os.utime(old, (1, 1))  # epoch -> definitely older than any retention

    removed = prune_old_runs(
        dt.timedelta(seconds=1), manifest_dir=out, dry_run=True, safe_root=out
    )

    assert removed == [old]
    assert old.exists()  # dry run does not delete


def test_prune_deletes_only_files_past_cutoff(tmp_path) -> None:
    out = _out_dir(tmp_path)
    old = write_manifest(Manifest(run_id="DEMO-OLD"), manifest_dir=out)
    new = write_manifest(Manifest(run_id="DEMO-NEW"), manifest_dir=out)
    now = dt.datetime.now(dt.timezone.utc)
    os.utime(old, (1, 1))
    os.utime(new, (now.timestamp(), now.timestamp()))

    removed = prune_old_runs(
        dt.timedelta(hours=1), manifest_dir=out, dry_run=False, now=now, safe_root=out
    )

    assert removed == [old]
    assert not old.exists()
    assert new.exists()


def test_prune_leaves_files_the_harness_did_not_write(tmp_path) -> None:
    out = _out_dir(tmp_path)
    mine = write_manifest(Manifest(run_id="DEMO-20260101T000000Z"), manifest_dir=out)
    report = out / "DEMO-20260101T000000Z-report.json"
    foreign = out / "notes.json"
    other = out / "config.json"
    for path in (report, foreign, other):
        path.write_text("{}\n", encoding="utf-8")
    for path in (mine, report, foreign, other):
        os.utime(path, (1, 1))

    removed = prune_old_runs(
        dt.timedelta(seconds=1), manifest_dir=out, dry_run=False, safe_root=out
    )

    assert sorted(removed) == sorted([mine, report])
    assert foreign.exists() and other.exists()


def test_prune_rejects_zero_retention(tmp_path) -> None:
    with pytest.raises(ValueError):
        prune_old_runs(dt.timedelta(0), manifest_dir=_out_dir(tmp_path))


def test_unusable_folder_is_refused_everywhere_even_if_the_stand_in_path_exists(
        tmp_path, monkeypatch) -> None:
    from scripts.txn_data_harness import manifests, report

    # Make the stand-in path a real folder, as it could be on some machine.
    stand_in = tmp_path / "rlm-output-root-unavailable"
    stand_in.mkdir()
    monkeypatch.setattr(manifests, "_UNUSABLE_DIR", stand_in)
    monkeypatch.setattr(manifests, "MANIFEST_DIR_ERROR", OSError(13, "no folder"))
    with pytest.raises(ValueError, match="cannot choose a folder"):
        manifests.write_manifest(Manifest(run_id="X"), manifest_dir=stand_in)
    with pytest.raises(ValueError, match="cannot choose a folder"):
        manifests.manifest_path("X", stand_in)
    with pytest.raises(ValueError, match="cannot choose a folder"):
        manifests.list_manifests(stand_in)
    with pytest.raises(ValueError, match="cannot choose a folder"):
        manifests.resolve_manifest_path("X", stand_in)
    with pytest.raises(ValueError, match="cannot choose a folder"):
        manifests.load_manifest("X", stand_in)
    with pytest.raises(ValueError, match="cannot choose a folder"):
        report.write_batch_report({"base_run_id": "B"}, stand_in)
    assert list(stand_in.iterdir()) == []
    # An explicit, different folder is still usable.
    other = tmp_path / "other"
    other.mkdir()
    assert manifests.write_manifest(Manifest(run_id="Y"), manifest_dir=other).exists()
    # An explicit path still works, whatever the default folder is.
    explicit = other / "Y.json"
    assert manifests.resolve_manifest_path(str(explicit), stand_in) == explicit
    assert manifests.load_manifest(str(explicit), stand_in).run_id == "Y"
