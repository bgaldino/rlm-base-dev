"""CLI: ``python -m scripts.build_stamp read|write`` (run from the repository root).

    read  --target-org X [--record Latest|all|<name>] [--json]
    write --target-org X --flow NAME [--flags-from cumulusci.yml] [--dry-run]
          [--out file.json] [--strict] [--history-only] [--org-shape NAME]
          [--api-version 66.0] [--record-name NAME] [--repo-root DIR]

Exit codes. read: 0 ok, 1 failed. write: 0 written and read back, 1 failed (deploy failed,
read-back mismatch, or unverified under --strict), 2 written but read-back unverified.
"""
import argparse
import json
import sys
from typing import List, Optional

from . import collect, org, record
from .model import BuildStamp, BuildStampError


def _table(stamp: BuildStamp) -> str:
    on = [k for k, v in sorted(stamp.flags.items()) if v is True]
    rows = [
        ("record", stamp.record_name or "-"),
        ("schema", f"v{stamp.source_schema}"),
        ("commit", f"{stamp.short_commit}{' (dirty)' if stamp.dirty else ''}  {stamp.commit}"),
        ("branch", stamp.branch or "-"),
        ("flow", stamp.flow),
        ("org shape", stamp.org_shape or "-"),
        ("org release", stamp.org_release or "-"),
        ("org id", stamp.original_org_id or "-"),
        ("started", stamp.started_at or "-"),
        ("stamped", stamp.stamped_at or "-"),
        ("flags on", ", ".join(on) or "-"),
    ]
    lines = [f"{k:<12}{v}" for k, v in rows]
    lines += [f"note: {n}" for n in stamp.notes]
    return "\n".join(lines)


def _read(args) -> int:
    stamps = org.read_stamps(args.target_org, args.record)
    if args.json:
        objs = [s.to_json_obj() for s in stamps]
        print(json.dumps(objs if args.record == "all" else objs[0], indent=2, default=str))
    else:
        print("\n\n".join(_table(s) for s in stamps))
    return 0


def _write(args) -> int:
    custom = collect.load_custom_from_file(args.flags_from) if args.flags_from else None
    api_version = args.api_version
    stamp = collect.collect_stamp(
        args.repo_root, args.target_org, flow=args.flow, custom=custom, org_shape=args.org_shape,
        api_version=api_version, offline=args.dry_run,
    )
    api_version = api_version or stamp.toolchain.get("api_version")
    if args.dry_run:
        plan = org.plan_write(stamp, latest=not args.history_only, record_name=args.record_name)
        print(json.dumps(plan.payload, indent=2))
        for name, xml in plan.records.items():
            print(f"\n--- {name}.md-meta.xml ---\n{xml}")
        _maybe_out(args, plan.payload)
        return 0
    if not api_version:
        raise BuildStampError("no API version: pass --api-version or run from a project with sfdx-project.json")
    result = org.write_stamp(stamp, args.target_org, api_version, latest=not args.history_only,
                             record_name=args.record_name)
    _maybe_out(args, result.payload)
    print(f"wrote {', '.join(result.record_names)}; read-back: {result.verdict}")
    for d in result.diffs:
        print(f"  {d}")
    if result.verdict == org.MATCH:
        return 0
    if result.verdict == org.MISMATCH or args.strict:
        return 1
    return 2


def _maybe_out(args, payload) -> None:
    if args.out:
        with open(args.out, "w", encoding="utf-8") as f:
            json.dump(payload, f, indent=2)
            f.write("\n")


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="python -m scripts.build_stamp", description=__doc__.split("\n")[0])
    sub = p.add_subparsers(dest="command", required=True)
    r = sub.add_parser("read", help="show build stamps from an org")
    r.add_argument("--target-org", required=True, help="sf username or alias")
    r.add_argument("--record", default=record.LATEST, help="Latest (default), all, or a record name")
    r.add_argument("--json", action="store_true")
    w = sub.add_parser("write", help="collect, deploy and read back a stamp")
    w.add_argument("--target-org", required=True, help="sf username or alias")
    w.add_argument("--flow", default="manual", help="CCI flow name recorded in the stamp")
    w.add_argument("--flags-from", help="cumulusci.yml whose project.custom becomes the payload flags")
    w.add_argument("--dry-run", action="store_true", help="print payload and XML; no org call")
    w.add_argument("--out", help="also write the payload JSON here")
    w.add_argument("--strict", action="store_true", help="exit 1 instead of 2 when read-back is unverified")
    w.add_argument("--history-only", action="store_true", help="write the history record, leave Latest alone")
    w.add_argument("--org-shape", help="org definition config name")
    w.add_argument("--api-version", help="source API version (default: sfdx-project.json)")
    w.add_argument("--record-name", help="history record name override")
    w.add_argument("--repo-root", default=".", help="repository to read git state from (default: cwd)")
    return p


def main(argv: Optional[List[str]] = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return _read(args) if args.command == "read" else _write(args)
    except BuildStampError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    except Exception as exc:  # noqa: BLE001 - an unexpected response shape is an error line, not a traceback
        print(f"error: unexpected {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
