"""Isolated Build Manager wizard defaults and input validation."""

from __future__ import annotations

import pytest

from scripts.build_harness.tui import hubs, isolated_wizard


@pytest.fixture(autouse=True)
def _offline_cli(monkeypatch):
    monkeypatch.setattr(hubs, "_sf_rows", lambda *args: [])


def test_shared_verification_picker_and_custom_checks(monkeypatch):
    import asyncio
    from scripts.build_harness.tui import isolated_dashboard
    from scripts.build_harness.tui.app import BuildManagerApp

    monkeypatch.setattr(hubs, "default_hub", lambda: "test-hub")
    monkeypatch.setattr(isolated_wizard, "load_profiles", lambda *_: ["ent-default"])
    monkeypatch.setattr(isolated_dashboard.Docker, "review_defaults", lambda *_: ("vm", "image"))
    reviewed = []

    def review(drafts, options, cleanup):
        reviewed.append((len(drafts), options["verification"]))
        return [], [], "Offline"

    monkeypatch.setattr(isolated_dashboard, "prepare_review", review)
    profiles = isolated_wizard.verification.profiles()

    async def scenario():
        manager = BuildManagerApp()
        async with manager.run_test(size=(80, 24)) as pilot:
            await pilot.click("#isolated-runner")
            await pilot.pause()
            screen = manager.screen
            toggle = screen.query_one("#verify")
            picker = screen.query_one("#verify-profile")
            checks = screen.query_one("#verify-checks")
            assert not toggle.value and picker.disabled and not checks.display
            assert "always run" in str(screen.query_one("#verify-help").content)
            toggle.focus()
            await pilot.press("space", "tab")
            await pilot.pause()
            assert manager.focused is picker and picker.value == "enhanced"
            assert not picker.disabled and screen._verification_plan() == profiles["enhanced"]
            assert picker.region.right <= 80 and picker.region.bottom <= screen.query_one("#isolated-actions").region.y
            picker.value = "comprehensive"
            await pilot.pause()
            assert screen._verification_plan() == profiles["comprehensive"]
            picker.value = "portals"
            await pilot.click("#duplicate-button")
            await pilot.press("ctrl+r")
            await pilot.pause()
            assert reviewed == [(2, profiles["portals"])]
            assert "PRM portal" in str(manager.screen.query_one("#review-details").content)
            await pilot.click("#review-back")
            picker.value = "custom"
            await pilot.pause()
            assert checks.display
            await pilot.press("ctrl+r")
            await pilot.pause()
            assert manager.screen is screen and len(reviewed) == 1
            assert "one or more" in str(screen.query_one("#isolated-error").content)
            await pilot.press("space", "ctrl+r")
            await pilot.pause()
            assert reviewed[-1] == (2, {"profile": "custom", "checks": ["estimated_tax"]})
            await pilot.click("#review-back")
            toggle.value = False
            await pilot.pause()
            assert picker.disabled and not checks.display
            await pilot.press("ctrl+r")
            await pilot.pause()
            assert reviewed[-1] == (2, None)

    asyncio.run(scenario())


def test_invalid_verification_configuration_only_blocks_opt_in(monkeypatch, tmp_path):
    import asyncio
    from scripts.build_harness.tui.app import BuildManagerApp

    monkeypatch.setattr(isolated_wizard.verification, "PROFILES", tmp_path / "missing.yml")
    monkeypatch.setattr(hubs, "default_hub", lambda: "test-hub")

    async def scenario():
        manager = BuildManagerApp()
        async with manager.run_test(size=(80, 24)) as pilot:
            await pilot.click("#isolated-runner")
            await pilot.pause()
            screen = manager.screen
            assert screen._verification_plan() is None
            screen.query_one("#verify").value = True
            await pilot.pause()
            await pilot.press("ctrl+r")
            await pilot.pause()
            assert manager.screen is screen
            assert screen.query_one("#verify-profile").disabled
            assert "verification-profiles.yml" in str(screen.query_one("#isolated-error").content)

    asyncio.run(scenario())


def test_hubs_use_default_and_only_authenticated_hub_labels(monkeypatch):
    def rows(*args):
        if args[0] == "config":
            return [{"name": "target-dev-hub", "value": "first"}]
        return [{"isDevHub": True, "alias": "first", "accessToken": "private", "isExpired": "unknown"},
                {"isDevHub": True, "alias": "first"},
                {"isDevHub": False, "alias": "scratch"},
                {"isDevHub": True, "alias": "expired", "isExpired": True},
                {"isDevHub": True, "username": "other@example.test", "isExpired": "unknown"}]
    monkeypatch.setattr(hubs, "_sf_rows", rows)
    assert hubs.default_hub() == "first"
    assert hubs.authorized_hubs() == ["first", "other@example.test"]


def test_hub_picker_defaults_to_cli_and_allows_manual_input(monkeypatch):
    import asyncio
    from scripts.build_harness.tui.app import BuildManagerApp
    from textual.widgets import Input, Select
    monkeypatch.setattr(hubs, "default_hub", lambda: "default-hub")
    monkeypatch.setattr(hubs, "authorized_hubs", lambda: ["default-hub", "other-hub"])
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
    assert draft.pop("host_alias").startswith("iso-")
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


@pytest.mark.parametrize("size", [(190, 55), (155, 21), (100, 30), (80, 24), (60, 18)])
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
            actions = screen.query_one("#isolated-actions").region
            assert size[1] - 3 <= actions.bottom <= size[1] - 1
            assert jobs.right <= editor.x if size[0] >= 94 else jobs.bottom <= editor.y
            assert await pilot.click("#review-button")
            await pilot.pause()
            assert "Dev Hub" in str(screen.query_one("#isolated-error", Static).content)
            assert screen.query_one("#isolated-actions").region == actions
            assert manager.focused.id == "hub-input"
            screen.query_one("#hub-input", Input).value = "first"
            screen.query_one("#days-input", Input).value = "0"
            assert await pilot.click("#review-button")
            await pilot.pause()
            assert "days" in str(screen.query_one("#isolated-error", Static).content)
            assert manager.focused.id == "days-input"
            field = screen.query_one("#days-input")
            assert field.region.y >= editor.y and field.region.bottom <= screen.query_one("#review-button").region.y
            assert await pilot.click("#days-input", offset=(1, 0))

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
            await pilot.click("#next-button")
            await pilot.pause()
            assert isinstance(manager.screen, app.AliasDaysScreen)
            manager.start_new_build_flow()
            await pilot.pause()
            assert isinstance(manager.screen, app.OrgSelectionScreen)
            assert await pilot.click("#back-button")
            await pilot.pause()
            assert isinstance(manager.screen, app.RunnerChoiceScreen)
            assert await pilot.click("#isolated-runner")
            await pilot.pause()
            assert isinstance(manager.screen, isolated_wizard.IsolatedWizardScreen)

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

    monkeypatch.setattr(isolated_dashboard, "prepare_review", lambda drafts, options, cleanup: ([], [], "Offline"))
    monkeypatch.setattr(isolated_dashboard.Docker, "review_defaults", lambda context, image: (context, image))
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
                "Dev Hub *", "Build profile *", "Days *",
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
            await manager.workers.wait_for_complete()
            assert isinstance(manager.screen, isolated_dashboard.ReviewScreen)
            assert not manager.screen.query_one("#create-jobs").disabled
            assert manager.screen.options["workers"] == expected
            assert len(manager.screen.drafts) == count
            assert len({row["host_alias"] for row in manager.screen.drafts}) == count
            assert all("exclude_file" not in job for job in manager.screen.drafts)

    asyncio.run(scenario())


def test_automatic_docker_is_pinned_in_review_and_can_be_overridden(monkeypatch):
    import asyncio
    from scripts.build_harness.tui import isolated_dashboard
    from scripts.build_harness.tui.app import BuildManagerApp

    image_id = "sha256:" + "a" * 64
    checked = []
    monkeypatch.setattr(hubs, "default_hub", lambda: "test-hub")
    monkeypatch.setattr(isolated_wizard, "load_profiles", lambda *_: ["ent-default"])
    monkeypatch.setattr(isolated_dashboard.Docker, "review_defaults",
                        lambda context, image: (context or "auto-vm", image or image_id))
    monkeypatch.setattr(isolated_dashboard, "prepare_review",
                        lambda drafts, options, cleanup: (checked.append(options) or ([], [], "Offline")))

    async def scenario():
        manager = BuildManagerApp()
        async with manager.run_test(size=(155, 21)) as pilot:
            await pilot.click("#isolated-runner")
            await pilot.pause()
            screen = manager.screen
            options = screen.query_one("#docker-options")
            assert options.collapsed
            await pilot.click("#review-button")
            await pilot.pause()
            assert checked[0]["context"] == "auto-vm" and checked[0]["image"] == image_id
            assert image_id in str(manager.screen.query_one("#review-header").content)
            await pilot.click("#review-back")
            await pilot.pause()
            options.collapsed = False
            screen.query_one("#context-input").value = "other-vm"
            await pilot.click("#review-button")
            await pilot.pause()
            assert checked[1]["context"] == "other-vm" and checked[1]["image"] == image_id

    asyncio.run(scenario())


def test_alias_is_per_job_and_duplicate_names_block_review():
    import asyncio
    from scripts.build_harness.tui.app import BuildManagerApp

    async def scenario():
        manager = BuildManagerApp()
        async with manager.run_test(size=(155, 21)) as pilot:
            await pilot.click("#isolated-runner")
            await pilot.pause()
            screen = manager.screen
            alias = screen.query_one("#alias-input")
            assert alias.value.startswith("iso-")
            alias.value = "portal-test"
            screen.query_one("#hub-input").value = "test-hub"
            await pilot.click("#duplicate-button")
            await pilot.pause()
            assert alias.value.startswith("iso-")
            alias.value = "Portal-Test"
            await pilot.click("#review-button")
            await pilot.pause()
            assert "different org alias" in str(screen.query_one("#isolated-error").content)
            assert manager.focused.id == "alias-input"
            assert screen.drafts[0]["host_alias"] == "portal-test"

    asyncio.run(scenario())


def test_flag_editor_keeps_changes_local_to_selected_job(monkeypatch):
    import asyncio
    import json
    from scripts.build_harness.tui.app import BuildManagerApp

    def read(source, ref, local, filename):
        if filename == "cumulusci.yml":
            return b"project:\n  custom:\n    billing_portal_deploy: true  # Deploy the bundle\n"
        return b'{"scenarios":[{"scenario_id":"ent-default"}]}'

    monkeypatch.setattr("scripts.build_harness.tui.flag_editor.read_source_file", read)

    async def scenario():
        manager = BuildManagerApp()
        async with manager.run_test(size=(155, 21)) as pilot:
            await pilot.click("#isolated-runner")
            await pilot.pause()
            screen = manager.screen
            for initial in ("ON", "OFF"):
                screen.query_one("#edit-flags").scroll_visible(animate=False)
                await pilot.pause()
                edit = screen.query_one("#edit-flags")
                assert edit.region.height == 3
                assert edit.region.bottom <= screen.query_one("#isolated-actions").region.y
                assert await pilot.click("#edit-flags")
                await pilot.pause()
                manager.screen.query_one("#flag-search").value = "billing"
                await pilot.pause()
                button = manager.screen.query_one("#flag-state-billing_portal_deploy")
                assert initial in str(button.label)
                assert await pilot.click(button)
                await pilot.pause()
                assert await pilot.click("#flag-apply")
                await pilot.pause()
                if initial == "ON":
                    assert await pilot.click("#duplicate-button")
                    await pilot.pause()
            field = screen.query_one("#overrides-input")
            assert json.loads(field.value) == {}
            await pilot.click("#isolated-jobs", offset=(2, 0))
            await pilot.pause()
            assert json.loads(field.value) == {"billing_portal_deploy": False}

    asyncio.run(scenario())


@pytest.mark.parametrize("removed", ["picker", "SelectOverlay", "SelectCurrent"])
def test_late_profile_result_after_picker_removal_is_ignored(monkeypatch, removed):
    import asyncio
    from scripts.build_harness.tui.app import BuildManagerApp

    async def scenario():
        manager = BuildManagerApp()
        async with manager.run_test(size=(100, 30)) as pilot:
            await pilot.click("#isolated-runner")
            await pilot.pause()
            screen = manager.screen
            screen._profile_timer.stop()
            screen._profile_generation += 1
            picker = screen.query_one("#profile-list")

            async def finish_after_removal(*args):
                target = picker if removed == "picker" else picker.query_one(removed)
                await target.remove()
                return ["late-profile"]

            with monkeypatch.context() as patch:
                patch.setattr(isolated_wizard.asyncio, "to_thread", finish_after_removal)
                await screen._load_profiles(screen._profile_generation)
            assert picker.is_attached == (removed != "picker")
            assert ["late-profile"] not in screen._profiles_by_source.values()

    asyncio.run(scenario())
