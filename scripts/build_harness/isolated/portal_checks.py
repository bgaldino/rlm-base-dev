"""Host-side probes for the two Experience Cloud networks and Billing UI."""
from __future__ import annotations

from .check import Check
from .live_auth import SalesforceError, _query

_PARTNER = "RLM_Partner_Community_User_Perm_Set"
_BILLING_UI = "RLM_BillingUI"


def _permission_set(context, name, expected):
    rows = _query(context.host, context.alias,
                  f"SELECT Name, IsOwnedByProfile FROM PermissionSet WHERE Name = '{name}'",
                  label="Portal or Billing UI permission set")
    if len(rows) != int(expected) or any(
        row.get("Name") != name or row.get("IsOwnedByProfile") is not False for row in rows
    ):
        raise SalesforceError(f"{name} permission set mismatch")
    return bool(rows)


def _network(context, name, prefix, enabled):
    """Return only validated states. Neither publication nor an active Site proves a bundle was deployed."""
    rows = _query(context.host, context.alias,
                  f"SELECT Name, UrlPathPrefix, Status FROM Network WHERE Name = '{name}'",
                  label=f"{name} network")
    if len(rows) != int(enabled):
        raise SalesforceError(f"{name} network count mismatch")
    status = None
    if rows:
        row = rows[0]
        if row.get("Name") != name or row.get("UrlPathPrefix") != prefix:
            raise SalesforceError(f"{name} network identity mismatch")
        status = row.get("Status")
        if status not in ("UnderConstruction", "Live"):
            raise SalesforceError(f"{name} network status mismatch")
    return {"enabled": bool(rows), "network_status": status}


def _expect_billing_ui(flags):
    return {"enabled": flags.get("billing_ui") is True}


def _verify_billing_ui(context, spec):
    return {"enabled": _permission_set(context, _BILLING_UI, spec["enabled"])}


def _expect_billing_portal(flags):
    enabled = flags.get("billing") is True and flags.get("billing_portal") is True
    status = "Live" if flags.get("billing_portal_deploy") is True else "UnderConstruction"
    return {"enabled": enabled, "network_status": status if enabled else None}


def _verify_billing_portal(context, spec):
    result = _network(context, "Billing Portal", "billing", spec["enabled"])
    if result["network_status"] != spec["network_status"]:
        raise SalesforceError("Billing Portal network status mismatch")
    return result


def _expect_prm_portal(flags):
    enabled = flags.get("prm") is True
    bundled = enabled and flags.get("prm_exp_bundle") is True and flags.get("tso") is True
    return {"enabled": enabled, "partner_permission_set": bundled}


def _verify_prm_portal(context, spec):
    result = _network(context, "rlm", "partners", spec["enabled"])
    # The packaged PRM network itself declares UnderConstruction. Check
    # a permission set shipped with the bundle independently of status.
    result["partner_permission_set"] = _permission_set(context, _PARTNER, spec["partner_permission_set"])
    return result


CHECKS = {
    "billing_ui": Check("Billing UI permission set", ("billing_ui",), _expect_billing_ui, _verify_billing_ui),
    "billing_portal": Check(
        "Billing Portal", ("billing", "billing_portal", "billing_portal_deploy"),
        _expect_billing_portal, _verify_billing_portal,
    ),
    "prm_portal": Check(
        "PRM portal", ("prm", "prm_exp_bundle", "tso"), _expect_prm_portal, _verify_prm_portal,
    ),
}
