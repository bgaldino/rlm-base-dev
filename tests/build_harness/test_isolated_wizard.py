"""Isolated Build Manager wizard defaults and input validation."""

from __future__ import annotations

import pytest

from scripts.build_harness.tui import isolated_wizard


@pytest.fixture(autouse=True)
def _offline_cli(monkeypatch):
    monkeypatch.setattr(isolated_wizard, "_sf_rows", lambda *args: [])


def test_hubs_use_default_and_only_authenticated_hub_labels(monkeypatch):
    def rows(*args):
        if args[0] == "config":
            return [{"name": "target-dev-hub", "value": "first"}]
        return [{"isDevHub": True, "alias": "first", "accessToken": "private", "isExpired": "unknown"},
                {"isDevHub": True, "alias": "first"},
                {"isDevHub": False, "alias": "scratch"},
                {"isDevHub": True, "alias": "expired", "isExpired": True},
                {"isDevHub": True, "username": "other@example.test", "isExpired": "unknown"}]
    monkeypatch.setattr(isolated_wizard, "_sf_rows", rows)
    assert isolated_wizard.default_hub() == "first"
    assert isolated_wizard.authorized_hubs() == ["first", "other@example.test"]


def test_hub_picker_defaults_to_cli_and_allows_manual_input(monkeypatch):
    import asyncio
    from scripts.build_harness.tui.app import BuildManagerApp
    from textual.widgets import Input, Select
    monkeypatch.setattr(isolated_wizard, "default_hub", lambda: "default-hub")
    monkeypatch.setattr(isolated_wizard, "authorized_hubs", lambda: ["default-hub", "other-hub"])
    async def scenario():
        manager = BuildManagerApp()
        async with manager.run_test(size=(155, 21)) as pilot:
            await pilot.click("#isolated-runner")
            await pilot.pause()
            screen = manager.screen
            field = screen.query_one("#hub-input", Input)
            assert field.value == "default-hub"
            picker = screen.query_one("#hub-list", Select)
            picker.value = "other-hub"
            await pilot.pause()
            assert field.value == "other-hub"
            field.value = "manual"
            await pilot.pause()
            assert field.value == "manual"
    asyncio.run(scenario())


def test_isolated_draft_is_one_job_on_current_checkout_with_seven_days(monkeypatch, tmp_path) -> None:
    monkeypatch.setattr(isolated_wizard, "REPO_ROOT", tmp_path)
    draft = isolated_wizard.new_draft()
    assert draft == {
        "source": str(tmp_path), "ref": None, "include_local": False,
        "scenario_id": "ent-default", "dev_hub": "", "days": 7,
        "shape": None, "overrides": {}, "stop_after_step": None,
    }


@pytest.mark.parametrize("raw, expected", [
    ("{}", {}), ('{"feature_x": true}', {"feature_x": True}),
    ('{"days": 14, "name": "sample"}', {"days": 14, "name": "sample"}),
])
def test_overrides_accepts_json_objects_of_scalar_values(raw, expected) -> None:
    assert isolated_wizard.parse_overrides(raw) == expected


@pytest.mark.parametrize("raw", ["[]", '"x"', "null", "{bad", '{"nested": {"x": 1}}'])
def test_overrides_rejects_non_objects_and_nested_values(raw) -> None:
    with pytest.raises((ValueError, TypeError)):
        isolated_wizard.parse_overrides(raw)


@pytest.mark.parametrize("size", [(155, 21), (100, 30), (80, 24), (60, 18)])
def test_isolated_screen_keeps_controls_inside_terminal(size, monkeypatch) -> None:
    from scripts.build_harness.tui.app import BuildManagerApp
    from textual.widgets import Input, Static

    async def scenario() -> None:
        manager = BuildManagerApp()
        async with manager.run_test(size=size) as pilot:
            await pilot.click("#isolated-runner")
            await pilot.pause()
            screen = manager.screen
            for selector in ("#isolated-jobs", "#isolated-fields", "#review-button", "#recent-button"):
                region = screen.query_one(selector).region
                assert region.width > 0 and region.height > 0
                assert region.x >= 0 and region.y >= 0
                assert region.right <= size[0] and region.bottom <= size[1], selector
            jobs = screen.query_one("#isolated-jobs").region
            editor = screen.query_one("#isolated-fields").region
            assert jobs.right <= editor.x if size[0] >= 94 else jobs.bottom <= editor.y
            assert await pilot.click("#review-button")
            await pilot.pause()
            assert "Dev Hub" in str(screen.query_one("#isolated-error", Static).content)
            assert manager.focused.id == "hub-input"
            screen.query_one("#hub-input", Input).value = "first"
            screen.query_one("#context-input", Input).value = "selected"
            assert await pilot.click("#review-button")
            await pilot.pause()
            assert "image" in str(screen.query_one("#isolated-error", Static).content)
            assert manager.focused.id == "image-input"
            field = screen.query_one("#image-input")
            assert field.region.y >= editor.y and field.region.bottom <= screen.query_one("#review-button").region.y
            assert await pilot.click("#image-input", offset=(1, 0))

    import asyncio
    asyncio.run(scenario())


def test_selecting_job_preserves_unsaved_settings_across_resize():
    from scripts.build_harness.tui.app import BuildManagerApp
    from textual.widgets import Input

    async def scenario():
        manager = BuildManagerApp()
        async with manager.run_test(size=(155, 21)) as pilot:
            await pilot.click("#isolated-runner")
            await pilot.pause()
            screen = manager.screen
            hub = screen.query_one("#hub-input", Input)
            hub.value = "original"
            assert screen.query_one("#job-tools").display and not screen.query_one("#parallel-options").display
            await pilot.pause()
            assert await pilot.click("#duplicate-button")
            await pilot.pause()
            assert hub.value == "original"
            hub.value = "second"
            await pilot.click("#isolated-jobs", offset=(2, 0))
            await pilot.pause()
            assert screen.selected == 0 and hub.value == "original"
            await pilot.resize_terminal(80, 24)
            await pilot.pause()
            await pilot.click("#isolated-jobs", offset=(2, 1))
            await pilot.pause()
            assert screen.selected == 1 and hub.value == "second"

    import asyncio
    asyncio.run(scenario())


def test_app_start_does_not_parse_local_yaml(monkeypatch) -> None:
    from scripts.build_harness.tui import app

    async def scenario() -> None:
        manager = app.BuildManagerApp()
        async with manager.run_test(size=(80, 24)) as pilot:
            assert isinstance(manager.screen, app.RunnerChoiceScreen)
            await pilot.click("#local-runner")
            await pilot.pause()
            assert isinstance(manager.screen, app.RunnerChoiceScreen)

    monkeypatch.setattr(app, "load_tui_config", lambda: (_ for _ in ()).throw(ValueError("bad local yaml")))
    import asyncio
    asyncio.run(scenario())


def test_local_runner_loads_configuration_after_selection(monkeypatch) -> None:
    import asyncio
    from scripts.build_harness.tui import app
    from scripts.build_harness.tui.state import OrgShape

    async def scenario() -> None:
        manager = app.BuildManagerApp()
        async with manager.run_test(size=(100, 30)) as pilot:
            await pilot.click("#local-runner")
            await pilot.pause()
            assert isinstance(manager.screen, app.OrgSelectionScreen)
            assert manager.org_shapes == [OrgShape(name="ent", config_file="ent.json", days=7)]

    monkeypatch.setattr(app, "load_tui_config", lambda: (
        [OrgShape(name="ent", config_file="ent.json", days=7)], {}, {}, [], {}
    ))
    asyncio.run(scenario())


@pytest.mark.parametrize("count,limit,expected", [(1, "", 1), (2, "", 2), (5, "", 4), (3, "1", 1)])
def test_required_fields_and_automatic_worker_count(monkeypatch, count, limit, expected):
    import asyncio
    from textual.widgets import Label
    from scripts.build_harness.tui import isolated_dashboard
    from scripts.build_harness.tui.app import BuildManagerApp

    monkeypatch.setattr(isolated_dashboard, "prepare_review", lambda drafts, options: ([], [], "Offline"))
    monkeypatch.setattr(isolated_wizard, "load_profiles", lambda *_: ["ent-default"])

    async def scenario():
        manager = BuildManagerApp()
        async with manager.run_test(size=(155, 21)) as pilot:
            await pilot.click("#isolated-runner")
            await pilot.pause()
            screen = manager.screen
            assert not screen.query("#exclude-input")
            assert "* Required" in str(screen.query_one("#settings-title").content)
            labels = [str(label.content) for label in screen.query(Label)]
            assert [name for name in labels if name.endswith(" *")] == [
                "Dev Hub *", "Build profile *", "Days *", "Docker context *", "Image ID *",
            ]
            toggle = screen.query_one("#include-local")
            assert "OFF" in toggle.render().plain
            await pilot.click("#include-local")
            await pilot.pause()
            assert "ON" in toggle.render().plain
            screen.query_one("#hub-input").value = "test-hub"
            screen.query_one("#context-input").value = "desktop"
            screen.query_one("#image-input").value = "sha256:test"
            for _ in range(count - 1):
                await pilot.click("#duplicate-button")
                await pilot.pause(0.35)
            workers = screen.query_one("#workers-input")
            assert workers.placeholder == f"Auto ({min(count, 4)})"
            workers.value = limit
            await pilot.click("#review-button")
            await pilot.pause()
            assert isinstance(manager.screen, isolated_dashboard.ReviewScreen)
            assert manager.screen.options["workers"] == expected
            assert len(manager.screen.drafts) == count
            assert all("exclude_file" not in job for job in manager.screen.drafts)

    asyncio.run(scenario())
