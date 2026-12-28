#!/usr/bin/env python3
"""Deploy a Data Processing Engine definition, also over one that is active, and read it back.

An active definition cannot be edited, and a node that nothing uses or a missing composite shows only when a definition
is deployed active. So this script:

  1. saves the org's definition to .metadata-backups/ in the output folder (the current folder, or the repository
     root inside a clone; RLM_OUTPUT_ROOT overrides it)
  2. deactivates it, if it is active, by deploying that copy with status Inactive
  3. deploys the new file with status Active, or Inactive with --keep-inactive
  4. if step 2 or 3 fails, puts the saved copy back as it was, and says so when that fails too
  5. reads back IsActive and compares the org's definition with the file

Org access: writes.

Exit codes: 0 deployed and read back, or previewed with --dry-run; 1 the deploy failed or the org differs from the
file; 2 wrong options, an unreadable file, no sf CLI, or no connection or sign-in to the org.

Usage:
    python3 "<skill_dir>/scripts/deploy_dpe.py" --target-org <sf_alias_or_username> \\
        --file <Name>.batchCalcJobDefinition [--keep-inactive] [--dry-run]
"""

import argparse
import re
import sys
import tempfile
import xml.etree.ElementTree as ET
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE / "_shared")]
_no_bytecode = sys.dont_write_bytecode
sys.dont_write_bytecode = True  # a run leaves no __pycache__ in the skill's folder
try:
    from _output_root import skill_output_root  # noqa: E402
    from dpe._client import (  # noqa: E402
        SUFFIX, DpeError, OneOrg, check_name, differences, exit_code, live_state, retrieve_definition, run_sf, summarize_definition)
    from sf_rest import API_VERSION  # noqa: E402
finally:
    sys.dont_write_bytecode = _no_bytecode

BACKUPS = ".metadata-backups"
STATUS_RE = re.compile(r"<status>[^<]*</status>")
END = "</BatchCalcJobDefinition>"


def set_status(xml_text: str, active: bool) -> str:
    """The definition with ``<status>`` set, or added when it is absent."""
    tag = f"<status>{'Active' if active else 'Inactive'}</status>"
    if STATUS_RE.search(xml_text):
        return STATUS_RE.sub(tag, xml_text, count=1)
    if END not in xml_text:
        raise DpeError("Not a BatchCalcJobDefinition document.")
    return xml_text.replace(END, f"    {tag}\n{END}")


def name_from_file(path: Path) -> str:
    """The API name in ``<Name>.batchCalcJobDefinition``, with or without ``-meta.xml``."""
    stem = path.name.removesuffix("-meta.xml")
    if not stem.endswith(SUFFIX):
        raise DpeError(f"--file must end in {SUFFIX} or {SUFFIX}-meta.xml")
    return check_name(stem.removesuffix(SUFFIX))


def deploy_xml(name: str, xml_text: str, target_org: str) -> None:
    with tempfile.TemporaryDirectory(prefix="dpe_") as tmp:
        folder = Path(tmp) / "batchCalcJobDefinitions"
        folder.mkdir()
        (folder / f"{name}{SUFFIX}").write_text(xml_text, encoding="utf-8")
        (Path(tmp) / "package.xml").write_text(
            '<?xml version="1.0" encoding="UTF-8"?>\n<Package xmlns="http://soap.sforce.com/2006/04/metadata">\n'
            f"    <types><members>{name}</members><name>BatchCalcJobDefinition</name></types>\n"
            f"    <version>{API_VERSION}</version>\n</Package>\n", encoding="utf-8")
        run_sf(["project", "deploy", "start", "--metadata-dir", tmp, "--wait", "10", "--target-org", target_org])


def retrieve(name: str, target_org: str):
    with tempfile.TemporaryDirectory(prefix="dpe_") as tmp:
        return retrieve_definition(name, target_org, Path(tmp))


def save_backup(name: str, xml_text: str, root: Path) -> Path:
    folder = root / BACKUPS
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{name}-{datetime.now():%Y%m%d-%H%M%S-%f}{SUFFIX}"
    path.write_text(xml_text, encoding="utf-8")
    return path


def restore(name: str, backup: str, saved: Path, target_org: str, *, listed: bool, deactivated: bool) -> str:
    """Put an active definition back after a failed deploy; what the org now holds.

    ``listed`` is whether the org listed it as active before; ``deactivated``, whether step 2 went through.
    """
    hint = ""
    try:
        now = live_state(name, target_org)
        if not deactivated and now is listed:
            return (f"The org still lists {name} as {'active' if listed else 'inactive'}, as before. "
                    "A deploy that timed out can still finish: check again with list_dpe.py.")
        if now:
            return f"{name} is active in the org."
        hint = " A deploy that timed out can still finish: check again with list_dpe.py."
        deploy_xml(name, set_status(backup, True), target_org)
        if live_state(name, target_org):
            return "The previous definition was restored and is active."
        problem = "it reads back inactive."
    except (DpeError, OSError, KeyboardInterrupt) as exc:
        problem = (str(exc) or type(exc).__name__).rstrip(".") + "."
        try:  # a deploy that timed out or was stopped here can still have gone through
            if live_state(name, target_org):
                return f"{name} is active in the org, although the restore ended with: {problem}"
        except (DpeError, OSError, KeyboardInterrupt):
            return (f"RESTORE FAILED, and the state of {name} could not be read: {problem} "
                    f"The previous definition is in {saved}.")
    return f"RESTORE FAILED, {name} IS NOT ACTIVE: {problem}{hint} The previous definition is in {saved}."


def is_active(listed: bool, stored_xml: str) -> bool:
    """Whether the platform treats a definition as active.

    Deactivating a context definition leaves its transformations listed as inactive, yet the platform still refuses to
    edit them as active; the metadata's status tells.
    """
    return listed or summarize_definition(stored_xml)["status"] == "Active"


def deploy_cycle(name: str, new_xml: str, target_org: str, *, active: bool = True, root: Path) -> str:
    """Run the steps in the module docstring; one line on the outcome, or DpeError."""
    was_active = listed = live_state(name, target_org)
    backup = saved = None
    deactivated = False
    if listed is not None:
        backup = retrieve(name, target_org)
        if backup is None:
            raise DpeError(f"{name} is in the org but could not be retrieved for a backup; nothing was changed.")
        saved = save_backup(name, backup, root)
        print(f"Saved the org's {name} to {saved}")
        was_active = is_active(listed, backup)
    try:
        if was_active:
            deploy_xml(name, set_status(backup, False), target_org)
            deactivated = True
        deploy_xml(name, set_status(new_xml, active), target_org)
    except (DpeError, OSError, KeyboardInterrupt) as exc:
        after = "It was not active before; nothing to restore."
        if was_active:
            after = restore(name, backup, saved, target_org, listed=listed, deactivated=deactivated)
        raise DpeError(f"{str(exc) or type(exc).__name__}\n{after}", body="deploy failed") from exc
    try:
        now, stored = live_state(name, target_org), retrieve(name, target_org)
    except (DpeError, OSError) as exc:
        raise DpeError(f"{name} was deployed, but it could not be read back: {exc}", body="read-back failed") from exc
    if now is not active:
        raise DpeError(f"{name} was deployed, but its IsActive does not read back as {active}.")
    if stored is None:
        raise DpeError(f"{name} was deployed, but it could not be retrieved to compare it with the file.")
    differs = differences(set_status(new_xml, active), stored)
    if differs:
        raise DpeError(f"{name} was deployed, but these parts differ from the file: {', '.join(differs)}")
    before = {None: "absent", True: "active", False: "inactive"}[was_active]
    return f"{name} in {target_org}: {'active' if active else 'inactive'}, {len(summarize_definition(stored)['nodes'])} nodes as in the file (was {before})"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--target-org", action=OneOrg, required=True, help="SF CLI alias or username (not a CCI alias)")
    ap.add_argument("--file", required=True, help="<Name>.batchCalcJobDefinition, with or without -meta.xml")
    ap.add_argument("--keep-inactive", action="store_true", help="deploy Inactive; a node that nothing uses is then not reported")
    ap.add_argument("--dry-run", action="store_true", help="read the org's state and print the steps; write nothing")
    args = ap.parse_args(argv)
    try:
        path = Path(args.file)
        name = name_from_file(path)
        new_xml = path.read_text(encoding="utf-8")
        summarize_definition(new_xml)
        root = skill_output_root(HERE.parent)
    except (DpeError, OSError, ValueError, ET.ParseError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    try:
        if args.dry_run:
            state = live_state(name, args.target_org)
            stored = retrieve(name, args.target_org) if state is False else None
            state = is_active(state, stored) if stored else state
            steps = ([] if state is None else ["save a backup"]) + (["deactivate"] if state else [])
            steps += [f"deploy {'inactive' if args.keep_inactive else 'active'}", "read back"]
            print(f"{name} in {args.target_org} is {'absent' if state is None else 'active' if state else 'inactive'}; "
                  f"would {', '.join(steps)}. Nothing was written.")
        else:
            print(deploy_cycle(name, new_xml, args.target_org, active=not args.keep_inactive, root=root))
        return 0
    except (DpeError, OSError, ET.ParseError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return exit_code(exc)


if __name__ == "__main__":
    sys.exit(main())
