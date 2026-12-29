"""Compare two scratch handoffs against synthetic registries, never a live CLI."""

from __future__ import annotations

import fcntl
import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
import time
import uuid
from contextlib import contextmanager
from datetime import date, timedelta
from pathlib import Path

from scripts.build_harness.harness.config import load_cci

from . import _fake_sf
from .adoption import check_scratch_steps
from .auth_pipe import HandoffError, MissingExport, transfer
from .spec import validate_job

FAULTS = ("none", "alias-conflict", "unauthorized-hub", "missing-export", "interrupted",
          "wrong-org", "wrong-hub", "not-scratch", "failed-refresh", "changed-default")
MODES = ("host", "worker")


class Rejected(RuntimeError):
    """Only fixed reason codes may reach a report."""


def _hub_id(alias: str) -> str:
    return "00D" + hashlib.sha256(alias.encode()).hexdigest()[:12]


def _init_registry(root: Path, hub: str | None) -> None:
    root.mkdir(mode=0o700)
    _fake_sf.save(root, {
        "defaults": {"target-org": "unrelated", "target-dev-hub": "unrelated-hub"},
        "aliases": {}, "authorized_hubs": [hub] if hub else [], "deny_refresh": False,
    })


def _cli(root: Path) -> list[str]:
    # No executable switch, PATH lookup, shell, or code from the job checkout.
    return [sys.executable, "-I", str(Path(_fake_sf.__file__).resolve()), str(root)]


def _read_identity(root: Path, alias: str, expected: str, *, browser=False) -> None:
    action = (["org", "open", "--url-only"] if browser else
              ["data", "query", "--query", "SELECT Id FROM Organization"])
    try:
        reply = subprocess.run(
            [*_cli(root), *action, "--target-org", alias, "--json"],
            capture_output=True, timeout=10, cwd=root, env={}, stdin=subprocess.DEVNULL,
        )
        if reply.returncode:
            raise Rejected("browser-failed" if browser else "query-failed")
        payload = json.loads(reply.stdout)
        result = payload["result"]
        if browser:
            valid = result["orgId"] == expected and bool(result["url"])
        else:
            valid = result["records"] == [{"Id": expected}]
        if payload["status"] != 0 or not valid:
            raise Rejected("identity-mismatch")
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError):
        raise Rejected("invalid-cli-reply") from None


@contextmanager
def _registry_lock(root: Path):
    # Lock a stable file: registry.json is atomically replaced by login.
    with (root / "write.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        yield


def _lookup(state: dict, alias: str) -> dict | None:
    return next((value for key, value in state["aliases"].items()
                 if key.casefold() == alias.casefold()), None)


class Trial:
    """One mock creation request, with retries confined to its handoff."""

    def __init__(self, lab: Path, job: dict, cci: dict, mode: str, fault: str = "none"):
        if mode not in MODES or fault not in FAULTS:
            raise ValueError("Unknown rehearsal mode or fault")
        self.mode, self.fault, self.job, self.cci = mode, fault, job, cci
        self.host = lab / "host"
        self.worker = lab / f"worker-{mode}-{job['run_id']}"
        self.hub = _hub_id(job["dev_hub"])
        self.host_alias = f"trial-{mode}-{job['run_id'][-12:]}"
        self.worker_alias = job.get("worker_sf_alias", job["sf_alias"])
        self.source, self.destination = ((self.host, self.worker) if mode == "host"
                                         else (self.worker, self.host))
        self.src_alias, self.dst_alias = ((self.host_alias, self.worker_alias) if mode == "host"
                                          else (self.worker_alias, self.host_alias))
        _init_registry(self.worker, self.hub if mode == "worker" else None)
        self.defaults = _fake_sf.read(self.host)["defaults"]
        self.identity = "00D" + uuid.uuid4().hex[:12]
        self.events = []
        self.started = time.monotonic()
        self.report = {
            "simulation": True, "mode": mode, "fault": fault, "events": self.events,
            "worker_has_hub": mode == "worker", "host_alias": self.host_alias,
            "worker_alias": self.worker_alias, "create_count": 0, "import_count": 0,
            "run_id": job["run_id"], "shape": job["org_shape"], "days": job["days"],
            "hub_id": self.hub, "live_verified": False,
        }

    def _provision(self) -> None:
        with _registry_lock(self.host):
            host = _fake_sf.read(self.host)
            if self.fault == "alias-conflict":
                host["aliases"][self.host_alias.upper()] = {"id": "other"}
                _fake_sf.save(self.host, host)
            reserved = host.setdefault("reserved", [])
            if self.host_alias.casefold() in reserved or _lookup(host, self.host_alias) is not None:
                raise Rejected("alias-conflict")
            creator = host if self.mode == "host" else _fake_sf.read(self.source)
            if self.fault == "unauthorized-hub" or self.hub not in creator["authorized_hubs"]:
                raise Rejected("unauthorized-hub")
            if self.report["create_count"]:
                raise Rejected("duplicate-create")
            # Reserve before releasing the host lock, including during worker-side creation.
            reserved.append(self.host_alias.casefold())
            _fake_sf.save(self.host, host)
            self.events.append("host-provision" if self.mode == "host" else "worker-harness-provision")
            self.report["create_count"] = 1
            creator["aliases"][self.src_alias] = {
                "id": self.identity, "exportable": self.fault != "missing-export", "session": 1,
            }
            _fake_sf.save(self.source, creator)
            self.record = {
                "ScratchOrg": self.identity, "hub": self.hub if self.fault != "wrong-hub" else "other",
                "ExpirationDate": (date.today() + timedelta(days=self.job["days"])).isoformat(),
            }
            self.report.update(org_id=self.identity, expiration=self.record["ExpirationDate"],
                               username=f"{self.identity}@offline.invalid")
            if self.record["hub"] != self.hub or self.record["ScratchOrg"] != self.identity:
                raise Rejected("hub-record-mismatch")
            _read_identity(self.source, self.src_alias, self.identity)
            self.events.append("creator-and-hub-checked")

    def _handoff(self, *, reconcile=False) -> None:
        with _registry_lock(self.destination):
            existing = _lookup(_fake_sf.read(self.destination), self.dst_alias)
            if existing is not None:
                if not reconcile or existing["id"] != self.identity:
                    raise Rejected("alias-conflict")
                self.events.append("reconciled-existing-login")
            else:
                try:
                    transfer(_cli(self.source), _cli(self.destination), self.src_alias, self.dst_alias)
                except MissingExport:
                    raise Rejected("missing-export") from None
                except HandoffError:
                    raise Rejected("handoff-failed") from None
                self.report["import_count"] += 1
                self.events.append("scratch-login-imported")
                if self.fault == "interrupted":
                    # Simulate a lost acknowledgement after the destination persisted login.
                    raise Rejected("interrupted")
                if self.fault == "wrong-org":
                    state = _fake_sf.read(self.destination)
                    state["aliases"][self.dst_alias]["id"] = "other"
                    _fake_sf.save(self.destination, state)
            _read_identity(self.destination, self.dst_alias, self.identity)
            self.events.append("destination-checked")

    def _check_worker(self) -> None:
        _read_identity(self.worker, self.worker_alias, self.identity)
        # Simulate the result of CCI classification separately from CLI login.
        # A real trial must supply CCI's observed scratch value here.
        try:
            tasks = check_scratch_steps(self.cci, self.job["effective_flags"], self.job["org_alias"],
                                        scratch=self.fault != "not-scratch")
        except ValueError:
            raise Rejected("scratch-gate-failed") from None
        self.report["scratch_tasks"] = tasks
        self.events.extend(["cci-scratch-checked", "step-one-eligible"])

    def _check_host(self) -> None:
        _read_identity(self.host, self.host_alias, self.identity)
        _read_identity(self.host, self.host_alias, self.identity, browser=True)
        if _fake_sf.read(self.host)["defaults"] != self.defaults:
            raise Rejected("defaults-changed")

    def run(self) -> dict:
        if "status" in self.report:
            raise ValueError("Trial already finished")
        try:
            self._provision()
            if self.mode == "worker":
                self._check_worker()
            try:
                self._handoff()
            except Rejected as exc:
                if str(exc) != "interrupted":
                    raise
                self.events.append("handoff-interrupted")
                self._handoff(reconcile=True)
            if self.mode == "host":
                self._check_worker()
            with _registry_lock(self.host):
                state = _fake_sf.read(self.host)
                if self.fault == "changed-default":
                    state["defaults"]["target-org"] = self.host_alias
                    _fake_sf.save(self.host, state)
                self._check_host()
                self.events.append("host-checked")
                # Check refresh before any destructive teardown, then again after it.
                for phase in ("before-disposal", "after-disposal"):
                    state = _fake_sf.read(self.host)
                    state["aliases"][self.host_alias]["session"] = 0
                    state["deny_refresh"] = self.fault == "failed-refresh"
                    _fake_sf.save(self.host, state)
                    self._check_host()
                    if _fake_sf.read(self.host)["aliases"][self.host_alias]["session"] != 2:
                        raise Rejected("session-not-renewed")
                    self.events.append("renewed-" + phase)
                    if phase == "before-disposal":
                        shutil.rmtree(self.worker)
                        self.events.append("worker-disposed")
                state = _fake_sf.read(self.host)
                state["reserved"].remove(self.host_alias.casefold())
                _fake_sf.save(self.host, state)
            self.report["status"] = "passed"
        except Rejected as exc:
            self.report.update(status="failed", reason=str(exc))
        self.report["worker_preserved"] = self.worker.exists()
        self.report["elapsed_seconds"] = round(time.monotonic() - self.started, 3)
        return self.report


def rehearse(directory: Path, mode: str = "both", fault: str = "none") -> dict:
    """Use a fresh private fixture for each invocation. Never touch the real host registry."""
    directory = directory.resolve(strict=True)
    job = validate_job(directory)
    cci = load_cci(directory / "source/cumulusci.yml")
    lab = Path(tempfile.mkdtemp(prefix="auth-simulation-", dir=directory))
    hub = _hub_id(job["dev_hub"])
    _init_registry(lab / "host", hub)
    trials = [Trial(lab, job, cci, path, fault).run()
              for path in (MODES if mode == "both" else (mode,))]
    result = {"simulation": True, "directory": lab.name, "trials": trials,
              "status": "passed" if all(t["status"] == "passed" for t in trials) else "failed"}
    (lab / "report.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    return result
