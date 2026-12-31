"""Review frozen jobs with actual source snapshots and no live services."""
import asyncio
from contextlib import ExitStack
import threading

import pytest

from scripts.build_harness.isolated import admission, launcher, spec
from scripts.build_harness.isolated.prune_jobs import discard_draft
from scripts.build_harness.tui.app import BuildManagerApp
from scripts.build_harness.tui.isolated_dashboard import ReviewScreen


@pytest.fixture
def drafts(monkeypatch, tmp_path, checkout):
    monkeypatch.setenv("HOME", str(tmp_path.resolve()))
    monkeypatch.setattr(launcher.live.Docker, "review_defaults", lambda *_: ("test", "offline"))
    return [dict(source=checkout, scenario_id="small", dev_hub="test-hub")]


@pytest.mark.parametrize("outcome", ["back", "check_failed", "partial", "unconfirmed"])
def test_review_only_discards_unsubmitted_jobs(monkeypatch, drafts, outcome):
    checking, release = threading.Event(), threading.Event()
    root = launcher.jobs_root()
    other = spec.prepare_job(jobs_dir=root, **drafts[0])
    if outcome == "partial":
        drafts.append(dict(drafts[0], scenario_id="unknown"))

    def check(paths, **settings):
        assert settings["action"] == "check"
        checking.set()
        assert release.wait(5)
        if outcome == "check_failed":
            raise ValueError("No capacity")
        return [{"status": "ready"} for path in paths]

    def submit(paths, **settings):
        raise RuntimeError("Unconfirmed")

    monkeypatch.setattr(launcher.live, "coordinate", check)
    monkeypatch.setattr(launcher, "submit", submit)

    async def exercise():
        app = BuildManagerApp()
        async with app.run_test(size=(120, 32)) as pilot:
            screen = ReviewScreen(drafts, context="test", image="test", workers=1, verification=None)
            await app.push_screen(screen)
            back = screen.query_one("#review-back")
            create = screen.query_one("#create-jobs")
            if outcome != "partial":
                try:
                    assert await asyncio.to_thread(checking.wait, 5)
                    assert back.disabled and create.disabled
                    assert len(list(root.glob("run-*"))) == 2
                finally:
                    release.set()
            await app.workers.wait_for_complete()
            assert not back.disabled
            if outcome in ("partial", "check_failed"):
                assert create.disabled and list(root.glob("run-*")) == [other]
            elif outcome == "unconfirmed":
                await pilot.click("#create-jobs")
                assert "Unconfirmed" in str(screen.query_one("#review-header").content)
            back.focus()
            await pilot.press("enter")
            await pilot.pause()
            assert app.screen is not screen

    asyncio.run(exercise())
    assert other.is_dir()
    assert len(list(root.glob("run-*"))) == (2 if outcome == "unconfirmed" else 1)


def test_draft_discard_respects_locks_claims_and_edits(drafts):
    directory = spec.prepare_job(jobs_dir=launcher.jobs_root(), **drafts[0])
    job = spec.validate_job(directory)
    original, digest = directory.lstat(), launcher.digest(directory)
    base = directory.parent.parent
    claim = dict(owner="owner", context="vm", hub_id="hub")
    with ExitStack() as stack:
        launcher.live._lock(stack, directory / "job.json", "rb")
        assert not discard_draft(directory, original, digest)
    admission.reserve(base, directory, job, claim)
    assert not discard_draft(directory, original, digest)
    admission.release(base, job, claim)
    assert not discard_draft(directory, base.lstat(), digest)
    assert not discard_draft(directory, original, "wrong digest")
    flag = directory / "source" / "late.txt"
    flag.write_text("edited after review")
    assert not discard_draft(directory, original, digest)
    flag.unlink()
    (directory / "submission.json").write_text('{"status": "submitted"}')
    assert not discard_draft(directory, original, digest)
    assert directory.is_dir()
