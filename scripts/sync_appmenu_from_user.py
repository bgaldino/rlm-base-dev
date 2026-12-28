#!/usr/bin/env python3
"""
Retrieve a user's App Launcher order and write it to the repo for new builds.

The user that --target-org signs in as must have set their app order (Setup > App Menu, or
personalized in the App Launcher). This script:
  1. Queries UserAppMenuCustomization (SortOrder, ApplicationId) for the running user, its OwnerId
  2. Maps each ApplicationId to (name, type) via AppMenuItem
  3. Writes templates/appMenus/base/AppSwitcher.appMenu-meta.xml

No deploy is performed — this writes a versioned reference snapshot. Note that
reorder_app_launcher does NOT read this template: it applies an order built from live
AppMenuItem records and its priority_app_labels option (see the task description), via
the Aura AppLauncherController/saveOrder API. assemble_and_deploy_ux does not handle
appMenus either. Use this snapshot to review the current order or to inform the
priority_app_labels list.

  python scripts/sync_appmenu_from_user.py --target-org <sf_alias_or_username>

Reads the org and writes nothing to it. Exit 0 when the file is written, 1 when the org has
nothing to write or a query fails, 2 for bad input.
"""

from __future__ import annotations

import argparse
import csv
import json
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from sf_errors import sf_error_detail  # noqa: E402


def _soql_text(value: str) -> str:
    """Escape a value for a quoted SOQL literal, like tasks.soql_utils.soql_quote (this script cannot import tasks)."""
    return value.replace("\\", "\\\\").replace("'", "\\'").replace("\n", "\\n").replace("\r", "\\r")


def _get_running_user_id(org: str) -> str:
    """Return the Salesforce Id of the user that ``org`` (an sf alias or username) signs in as."""
    result = subprocess.run(
        ["sf", "org", "display", "--target-org", org, "--json"],
        capture_output=True,
        text=True,
        timeout=30,
    )
    if result.returncode != 0:
        raise RuntimeError(f"sf org display failed: {sf_error_detail(result)}")
    data = json.loads(result.stdout)
    username = data["result"]["username"]
    csv_text = _run_sf_query(org, f"SELECT Id FROM User WHERE Username = '{_soql_text(username)}' LIMIT 1")
    rows = _parse_csv(csv_text)
    if not rows:
        raise RuntimeError(f"Could not find User record for username '{username}'")
    return (rows[0].get("ID") or rows[0].get("Id") or "").strip()


def _run_sf_query(org: str, query: str) -> str:
    result = subprocess.run(
        ["sf", "data", "query", "--query", query, "--target-org", org, "--result-format", "csv"],
        capture_output=True,
        text=True,
        timeout=60,
    )
    if result.returncode != 0:
        raise RuntimeError(f"sf data query failed: {sf_error_detail(result)}")
    return result.stdout


def _parse_csv(csv_text: str) -> list[dict[str, str]]:
    reader = csv.DictReader(csv_text.strip().splitlines())
    return list(reader)


def _app_menu_name_and_type(row: dict[str, str]) -> tuple[str, str]:
    """Map AppMenuItem row to (menu name, menu type) for AppMenu metadata."""
    name = (row.get("NAME") or row.get("Name") or "").strip()
    type_ = (row.get("TYPE") or row.get("Type") or "").strip()
    ns = (row.get("NAMESPACEPREFIX") or row.get("NamespacePrefix") or "").strip()

    if type_ == "TabSet":
        if ns == "standard":
            return ("standard__" + name, "CustomApplication")
        if ns:
            return (ns + "__" + name, "CustomApplication")
        return (name, "CustomApplication")
    if type_ == "ConnectedApplication":
        return (name, "ConnectedApp")
    if type_ == "Network":
        return (name, "Network")
    return (name, "CustomApplication")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--target-org", required=True, help="sf CLI alias or username of the org to read (not a CCI alias)")
    org = parser.parse_args(argv).target_org
    if not org.strip():
        parser.error("--target-org is blank, as an unset shell variable gives; name an org")

    repo_root = Path(__file__).resolve().parent.parent
    out_path = repo_root / "templates" / "appMenus" / "base" / "AppSwitcher.appMenu-meta.xml"

    print(f"Resolving the running user Id of {org}...", flush=True)
    running_user_id = _get_running_user_id(org)
    print(f"Running user Id: {running_user_id}")

    print("Querying running user's App Launcher order (UserAppMenuCustomization)...")
    custom_csv = _run_sf_query(
        org,
        f"SELECT ApplicationId, SortOrder FROM UserAppMenuCustomization WHERE OwnerId = '{_soql_text(running_user_id)}' ORDER BY SortOrder"
    )
    custom_rows = _parse_csv(custom_csv)
    if not custom_rows:
        print("No UserAppMenuCustomization records found. Has this user set their App Launcher order?", file=sys.stderr)
        return 1

    print("Querying AppMenuItem for ApplicationId -> Name, Type...")
    items_csv = _run_sf_query(
        org,
        "SELECT ApplicationId, Name, Type, NamespacePrefix FROM AppMenuItem WHERE Type IN ('TabSet','ConnectedApplication','Network')"
    )
    items_rows = _parse_csv(items_csv)
    app_id_to_name_type = {}
    for r in items_rows:
        aid = (r.get("APPLICATIONID") or r.get("ApplicationId") or "").strip()
        if aid:
            app_id_to_name_type[aid] = _app_menu_name_and_type(r)

    ordered_entries = []
    for r in custom_rows:
        aid = (r.get("APPLICATIONID") or r.get("ApplicationId") or "").strip()
        name_type = app_id_to_name_type.get(aid)
        if name_type:
            ordered_entries.append(name_type)
        else:
            print(f"Warning: ApplicationId {aid} not found in AppMenuItem, skipping.", file=sys.stderr)

    if not ordered_entries:
        print("No app menu entries could be resolved.", file=sys.stderr)
        return 1

    out_path.parent.mkdir(parents=True, exist_ok=True)
    lines = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        '<AppMenu xmlns="http://soap.sforce.com/2006/04/metadata">',
    ]
    for name, type_ in ordered_entries:
        name_escaped = name.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
        lines.append("    <appMenuItems>")
        lines.append(f"        <name>{name_escaped}</name>")
        lines.append(f"        <type>{type_}</type>")
        lines.append("    </appMenuItems>")
    lines.append("</AppMenu>")
    out_path.write_text("\n".join(lines) + "\n", encoding="utf-8")

    print(f"Wrote {len(ordered_entries)} app menu items to {out_path} (reference snapshot; not deployed).")
    print(
        "To apply an App Launcher order to an org, run 'cci task run reorder_app_launcher --org <alias>' "
        "(or 'cci flow run prepare_ux --org <alias>'), which orders the launcher from its priority_app_labels "
        "option via Aura saveOrder — this snapshot is a reference, not an input to that task."
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
