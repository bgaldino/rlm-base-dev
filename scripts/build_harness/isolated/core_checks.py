"""Feature probes for metadata, assignments and partner grants."""
from __future__ import annotations

from .check import Check
from .live_auth import SalesforceError, _query, _run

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
# Estimated tax goes on only when an active tax policy exists (require_on in the
# set_quote_est_tax task). prepare_tax loads policies in insert_tax_data (tax, qb) and
# insert_mfg_tax_data (tax, mfg), and only when refresh is off. Keep in step with it.
_POLICY_FLAGS = ("tax", "qb", "mfg", "refresh")


def _policy_loaded(flags):
    return bool(flags["tax"] and not flags["refresh"] and (flags["qb"] or flags["mfg"]))


def _est_tax_on(flags):
    return bool(flags["quote_est_tax"] and flags["tax"] and _policy_loaded(flags))


def _gate_reason(flags):
    wanted = bool(flags["quote_est_tax"] and flags["tax"])
    return "no_tax_policy_loaded" if wanted and not _policy_loaded(flags) else None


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


def _fields(context, spec):
    fields = set(spec["fields"])
    present = context.schema & fields
    if present != (fields if spec["enabled"] else set()):
        raise SalesforceError("Feature schema mismatch")
    observed = dict(enabled=spec["enabled"], present=sorted(present))
    if spec.get("gate_reason"):
        # The flags ask for it but the build loads no tax policy, so it stays off.
        observed.update(status="skipped", reason=spec["gate_reason"])
    return observed


def _large_records(spec):
    if not spec["enabled"]:
        return []
    return [dict(sobject="PermissionSet", match={"Name": _LARGE},
                 fields={"IsOwnedByProfile": False}, count=1)]


def _large(context, spec):
    observed = _fields(context, spec)
    query = ("SELECT Assignee.Username, Assignee.Alias FROM PermissionSetAssignment "
             f"WHERE PermissionSet.Name = '{_LARGE}'")
    rows = _query(context.host, context.alias, query, label="Large order assignments")
    if any(not isinstance(row.get("Assignee"), dict) or not isinstance(row["Assignee"].get("Username"), str)
           or not isinstance(row["Assignee"].get("Alias"), str) for row in rows):
        raise SalesforceError("Invalid large assignment response")
    assignments = [r["Assignee"] for r in rows]
    builder = any(a["Username"] == context.identity["username"] for a in assignments)
    rep = any(a["Alias"] == "salesrep" for a in assignments)
    if (builder != spec["enabled"] or rep != spec["persona_assignment"]
            or (assignments and not spec["enabled"])):
        raise SalesforceError("Large transaction assignment mismatch")
    return observed


def _asset(context, spec):
    observed = _fields(context, spec)
    if _active_actions(context.host, context.alias) != (set(spec["flows"]) if spec["enabled"] else set()):
        raise SalesforceError("Asset flow mismatch")
    return observed


def _partner_records(spec):
    if not spec["enabled"]:
        return []
    checks = []
    for field in _TAX:
        match = {"Parent.Name": _PARTNER, "SobjectType": field.split(".")[0], "Field": field}
        checks.append(dict(sobject="FieldPermissions", match=match, fields={"PermissionsRead": True}, count=1))
    return checks


def _partner(context, spec):
    # The shared equality verifier checks the staged grant records.
    if not spec["enabled"]:
        return dict(enabled=False, status="skipped", reason=spec.get("gate_reason") or "prerequisites_off")
    return dict(enabled=True)


def _partner_spec(flags):
    wanted = bool(flags["prm"] and flags["prm_exp_bundle"] and flags["tso"])
    return dict(enabled=wanted and _est_tax_on(flags), gate_reason=_gate_reason(flags) if wanted else None)


CHECKS = {
    "estimated_tax": Check(
        "Estimated tax fields", ("quote_est_tax", *_POLICY_FLAGS),
        lambda flags: dict(enabled=_est_tax_on(flags), fields=list(_TAX), gate_reason=_gate_reason(flags)), _fields),
    "large_stx": Check(
        "Large transactions and assignments", ("large_stx", "personas"),
        lambda flags: dict(enabled=flags["large_stx"] is True, persona_assignment=all(flags.values()),
                           fields=list(_FIELDS["large_stx"])), _large, _large_records),
    "asset_lifecycle_actions": Check(
        "Asset lifecycle fields and flows", ("quantumbit", "asset_lifecycle_actions"),
        lambda flags: dict(enabled=all(flags.values()), fields=list(_FIELDS["asset_lifecycle_actions"]),
                           flows=list(_ACTIONS)), _asset),
    "prm_partner_grants": Check(
        "Partner tax permissions", ("prm", "prm_exp_bundle", "tso", "quote_est_tax", *_POLICY_FLAGS),
        lambda flags: _partner_spec(flags), _partner, _partner_records),
}
