"""Optional RLM acceptance probes. Derive expectations before launching the worker."""
from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path

import yaml

from . import live_auth, verification
from .fsutil import atomic_write_json, builds_base
from .check import Context
from .sf_cli import run_cli
from .live_auth import SalesforceError, _one_org, _run

_VERIFY = Path(__file__).resolve().parents[2] / "verify_org_state.py"


def _expectations(job, selection=None):
    flags = job["effective_flags"]

    if selection is None:
        # Preserve the v1 format for jobs started before named profiles.
        keys = verification.LEGACY
    else:
        verification.require_flags(selection, flags)
        keys = selection["checks"]
    features, checks = {}, []
    for key in keys:
        check = verification.CHECKS[key]
        spec = check.expect({name: flags.get(name) for name in check.flags})
        features[key] = spec
        if check.records:
            checks.extend(check.records(spec))
    expected = dict(version=1, effective_flags=flags, features=features,
                    records=dict(label="feature-grants", checks=checks))
    if selection is not None:
        expected.update(version=2, verification=selection)
    return expected


def _write(path, value):
    if path.resolve() != path:
        raise ValueError("Unsafe feature receipt path")
    atomic_write_json(path, value)


def stage_features(directory, job, selection=None):
    root = directory / ".readback"
    if root.resolve() != root:
        raise ValueError("Unsafe feature expectation directory")
    root.mkdir(mode=0o700, exist_ok=True)
    plan = _expectations(job, selection)
    _write(root / "features-expected.json", plan)
    if plan["records"]["checks"]:
        _write(root / "grants-expected.json", plan["records"])
    return plan


def _verify_records(root, spec, alias, host):
    if not spec["checks"]:
        return
    path = root / "grants-expected.json"
    if path.resolve() != path or json.loads(path.read_text()) != spec:
        raise ValueError("Feature grant expectations changed")
    # Reuse the repo's equality verifier and its private, dated evidence. Use
    # the trusted host CLI path and clean environment, never a worker script.
    command = [*host[:-1], sys.executable, str(_VERIFY), "--target-org", alias,
               "--expect", str(path), "--receipt-dir", str(root)]
    result = run_cli(command, label="Feature grant verification", error=SalesforceError, timeout=600)
    if result.returncode:
        raise SalesforceError("Feature grant verification failed")


def _schema(host, alias, plan):
    fields = {}
    for key in plan:
        for field in plan[key].get("fields", []):
            obj, _ = field.split(".")
            if obj in fields:
                continue
            payload = _run(host, ["sobject", "describe", "--sobject", obj, "--target-org", alias, "--json"],
                           label="Feature schema")
            result = payload.get("result") if isinstance(payload, dict) else None
            data = result.get("fields") if isinstance(result, dict) else None
            if not isinstance(data, list) or any(not isinstance(item, dict) or not isinstance(item.get("name"), str) for item in data):
                raise SalesforceError("Invalid feature schema response")
            names = {item["name"] for item in data}
            if "Id" not in names:
                raise SalesforceError("Incomplete feature schema")
            fields[obj] = {f"{obj}.{name}" for name in names}
    return set().union(*fields.values())


def verify_features(directory, job, host, identity, selection=None):
    """Compare each selected field, including partial leakage from disabled features."""
    root = directory / ".readback"
    path = root / "features-expected.json"
    if path.resolve() != path or not path.is_file():
        raise ValueError("Feature expectations were not staged")
    expected = json.loads(path.read_text())
    if expected != _expectations(job, selection):
        raise ValueError("Staged feature expectations differ from job flags")
    plan, alias = expected["features"], job["sf_alias"]
    receipt = dict(status="failed", features={})
    if selection is not None:
        receipt["verification"] = selection
    try:
        receipt["check"] = "identity"
        if _one_org(host, alias) != identity["org_id"]:
            raise SalesforceError("Feature target changed")
        receipt["check"] = "schema"
        schema = _schema(host, alias, plan)
        context = Context(host, alias, identity, schema)
        for key, spec in plan.items():
            receipt["check"] = key
            receipt["features"][key] = verification.CHECKS[key].verify(context, spec)
        receipt["check"] = "grants"
        _verify_records(root, expected["records"], alias, host)
        receipt["check"] = "identity"
        if _one_org(host, alias) != identity["org_id"]:
            raise SalesforceError("Feature target changed")
        receipt.pop("check")
        receipt["status"] = "passed"
        return receipt
    except SalesforceError as exc:
        receipt["reason"] = str(exc)
        raise
    except (KeyError, TypeError, ValueError) as exc:
        receipt["reason"] = "Unexpected response while checking " + receipt["check"]
        raise SalesforceError(receipt["reason"]) from exc
    except Exception as exc:
        receipt["reason"] = "Feature readback failed"
        raise SalesforceError(receipt["reason"]) from exc
    finally:
        _write(root / "features.json", receipt)


def verify_org(host, alias, path, selection):
    """Apply a profile to an existing login without touching the original job."""
    live_auth._token(alias, "target org")
    flags = yaml.safe_load(path.read_text(encoding="utf-8"))
    if isinstance(flags, dict):
        flags = flags.get("effective_flags", flags)
    if not isinstance(flags, dict):
        raise ValueError("Expected an effective flag mapping or a scenario manifest")
    verification.require_flags(selection, flags)
    display = live_auth._display(host, alias)
    identity = {"org_id": display.get("id"), "username": display.get("username")}
    if not all(isinstance(value, str) and value for value in identity.values()):
        raise SalesforceError("Cannot confirm target org identity")
    base = builds_base()
    root = base / "verification"
    if root.resolve() != root:
        raise ValueError("Unsafe verification receipt root")
    base.mkdir(mode=0o700, exist_ok=True)
    root.mkdir(mode=0o700, exist_ok=True)
    # Never publish incomplete checks or leave temporary staging files behind.
    # Each invocation owns a unique path even for concurrent checks of one alias.
    with tempfile.TemporaryDirectory(dir=root, prefix=".pending-") as staging:
        directory = Path(staging).resolve()
        job = dict(effective_flags=flags, sf_alias=alias)
        stage_features(directory, job, selection)
        try:
            result = verify_features(directory, job, host, identity, selection)
        except SalesforceError:
            result = json.loads((directory / ".readback/features.json").read_text())
        # Keep the read-back and any equality receipts, not the input flag map.
        (directory / ".readback/features-expected.json").unlink()
        (directory / ".readback/grants-expected.json").unlink(missing_ok=True)
        published = directory.with_name("verify-" + directory.name.removeprefix(".pending-"))
        directory.rename(published)
    receipt = published / ".readback/features.json"
    return dict(status=result["status"], check=result.get("check"), verification=selection,
                skipped=[key for key, row in result["features"].items() if row.get("status") == "skipped"],
                receipt=str(receipt))
