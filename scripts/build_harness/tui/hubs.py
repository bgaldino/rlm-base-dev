"""Read Salesforce CLI Dev Hub defaults and authenticated hub aliases."""

from __future__ import annotations

import json
import re
import subprocess

from scripts.build_harness.tui.runner import ROOT as REPO_ROOT


def _sf_rows(*args):
    """Return only safe-shaped CLI result rows; never expose CLI output on errors."""
    try:
        # Same stripped environment signup uses, so a listed hub works there too.
        from scripts.build_harness.isolated.live import host_sf
        result = subprocess.run([*host_sf(), *args, "--json"], cwd=REPO_ROOT, stdin=subprocess.DEVNULL,
                                capture_output=True, text=True, timeout=15, check=True)
        rows = json.loads(result.stdout)["result"]
        return [row for row in rows if isinstance(row, dict)] if isinstance(rows, list) else []
    except (OSError, subprocess.SubprocessError, KeyError, TypeError, ValueError):
        return []


def _hub_name(name):
    return name if isinstance(name, str) and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.@+-]*", name) else ""


def default_hub():
    rows = _sf_rows("config", "get", "target-dev-hub")
    return next((_hub_name(row.get("value")) for row in rows if row.get("name") == "target-dev-hub"), "")


def authorized_hubs():
    hubs = {_hub_name(row.get("alias")) or _hub_name(row.get("username"))
            for row in _sf_rows("org", "list", "auth")
            if row.get("isDevHub") is True and str(row.get("isExpired")).lower() not in {"true", "expired"}}
    return sorted(hubs - {""}, key=str.casefold)
