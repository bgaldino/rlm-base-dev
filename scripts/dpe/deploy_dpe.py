#!/usr/bin/env python3
"""Deploy a Data Processing Engine definition over a live one: deactivate, deploy, activate, read back.

An ACTIVE definition cannot be edited ("You can't edit an active Data Processing Engine definition.
Deactivate this definition and try again."), and a formula or datasource error surfaces only when the
definition is deployed ACTIVE, not on an Inactive deploy. So the safe cycle is:

  1. read the live definition's state (BatchCalcJobDefinitionView.IsActive) and retrieve it as a backup
  2. if active, deploy the backup with <status>Inactive</status>
  3. deploy the new file with <status>Active</status> (or --keep-inactive to stop short of activating)
  4. on failure, redeploy the backup as it was (active stays active), so consumers are not left stopped
  5. read IsActive back

Usage:
    python scripts/dpe/deploy_dpe.py --target-org <sf_alias_or_username> --file X.batchCalcJobDefinition
    python scripts/dpe/deploy_dpe.py --target-org <alias> --file X.batchCalcJobDefinition --dry-run

Exit 0 only when the read-back state matches the intent.
"""

import argparse
import re
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from scripts.dpe import _dpe  # noqa: E402

_STATUS_RE = re.compile(r"<status>\s*[A-Za-z]+\s*</status>")
_SUFFIX = ".batchCalcJobDefinition"


def set_status(xml_text: str, status: str) -> str:
    """Return the definition XML with ``<status>`` set; add it when absent."""
    if status not in ("Active", "Inactive"):
        raise _dpe.DpeError(f"status must be Active or Inactive, not '{status}'.")
    tag = f"<status>{status}</status>"
    if _STATUS_RE.search(xml_text):
        return _STATUS_RE.sub(tag, xml_text, count=1)
    if "</BatchCalcJobDefinition>" not in xml_text:
        raise _dpe.DpeError("Not a BatchCalcJobDefinition document.")
    return xml_text.replace("</BatchCalcJobDefinition>", f"  {tag}\n</BatchCalcJobDefinition>")


def package_xml(name: str, api_version: str = _dpe.DEFAULT_API_VERSION) -> str:
    return ('<?xml version="1.0" encoding="UTF-8"?>\n'
            '<Package xmlns="http://soap.sforce.com/2006/04/metadata">\n'
            f"  <types><members>{name}</members><name>BatchCalcJobDefinition</name></types>\n"
            f"  <version>{api_version}</version>\n</Package>\n")


def deploy_xml(name: str, xml_text: str, target_org: str, work: Path) -> None:
    """Deploy one definition from a throwaway metadata-format directory."""
    if work.exists():
        shutil.rmtree(work)
    (work / "batchCalcJobDefinitions").mkdir(parents=True)
    (work / "package.xml").write_text(package_xml(name), encoding="utf-8")
    (work / "batchCalcJobDefinitions" / f"{name}{_SUFFIX}").write_text(xml_text, encoding="utf-8")
    _dpe.run_sf(["project", "deploy", "start", "--metadata-dir", str(work), "--wait", "10",
                 "--target-org", target_org], timeout=900)


def live_state(name: str, target_org: str):
    """None when the definition does not exist, else its IsActive flag."""
    rows = _dpe.soql(f"SELECT Name, IsActive FROM BatchCalcJobDefinitionView WHERE Name = '{name}'", target_org)
    return None if not rows else bool(rows[0].get("IsActive"))


def deploy_cycle(name: str, new_xml: str, target_org: str, *, keep_inactive: bool = False,
                 work_root: Path = None) -> str:
    """Run the cycle and return a one-line outcome; raises DpeError when the read-back disagrees."""
    _dpe.check_name(name)
    work_root = work_root or _dpe.scratch_dir()
    want_active = not keep_inactive
    was_active = live_state(name, target_org)
    backup = None
    if was_active is not None:
        got = _dpe.retrieve_definition(name, target_org, work_root / "backup")
        backup = got.read_text(encoding="utf-8") if got else None
    if was_active:
        if backup is None:
            raise _dpe.DpeError(f"{name} is active but could not be retrieved for a backup; not touching it.")
        deploy_xml(name, set_status(backup, "Inactive"), target_org, work_root / "step_deactivate")
    try:
        deploy_xml(name, set_status(new_xml, "Active" if want_active else "Inactive"), target_org,
                   work_root / "step_new")
    except _dpe.DpeError as exc:
        if was_active and backup is not None:
            deploy_xml(name, set_status(backup, "Active"), target_org, work_root / "step_restore")
            raise _dpe.DpeError(f"New definition rejected; the previous active definition was restored. {exc}")
        raise
    now = live_state(name, target_org)
    if now is not want_active:
        raise _dpe.DpeError(f"Read-back mismatch for {name}: IsActive={now}, wanted {want_active}.")
    return f"{name}: {'Active' if now else 'Inactive'} (was {'absent' if was_active is None else 'Active' if was_active else 'Inactive'})"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--target-org", required=True, help="SF CLI alias or username (not a CCI alias)")
    ap.add_argument("--file", required=True, help="local <Name>.batchCalcJobDefinition")
    ap.add_argument("--keep-inactive", action="store_true", help="deploy Inactive and stop (no activation check)")
    ap.add_argument("--dry-run", action="store_true", help="show the plan; touch nothing")
    args = ap.parse_args(argv)
    path = Path(args.file)
    try:
        if not path.name.endswith(_SUFFIX):
            raise _dpe.DpeError(f"--file must end in {_SUFFIX}")
        name = _dpe.check_name(path.name[: -len(_SUFFIX)])
        new_xml = path.read_text(encoding="utf-8")
        if args.dry_run:
            state = live_state(name, args.target_org)
            steps = (["deploy backup Inactive"] if state else []) + [
                f"deploy new {'Inactive' if args.keep_inactive else 'Active'}", "read back IsActive"]
            print(f"{name}: live={'absent' if state is None else 'Active' if state else 'Inactive'}; plan: " + " -> ".join(steps))
            return 0
        print(deploy_cycle(name, new_xml, args.target_org, keep_inactive=args.keep_inactive))
        return 0
    except (_dpe.DpeError, OSError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
