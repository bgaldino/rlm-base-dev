"""Offline tests for the per-job isolated feature flag editor."""

from __future__ import annotations

import asyncio
import json

import pytest

from scripts.build_harness.tui import isolated_flags
from scripts.build_harness.tui.app import BuildManagerApp


CCI = b'''project:
  custom:
    # Data
    billing: true  # Build billing settings
    ux: false      # Assemble user experience
    flag_rules_allow: ""
#------------------------------#
# TASK SETTINGS #
#------------------------------#
    # An explanation of another setting
    task_active: &task_active false
'''
SCENARIOS = json.dumps({"scenarios": [{
    "scenario_id": "ent-default", "flag_overrides": {"billing": False, "ux": True}
}]}).encode()


@pytest.fixture
def source_reader(monkeypatch):
    def read(_source, _ref, _local, relative_path):
        return CCI if relative_path == "cumulusci.yml" else SCENARIOS
    monkeypatch.setattr("scripts.build_harness.tui.isolated_wizard.read_source_file", read)


def _draft(overrides=None):
    return {"source": "/fake/source", "ref": "feature", "include_local": False,
            "scenario_id": "ent-default", "overrides": overrides or {"billing": True, "custom_label": "keep"}}


def test_loader_merges_defaults_profile_and_per_job_values_and_descriptions(source_reader):
    data = isolated_flags.load_flag_context(_draft())
    assert data["baseline"] == {"billing": False, "ux": True}
    assert data["values"] == {"billing": True, "ux": True}
    assert data["non_boolean"] == {"custom_label": "keep"}
    assert data["groups"] == [("Data", ["billing", "ux"])]
    assert data["descriptions"]["billing"] == "Build billing settings"


def test_editor_preserves_hidden_task_settings_without_exposing_them(source_reader):
    data = isolated_flags.load_flag_context(_draft({"task_active": True}))
    assert "task_active" not in data["values"]
    assert data["non_boolean"] == {"task_active": True}


def test_loader_rejects_malformed_overrides_and_unknown_profile(source_reader):
    with pytest.raises(ValueError, match="not valid JSON"):
        isolated_flags.load_flag_context(_draft("bad-json"))
    draft = _draft()
    draft["scenario_id"] = "missing"
    with pytest.raises(ValueError, match="Expected one selected profile"):
        isolated_flags.load_flag_context(draft)
    with pytest.raises(ValueError, match="must be true or false"):
        isolated_flags.load_flag_context(_draft({"billing": "false"}))
    blank = _draft()
    blank["overrides"] = ""
    assert isolated_flags.load_flag_context(blank)["values"] == {"billing": False, "ux": True}


@pytest.mark.parametrize("size", [(120, 30), (80, 24), (55, 18)])
def test_editor_apply_returns_minimal_boolean_changes_and_keeps_other_values(source_reader, size):
    async def scenario():
        manager = BuildManagerApp()
        results = []
        async with manager.run_test(size=size) as pilot:
            manager.push_screen(isolated_flags.IsolatedFlagsScreen(_draft()), results.append)
            await pilot.pause()
            screen = manager.screen
            assert screen.query_one("#flag-apply").disabled is False
            assert screen.query_one("#flag-actions").region.right <= size[0]
            assert size[1] - 3 <= screen.query_one("#flag-actions").region.bottom <= size[1] - 1
            row = screen.query_one("#flag-row-billing")
            assert "Build billing settings" in str(row.query_one(".flag-description").content)
            await pilot.click("#flag-state-billing")
            await pilot.click("#flag-apply")
            await pilot.pause()
            assert results == [{"custom_label": "keep"}]

    asyncio.run(scenario())


def test_editor_reset_uses_profile_baseline_and_cancel_returns_none(source_reader):
    async def scenario():
        manager = BuildManagerApp()
        results = []
        async with manager.run_test(size=(100, 28)) as pilot:
            manager.push_screen(isolated_flags.IsolatedFlagsScreen(_draft()), results.append)
            await pilot.pause()
            await pilot.click("#flag-reset")
            await pilot.click("#flag-apply")
            await pilot.pause()
            assert results == [{"custom_label": "keep"}]
            second = []
            manager.push_screen(isolated_flags.IsolatedFlagsScreen(_draft()), second.append)
            await pilot.pause()
            await pilot.click("#flag-cancel")
            await pilot.pause()
            assert second == [None]

    asyncio.run(scenario())


def test_search_filters_existing_rows_without_remounting_duplicates(source_reader):
    async def scenario():
        manager = BuildManagerApp()
        async with manager.run_test(size=(120, 30)) as pilot:
            manager.push_screen(isolated_flags.IsolatedFlagsScreen(_draft()))
            await pilot.pause()
            screen = manager.screen
            search = screen.query_one("#flag-search")
            search.value = "billing"
            await pilot.pause()
            assert screen.query_one("#flag-row-billing").display
            assert not screen.query_one("#flag-row-ux").display
            search.value = "does-not-match"
            await pilot.pause()
            assert screen.query_one("#no-matching-flags").display
            search.value = ""
            await pilot.pause()
            assert not screen.query_one("#no-matching-flags").display
            assert len(screen.query("#flag-state-billing")) == 1

    asyncio.run(scenario())
