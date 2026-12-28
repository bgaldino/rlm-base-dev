"""Small, offline-only CLI fixture. Its only accepted credential domain is .invalid.

Each process sees a single simulated CLI registry. No fallback to a real binary,
configuration directory, keychain, HTTP request, or environment credential.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path


def read(root: Path) -> dict:
    return json.loads((root / "registry.json").read_text(encoding="utf-8"))


def save(root: Path, state: dict) -> None:
    temp = root / "registry.new"
    temp.write_text(json.dumps(state, sort_keys=True), encoding="utf-8")
    temp.replace(root / "registry.json")


def invoke(root: Path, args: list[str]) -> dict:
    state = read(root)
    bindings = state["aliases"]
    if args[:3] == ["org", "auth", "show-sfdx-auth-url"]:
        alias = args[args.index("--target-org") + 1]
        if "--json" not in args:
            raise ValueError
        identity = bindings[alias]
        if not identity["exportable"]:
            return {}
        return {"sfdxAuthUrl": f"force://simulator::fixture-{identity['id']}@offline.invalid"}

    if args[:3] == ["org", "login", "sfdx-url"]:
        alias = args[args.index("--alias") + 1]
        if sorted(args[3:]) != sorted(["--alias", alias, "--sfdx-url-stdin", "--json"]):
            raise ValueError
        if alias.casefold() in {key.casefold() for key in bindings}:
            raise ValueError
        payload = sys.stdin.read().strip()
        match = re.fullmatch(r"force://simulator::fixture-(00D[0-9a-f]{12})@offline\.invalid", payload)
        if not match:
            raise ValueError
        org_id = match[1]
        # A login alone conveys neither the owning hub nor CCI scratch status.
        bindings[alias] = {"id": org_id, "exportable": True, "session": 1}
        save(root, state)
        return {"orgId": org_id}

    alias = args[args.index("--target-org") + 1]
    identity = bindings[alias]
    if args == ["data", "query", "--query", "SELECT Id FROM Organization",
                "--target-org", alias, "--json"]:
        if identity["session"] == 0:
            if state["deny_refresh"]:
                raise ValueError
            identity["session"] = 2
            save(root, state)
        return {"records": [{"Id": identity["id"]}]}
    if args == ["org", "open", "--url-only", "--target-org", alias, "--json"]:
        if not identity["session"]:
            raise ValueError
        return {"orgId": identity["id"], "url": "https://offline.invalid/frontdoor.jsp?sid=fixture-only"}
    raise ValueError


if __name__ == "__main__":
    try:
        output = invoke(Path(sys.argv[1]), sys.argv[2:])
    except (IndexError, KeyError, ValueError, TypeError, OSError):
        print(json.dumps({"status": 1, "message": "Simulated command failed"}))
        sys.exit(1)
    print(json.dumps({"status": 0, "result": output}))
