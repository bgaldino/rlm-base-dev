"""Tests for scripts.build_harness.tui.app safety behaviors."""

from __future__ import annotations

import sys
from threading import Event

from scripts.build_harness.tui import app, runner
from scripts.build_harness.tui.state import BuildConfig


def _config(alias: str = "ent-tui-a3f9") -> BuildConfig:
    return BuildConfig(org_shape="ent", org_alias=alias, days=30, flag_overrides={})


def test_validate_alias_rejects_path_separators_and_traversal() -> None:
    assert app._validate_alias_and_days("../escape", "7") is not None
    assert app._validate_alias_and_days("ent/tui", "7") is not None
    assert app._validate_alias_and_days(r"ent\\tui", "7") is not None


def test_persistent_run_logger_sanitizes_alias_fragment(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(app, "TUI_RUNS_ROOT", tmp_path / ".harness" / "tui-runs")
    logger = app.PersistentRunLogger(
        config=_config(alias="../unsafe/alias"),
        settings_snapshot={},
        effective_flags={},
    )
    # Run id/path must remain inside the configured output root.
    assert ".." not in logger.run_id
    assert "/" not in logger.run_id
    assert logger.run_dir.resolve().is_relative_to((tmp_path / ".harness" / "tui-runs").resolve())


def test_the_run_files_never_hold_the_org_password(tmp_path, monkeypatch) -> None:
    """Every file of a TUI run, for the row `cci org info` prints. The value is invented."""
    monkeypatch.setattr(app, "TUI_RUNS_ROOT", tmp_path / "tui-runs")
    logger = app.PersistentRunLogger(config=_config(), settings_snapshot={}, effective_flags={})
    command = tmp_path / "command.py"
    command.write_text("print('  \\x1b[1mpassword\\x1b[0m    Inv3nted#Value!42abc  ')\nraise SystemExit(1)\n")
    result = runner._run_command(
        [sys.executable, str(command)],
        stop_event=Event(),
        emit=logger.record_event,
        phase="materialize_org",
        step_number=0,
        step_label="org_info:demo",
        cwd=tmp_path,
    )
    logger.finalize(
        status="failed", total_steps=1, completed_steps=0, elapsed_seconds=1.0,
        terminal_payload={"failure_signature": result["failure_signature"]},
    )
    files = {path.name: path.read_text(encoding="utf-8") for path in logger.run_dir.iterdir()}
    assert len(files) == 4
    assert not [name for name, text in files.items() if "Inv3nted" in text]
    for name in ("events.jsonl", "command-output.log", "run_summary.json"):
        assert "<redacted>" in files[name], name


def test_stop_and_exit_deletes_only_orgs_created_in_run(monkeypatch) -> None:
    manager = app.BuildManagerApp()
    manager._active_org_alias = "existing-org"
    manager._org_created_in_run = False
    deleted_aliases: list[str] = []
    exits: list[bool] = []
    notices: list[str] = []
    monkeypatch.setattr(manager, "_delete_scratch_org", lambda alias: deleted_aliases.append(alias))
    monkeypatch.setattr(manager, "exit", lambda: exits.append(True))
    monkeypatch.setattr(manager, "notify", lambda message, **_kwargs: notices.append(str(message)))

    manager.stop_and_exit(delete_org=True)

    assert deleted_aliases == []
    assert any("Skipping delete" in message for message in notices)
    assert exits == [True]

