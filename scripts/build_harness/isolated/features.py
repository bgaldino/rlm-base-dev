"""Optional RLM acceptance probes. Derive expectations before launching the worker."""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

from .live_auth import SalesforceError, _one_org, _query, _run

_TAX = ("Quote.TotalPriceWithTax", "Quote.TotalTaxAmount", "QuoteLineItem.TotalPriceWithTax",
        "QuoteLineItem.TotalTaxAmount", "QuoteLineItem.TaxTreatmentId")
_FIELDS = {
    "estimated_tax": _TAX,
    "large_stx": ("Order.PreprocessingStatus", "Order.RLM_Preprocessing_Complete__c"),
    "asset_lifecycle_actions": ("Asset.RLM_Renewal_Quantity__c", "Quote.RLM_Renewal_Quantity_Applied__c"),
}
_ACTIONS = ("RLM_AmendAsset", "RLM_AmendFromOpportunity", "RLM_CancelAsset", "RLM_RenewAsset")
_LARGE = "RLM_LargeSalesTransaction"
_PARTNER = "RLM_Partner_Community_User_Perm_Set"
_VERIFY = Path(__file__).resolve().parents[2] / "verify_org_state.py"


def _expectations(job):
    flags = job["effective_flags"]

    def on(*names):
        return all(flags.get(name) is True for name in names)

    tax = on("quote_est_tax", "tax")
    partner = on("prm", "prm_exp_bundle", "tso")
    features = {
        "estimated_tax": {"enabled": tax},
        "large_stx": {"enabled": on("large_stx"), "persona_assignment": on("large_stx", "personas")},
        "asset_lifecycle_actions": {"enabled": on("quantumbit", "asset_lifecycle_actions")},
        "prm_partner_grants": {"enabled": partner and tax},
    }
    for key, fields in _FIELDS.items():
        features[key]["fields"] = list(fields)
    features["asset_lifecycle_actions"]["flows"] = list(_ACTIONS)
    checks = []
    if on("large_stx"):
        checks.append(dict(sobject="PermissionSet", match={"Name": _LARGE},
                           fields={"IsOwnedByProfile": False}, count=1))
    if partner and tax:
        for field in _TAX:
            match = {"Parent.Name": _PARTNER, "SobjectType": field.split(".")[0], "Field": field}
            checks.append(dict(sobject="FieldPermissions", match=match, fields={"PermissionsRead": True}, count=1))
    return dict(version=1, effective_flags=flags, features=features,
                records=dict(label="feature-grants", checks=checks))


def _write(path, value):
    if path.resolve() != path:
        raise ValueError("Unsafe feature receipt path")
    with tempfile.NamedTemporaryFile(mode="w", dir=path.parent, delete=False) as out:
        json.dump(value, out, indent=2, sort_keys=True)
        out.write("\n")
    os.replace(out.name, path)


def stage_features(directory, job):
    root = directory / ".readback"
    if root.resolve() != root:
        raise ValueError("Unsafe feature expectation directory")
    root.mkdir(mode=0o700, exist_ok=True)
    plan = _expectations(job)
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
    result = subprocess.run(command, cwd="/", env={}, capture_output=True, timeout=600)
    if result.returncode:
        raise SalesforceError("Feature grant verification failed")


def _schema(host, alias, plan):
    fields = {}
    for key in _FIELDS:
        for field in plan[key]["fields"]:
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


def _active_actions(host, alias):
    names = ", ".join(f"'{name}'" for name in _ACTIONS)
    query = f"SELECT DeveloperName FROM FlowDefinition WHERE ActiveVersionId != null AND DeveloperName IN ({names})"
    payload = _run(host, ["data", "query", "--use-tooling-api", "--target-org", alias, "--query", query, "--json"],
                   label="Asset action flows")
    result = payload.get("result") if isinstance(payload, dict) else None
    rows = result.get("records") if isinstance(result, dict) else None
    if not isinstance(rows, list) or any(not isinstance(row, dict) or not isinstance(row.get("DeveloperName"), str) for row in rows):
        raise SalesforceError("Invalid asset flow response")
    return {row["DeveloperName"] for row in rows}


def verify_features(directory, job, host, identity):
    """Compare each selected field, including partial leakage from disabled features."""
    root = directory / ".readback"
    path = root / "features-expected.json"
    if path.resolve() != path or not path.is_file():
        raise ValueError("Feature expectations were not staged")
    expected = json.loads(path.read_text())
    if expected != _expectations(job):
        raise ValueError("Staged feature expectations differ from job flags")
    plan, alias = expected["features"], job["sf_alias"]
    receipt = dict(status="failed", features={})
    try:
        receipt["check"] = "identity"
        if _one_org(host, alias) != identity["org_id"]:
            raise SalesforceError("Feature target changed")
        receipt["check"] = "schema"
        schema = _schema(host, alias, plan)
        for key, spec in plan.items():
            receipt["check"] = key
            fields = set(spec.get("fields", []))
            present = schema & fields
            receipt["features"][key] = dict(enabled=spec["enabled"], present=sorted(present))
            if present != (fields if spec["enabled"] else set()):
                raise SalesforceError("Feature schema mismatch")
        receipt["check"] = "asset_flows"
        if _active_actions(host, alias) != (set(_ACTIONS) if plan["asset_lifecycle_actions"]["enabled"] else set()):
            raise SalesforceError("Asset flow mismatch")
        receipt["check"] = "large_assignments"
        query = (f"SELECT Assignee.Username, Assignee.Alias FROM PermissionSetAssignment "
                 f"WHERE PermissionSet.Name = '{_LARGE}'")
        rows = _query(host, alias, query, label="Large order assignments")
        if any(not isinstance(row.get("Assignee"), dict) or not isinstance(row["Assignee"].get("Username"), str)
               or not isinstance(row["Assignee"].get("Alias"), str) for row in rows):
            raise SalesforceError("Invalid large assignment response")
        assignments = [r["Assignee"] for r in rows]
        large = plan["large_stx"]
        builder = any(a["Username"] == identity["username"] for a in assignments)
        rep = any(a["Alias"] == "salesrep" for a in assignments)
        if (builder != large["enabled"] or rep != large["persona_assignment"]
                or (assignments and not large["enabled"])):
            raise SalesforceError("Large transaction assignment mismatch")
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
    except Exception:
        receipt["reason"] = "Feature readback failed"
        raise SalesforceError("Feature readback failed") from None
    finally:
        _write(root / "features.json", receipt)
