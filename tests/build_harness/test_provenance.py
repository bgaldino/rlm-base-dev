"""Tests for scripts.build_harness.harness.provenance.

The stamp_git_commit entry of build_provenance.json comes from build_stamp.json (or the single-line
``RLM_BUILD_STAMP`` fallback) plus a read of ``Latest`` from the org, compared by scripts.build_stamp.
"""

from __future__ import annotations

import json
from pathlib import Path

from scripts.build_harness.harness import provenance
from scripts.build_harness.harness.provenance import (
    parse_stamp_from_lines,
    parse_stamp_line,
    write_build_provenance,
)

FIXTURE = Path(__file__).resolve().parents[1] / "fixtures" / "build_stamp" / "v2_payload.json"
PAYLOAD = json.loads(FIXTURE.read_text(encoding="utf-8"))


def _scenario(tmp_path: Path, *, tail=None, stamp_file=None, log: str = "") -> Path:
    run_dir = tmp_path / "run-1"
    scenario_dir = run_dir / "scenarios" / "s"
    scenario_dir.mkdir(parents=True)
    (run_dir / "run_manifest.json").write_text(json.dumps({"git_sha": "x"}), encoding="utf-8")
    event = {"phase": "prepare_step", "target_name": "stamp_git_commit", "status": "success",
             "duration_seconds": 3, "recorded_at": "t", "tail": tail or []}
    (scenario_dir / "step_results.jsonl").write_text(json.dumps(event) + "\n", encoding="utf-8")
    (scenario_dir / "scenario.log").write_text(log, encoding="utf-8")
    if stamp_file is not None:
        (scenario_dir / "build_stamp.json").write_text(json.dumps(stamp_file), encoding="utf-8")
    return run_dir


def _write(run_dir: Path, read_org) -> dict:
    scenario_dir = run_dir / "scenarios" / "s"
    write_build_provenance(run_dir, scenario_dir, "s", "alias", "beta", {}, read_org=read_org)
    return json.loads((scenario_dir / "build_provenance.json").read_text(encoding="utf-8"))["stamp_git_commit"]


def test_parse_stamp_line_single_line() -> None:
    line = "RLM_BUILD_STAMP " + json.dumps(PAYLOAD, separators=(",", ":"))
    assert parse_stamp_line(line) == PAYLOAD
    assert parse_stamp_line("  [12:00] " + line) == PAYLOAD
    assert parse_stamp_line("RLM_BUILD_STAMP {not json") is None
    assert parse_stamp_line("unrelated") is None


def test_parse_stamp_from_lines_takes_the_last() -> None:
    old = "RLM_BUILD_STAMP " + json.dumps({"n": 1})
    new = "RLM_BUILD_STAMP " + json.dumps({"n": 2})
    assert parse_stamp_from_lines([old, "x", new]) == {"n": 2}
    assert parse_stamp_from_lines(["x"]) is None


def test_file_is_intended_and_matching_org_gives_match(tmp_path, monkeypatch) -> None:
    run_dir = _scenario(tmp_path, stamp_file=PAYLOAD)
    monkeypatch.setattr(provenance, "_verdict", lambda i, o: "match" if i == o else "mismatch")
    entry = _write(run_dir, lambda alias: dict(PAYLOAD))
    assert entry["intended"] == PAYLOAD
    assert entry["org"] == PAYLOAD
    assert entry["read_back"] == "match"
    assert entry["attempted"] is True and entry["event_status"] == "success"


def test_real_compare_mismatch(tmp_path) -> None:
    run_dir = _scenario(tmp_path, stamp_file=PAYLOAD)
    other = json.loads(json.dumps(PAYLOAD))
    other["git"]["commit"] = "b" * 40
    assert _write(run_dir, lambda alias: other)["read_back"] == "mismatch"
    fresh = _scenario(tmp_path / "again", stamp_file=PAYLOAD)
    assert _write(fresh, lambda alias: dict(PAYLOAD))["read_back"] == "match"


def test_org_read_failure_is_unverified_and_does_not_raise(tmp_path) -> None:
    run_dir = _scenario(tmp_path, stamp_file=PAYLOAD)

    def boom(alias):
        raise RuntimeError("org unreachable")

    entry = _write(run_dir, boom)
    assert entry["org"] is None
    assert entry["read_back"] == "unverified"
    assert entry["intended"] == PAYLOAD


def test_wrapped_log_is_irrelevant_and_single_line_tail_is_the_fallback(tmp_path) -> None:
    """A Rich-wrapped copy in scenario.log is never parsed; the single-line tail entry is."""
    line = "RLM_BUILD_STAMP " + json.dumps(PAYLOAD, separators=(",", ":"))
    wrapped = "\n".join([line[:40], line[40:80], line[80:]])
    run_dir = _scenario(tmp_path, tail=["noise", line], log=wrapped)
    entry = _write(run_dir, lambda alias: None)
    assert entry["intended"] == PAYLOAD

    run_dir2 = _scenario(tmp_path / "b", tail=[], log=wrapped)
    assert _write(run_dir2, lambda alias: None)["intended"] is None


def test_no_stamp_data_at_all_is_unverified(tmp_path) -> None:
    run_dir = _scenario(tmp_path)
    entry = _write(run_dir, lambda alias: None)
    assert entry["intended"] is None and entry["read_back"] == "unverified"


def test_write_all_survives_org_read_failure(tmp_path) -> None:
    run_dir = _scenario(tmp_path, stamp_file=PAYLOAD)
    (run_dir / "scenarios" / "s" / "scenario_manifest.json").write_text("{}", encoding="utf-8")

    def boom(alias):
        raise RuntimeError("x")

    provenance.write_all_build_provenance(
        run_dir, {"scenario_results": [{"scenario_id": "s", "org_alias": "alias"}]}, read_org=boom
    )
    assert (run_dir / "scenarios" / "s" / "build_provenance.json").exists()


def test_a_deleted_org_keeps_the_verdict_recorded_before_the_delete(tmp_path) -> None:
    run_dir = _scenario(tmp_path, stamp_file=PAYLOAD)
    scenario_dir = run_dir / "scenarios" / "s"
    first = _write(run_dir, lambda alias: dict(PAYLOAD))
    with (scenario_dir / "step_results.jsonl").open("a", encoding="utf-8") as handle:
        handle.write(json.dumps({"phase": "cleanup", "target_name": "scratch_delete", "status": "success"}) + "\n")

    def gone(alias):
        raise AssertionError("the deleted org must not be read")

    again = _write(run_dir, gone)
    assert again["org"] == first["org"]
    assert again["read_back"] == first["read_back"]


def test_a_live_org_overwritten_later_keeps_the_stamp_read_at_build_time(tmp_path) -> None:
    run_dir = _scenario(tmp_path, stamp_file=PAYLOAD)
    first = _write(run_dir, lambda alias: dict(PAYLOAD))
    assert first["read_back"] == "match"
    again = _write(run_dir, lambda alias: dict(PAYLOAD, commit="f" * 40))
    assert again["org"] == first["org"]
    assert again["read_back"] == "match"


def test_a_new_stamp_event_is_read_afresh(tmp_path) -> None:
    run_dir = _scenario(tmp_path, stamp_file=PAYLOAD)
    _write(run_dir, lambda alias: dict(PAYLOAD))
    events = run_dir / "scenarios" / "s" / "step_results.jsonl"
    event = json.loads(events.read_text(encoding="utf-8"))
    event["recorded_at"] = "later"
    events.write_text(json.dumps(event) + "\n", encoding="utf-8")
    again = _write(run_dir, lambda alias: None)
    assert again["org"] is None and again["read_back"] == "unverified"


def test_report_passes_the_manifest_sf_alias(tmp_path, monkeypatch) -> None:
    run_dir = _scenario(tmp_path, stamp_file=PAYLOAD)
    scenario_dir = run_dir / "scenarios" / "s"
    (scenario_dir / "scenario_manifest.json").write_text(
        json.dumps({"org_alias": "a", "sf_alias": "other__a"}), encoding="utf-8")
    seen = []
    monkeypatch.setattr("scripts.build_harness.harness.provenance.read_org_records",
                        lambda alias, sf_alias=None: seen.append(sf_alias))
    from scripts.build_harness.harness.provenance import write_all_build_provenance
    write_all_build_provenance(run_dir, {"scenario_results": [{"scenario_id": "s", "org_alias": "a"}]})
    assert seen == ["other__a"]


def test_a_missing_history_record_is_a_mismatch_even_when_latest_matches(tmp_path, monkeypatch) -> None:
    run_dir = _scenario(tmp_path, stamp_file=PAYLOAD)
    scenario_dir = run_dir / "scenarios" / "s"
    monkeypatch.setattr(provenance, "read_org_records", lambda alias, sf_alias=None: {"Latest": dict(PAYLOAD)})
    monkeypatch.setattr(provenance, "_verdict", lambda i, o: "match" if i == o else "mismatch")
    monkeypatch.setattr(provenance, "_history_name", lambda intended: "B20260101000000_abcdef12")
    write_build_provenance(run_dir, scenario_dir, "s", "alias", "beta", {})
    out = json.loads((scenario_dir / "build_provenance.json").read_text(encoding="utf-8"))["stamp_git_commit"]
    assert out["history_checked"] is True and out["history"] is None
    assert out["read_back"] == "mismatch"

    both = {"Latest": dict(PAYLOAD), "B20260101000000_abcdef12": dict(PAYLOAD)}
    (scenario_dir / "build_provenance.json").unlink()
    monkeypatch.setattr(provenance, "read_org_records", lambda alias, sf_alias=None: both)
    write_build_provenance(run_dir, scenario_dir, "s", "alias", "beta", {})
    out = json.loads((scenario_dir / "build_provenance.json").read_text(encoding="utf-8"))["stamp_git_commit"]
    assert out["read_back"] == "match"


def test_a_reached_verdict_survives_regeneration_without_the_file_or_org(tmp_path) -> None:
    run_dir = _scenario(tmp_path, stamp_file=PAYLOAD)
    scenario_dir = run_dir / "scenarios" / "s"
    first = _write(run_dir, lambda alias: dict(PAYLOAD))
    assert first["read_back"] == "match"
    (scenario_dir / "build_stamp.json").unlink()
    again = _write(run_dir, lambda alias: None)
    assert again["read_back"] == "match" and again["intended"] == PAYLOAD


def test_effective_flags_in_provenance_redact_secret_looking_keys(tmp_path) -> None:
    run_dir = _scenario(tmp_path, stamp_file=PAYLOAD)
    scenario_dir = run_dir / "scenarios" / "s"
    write_build_provenance(run_dir, scenario_dir, "s", "alias", "beta", {"api-key": "x", "pde": True},
                           read_org=lambda alias: None)
    flags = json.loads((scenario_dir / "build_provenance.json").read_text(encoding="utf-8"))["effective_flags"]
    assert flags == {"api-key": "[REDACTED]", "pde": True}
