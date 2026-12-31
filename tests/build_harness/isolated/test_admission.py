"""Reservations bridge the documented limits lag using server time only."""

from datetime import datetime, timedelta, timezone
from concurrent.futures import ThreadPoolExecutor
import json
import threading
from types import SimpleNamespace

import pytest

from scripts.build_harness.isolated import admission
from scripts.build_harness.isolated.fsutil import atomic_write_json


NOW = datetime(2026, 12, 29, 12, tzinfo=timezone.utc)


@pytest.fixture
def ledger(tmp_path):
    with admission.registry_lock(tmp_path):
        yield tmp_path


def claim(base, *, number=1, confirmed=True, **changes):
    directory = base / f"run-{number:032x}"
    directory.mkdir()
    (directory / "job.json").write_text("{}")
    state = dict(owner=f"owner-{number}", hub_id="hub", host_verified=confirmed,
                 signup_started_at=NOW.isoformat(), **changes)
    admission.reserve(base, directory, dict(run_id=directory.name, sf_alias=f"scratch-{number}"), state)
    atomic_write_json(directory / "live.json", state)
    return directory, state


def limits(*, after=0, active=2, daily=3):
    return {"chosen": dict(hub_id="hub", active=active, daily=daily,
                           observed_at=(NOW + timedelta(seconds=after)).isoformat())}


def stored(base, directory):
    return json.loads((base / "pending-signups" / (directory.name + ".json")).read_text())


def test_confirmed_reservation_waits_for_full_propagation_and_timestamp_rounding(ledger):
    directory, _ = claim(ledger)
    assert admission.pending_hubs(ledger, limits())["hub"] == 1
    deadline = stored(ledger, directory)["limits_safe_after"]
    assert datetime.fromisoformat(deadline) == NOW + timedelta(seconds=301)
    assert admission.pending_hubs(ledger, limits(after=200))["hub"] == 1
    assert stored(ledger, directory)["limits_safe_after"] == deadline
    assert admission.pending_hubs(ledger, limits(after=300))["hub"] == 1
    assert not admission.pending_hubs(ledger, limits(after=301))
    assert admission.reservation(ledger, directory) is None


def test_unrelated_counter_changes_do_not_settle_a_reservation_early(ledger):
    claim(ledger, disposed_at=NOW.isoformat())
    for after, active, daily in [(0, 2, 3), (20, 1, 2), (40, 0, 0), (60, 20, 30)]:
        assert admission.pending_hubs(ledger, limits(after=after, active=active, daily=daily))["hub"] == 1


def test_replenished_unchanged_counters_do_not_keep_an_old_confirmed_claim_forever(ledger):
    claim(ledger, capacity_at_admission=dict(active=2, daily=3), reserved_before=100)
    assert admission.pending_hubs(ledger, limits())["hub"] == 1
    assert not admission.pending_hubs(ledger, limits(after=25 * 3600))


@pytest.mark.parametrize("confirmation", [False, None, 1])
def test_unknown_signup_never_ages_out_even_with_a_past_deadline(ledger, confirmation):
    directory, _ = claim(ledger, confirmed=confirmation)
    path = ledger / "pending-signups" / (directory.name + ".json")
    row = stored(ledger, directory)
    row["limits_safe_after"] = (NOW - timedelta(days=30)).isoformat()
    atomic_write_json(path, row)
    assert admission.pending_hubs(ledger, limits(after=90 * 86400))["hub"] == 1
    assert path.exists()


def test_confirmation_during_a_limits_read_requires_a_later_observation(ledger):
    directory, state = claim(ledger, confirmed=False)
    claims = admission.snapshot_claims(ledger)
    atomic_write_json(directory / "live.json", {**state, "host_verified": True})
    assert admission.pending_hubs(ledger, limits(), claims=claims)["hub"] == 1
    assert "limits_safe_after" not in stored(ledger, directory)
    assert admission.pending_hubs(ledger, limits(after=10))["hub"] == 1
    assert datetime.fromisoformat(stored(ledger, directory)["limits_safe_after"]) == NOW + timedelta(seconds=311)


def test_confirmed_legacy_claim_anchors_once_when_first_observed(ledger):
    directory, _ = claim(ledger, signup_completed_at="2000-01-01T00:00:00Z")
    assert admission.pending_hubs(ledger, limits())["hub"] == 1
    deadline = stored(ledger, directory)["limits_safe_after"]
    assert admission.pending_hubs(ledger, limits(after=-3600))["hub"] == 1
    assert stored(ledger, directory)["limits_safe_after"] == deadline
    assert not admission.pending_hubs(ledger, limits(after=301))


def test_each_signup_has_its_own_confirmation_bound(ledger):
    first, _ = claim(ledger)
    second, state = claim(ledger, number=2, confirmed=False)
    assert admission.pending_hubs(ledger, limits())["hub"] == 2
    atomic_write_json(second / "live.json", {**state, "host_verified": True})
    assert admission.pending_hubs(ledger, limits(after=100))["hub"] == 2
    assert admission.pending_hubs(ledger, limits(after=301))["hub"] == 1
    assert admission.reservation(ledger, first) is None
    assert not admission.pending_hubs(ledger, limits(after=401))


@pytest.mark.parametrize("deadline", ["invalid", "2026-12-29T00:00:00"])
def test_corrupt_or_naive_deadline_cannot_release_a_claim(ledger, deadline):
    directory, _ = claim(ledger)
    path = ledger / "pending-signups" / (directory.name + ".json")
    row = stored(ledger, directory)
    row["limits_safe_after"] = deadline
    atomic_write_json(path, row)
    with pytest.raises(ValueError):
        admission.pending_hubs(ledger, limits(after=86400))
    assert path.exists()


def test_failed_deadline_write_keeps_original_claim(ledger, monkeypatch):
    directory, _ = claim(ledger)
    original = stored(ledger, directory)

    def disk_full(*args, **kwargs):
        raise OSError("disk full")

    with monkeypatch.context() as patch:
        patch.setattr(admission, "atomic_write_json", disk_full)
        with pytest.raises(OSError):
            admission.pending_hubs(ledger, limits())
    assert stored(ledger, directory) == original
    assert admission.pending_hubs(ledger, limits(after=30))["hub"] == 1
    assert datetime.fromisoformat(stored(ledger, directory)["limits_safe_after"]) == NOW + timedelta(seconds=331)


def test_hub_without_a_fresh_response_cannot_age_out_its_claim(ledger):
    directory, _ = claim(ledger)
    assert admission.pending_hubs(ledger, {})["hub"] == 1
    assert "limits_safe_after" not in stored(ledger, directory)


def test_proven_no_creation_releases_without_hub_access(ledger):
    directory, _ = claim(ledger, no_creation=True)
    assert not admission.pending_hubs(ledger, {})
    assert admission.reservation(ledger, directory) is None


@pytest.fixture
def doctor_services(monkeypatch):
    from scripts.build_harness.isolated import live, live_auth, live_docker

    class Docker:
        @staticmethod
        def review_defaults(context, image):
            return context, image

        def __init__(self, context):
            pass

        def image(self, image):
            return image

        def capacity(self):
            return 4, 10000

        def occupied(self):
            return 0

    response = limits()["chosen"]
    monkeypatch.setattr(live, "host_sf", lambda: ["offline"])
    monkeypatch.setattr(live_auth.Salesforce, "preflight", lambda *args: dict(response))
    monkeypatch.setattr(live_docker, "Docker", Docker)
    return response


def test_setup_check_refreshes_completed_reservations_without_another_job(tmp_path, monkeypatch, doctor_services):
    from scripts.build_harness.isolated import launcher

    monkeypatch.setenv("HOME", str(tmp_path))
    base = tmp_path / ".rlm-builds"
    base.mkdir()
    with admission.registry_lock(base):
        directory, _ = claim(base, disposed_at=NOW.isoformat())
    artifacts = {path.name: path.read_bytes() for path in directory.iterdir()}
    first = launcher.doctor("local", "image", "chosen")
    assert (first["active_remaining"], first["daily_remaining"]) == (1, 2)
    assert admission.reservation(base, directory) is not None
    doctor_services["observed_at"] = (NOW + timedelta(seconds=301)).isoformat()
    second = launcher.doctor("local", "image", "chosen")
    assert (second["active_remaining"], second["daily_remaining"]) == (2, 3)
    assert admission.reservation(base, directory) is None
    assert {path.name: path.read_bytes() for path in directory.iterdir()} == artifacts


def test_setup_check_never_releases_unknown_signup(tmp_path, monkeypatch, doctor_services):
    from scripts.build_harness.isolated import launcher

    monkeypatch.setenv("HOME", str(tmp_path))
    base = tmp_path / ".rlm-builds"
    base.mkdir()
    with admission.registry_lock(base):
        directory, _ = claim(base, confirmed=False)
    doctor_services["observed_at"] = (NOW + timedelta(days=30)).isoformat()
    result = launcher.doctor("local", "image", "chosen")
    assert result["active_remaining"] == 1
    assert "limits_safe_after" not in stored(base, directory)


def test_setup_check_without_reservations_does_not_create_local_state(tmp_path, monkeypatch, doctor_services):
    from scripts.build_harness.isolated import launcher

    monkeypatch.setenv("HOME", str(tmp_path))
    base = tmp_path / ".rlm-builds"
    base.mkdir()
    assert launcher.doctor("local", "image", "chosen")["active_remaining"] == 2
    assert list(base.iterdir()) == []


def test_stopped_coordinator_does_not_start_optional_quota_reads(tmp_path, monkeypatch):
    from scripts.build_harness.isolated import live

    with admission.registry_lock(tmp_path):
        directory, state = claim(tmp_path)
    stop = threading.Event()
    stop.set()
    calls = []

    def probe(self, hub):
        calls.append(hub)
        return limits()["chosen"]

    monkeypatch.setattr(live.Salesforce, "preflight", probe)
    build = SimpleNamespace(directory=directory, state=state, stop=stop, host=["offline"],
                            job={"dev_hub": "chosen"}, emit=lambda line: None)
    before = stored(tmp_path, directory)
    live._settle_build_claim(build, tmp_path)
    assert calls == []
    assert stored(tmp_path, directory) == before


@pytest.mark.parametrize("stopped", [False, True])
def test_optional_settlement_does_not_wait_for_another_coordinators_lock(tmp_path, monkeypatch, stopped):
    from scripts.build_harness.isolated import live

    stop = threading.Event()
    if stopped:
        stop.set()
    calls, warnings = [], []

    def probe(self, hub):
        calls.append(hub)
        return limits()["chosen"]

    monkeypatch.setattr(live.Salesforce, "preflight", probe)
    with ThreadPoolExecutor() as pool:
        with admission.registry_lock(tmp_path):
            directory, state = claim(tmp_path)
            before = stored(tmp_path, directory)
            build = SimpleNamespace(directory=directory, state=state, stop=stop, host=["offline"],
                                    job={"dev_hub": "chosen"}, emit=warnings.append)
            attempt = pool.submit(live._settle_build_claim, build, tmp_path)
            attempt.result(timeout=2)
    assert calls == warnings == []
    assert stored(tmp_path, directory) == before
