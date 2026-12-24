#!/usr/bin/env python3
"""
Identify and (optionally) remove orphan ERD fields that don't exist in any
queried Salesforce org.

Orphan = a field in `docs/erds/erd-data.json` that does NOT appear in the
target org's `sobject describe` output. These are typically:

1. PDF extraction artifacts — fields like `Invoice.InvoiceLine`, `Invoice.Settled`,
   or `ApprovalSubmission.POST` that the PDF parser captured by mistake. These
   have no description and just a guessed type.

2. Feature-gated fields — fields documented in v260 dev guide that require a
   feature license/org-perm not enabled in the target org. These typically
   have descriptions and may have `refersTo` for relationships.

3. Removed fields — fields that existed in v260 but were deprecated/removed
   in 262.

Without dual-org cross-validation, we cannot distinguish (1) from (2)/(3)
reliably. This utility supports two safety modes:

  --safe-only   Remove only orphans matching the "PDF artifact" pattern
                (empty description AND no refersTo). 100% safe to remove.

  --aggressive  Remove any orphan field. Requires --orgs with two or more
                DISTINCT orgs on the TARGET RELEASE. Do NOT hold the org shape
                constant — prefer COMPLEMENTARY shapes/feature sets.

                Why the release and the shape pull in opposite directions:
                find_orphans() keeps a field when it is present in ANY queried
                org (`present_in_any`, below). Adding an org can therefore only
                ever SHRINK the orphan set — a second org rescues gated fields
                from deletion and can never contribute a new one. So:

                  * Wrong release — actively misleads. A field added in 264 is
                    absent from a 262 org for reasons that have nothing to do
                    with removal, and 262's own extra fields aren't the ERD's
                    subject. Keep the release fixed.
                  * Same shape — adds nothing and reads as if it did. A field
                    gated out of `ent` is absent from both `ent` orgs, so
                    "two orgs agreed" is not corroboration; the second org
                    could not have disagreed. Complementary shapes (ent + pde,
                    features on + off) are what can actually disprove an
                    orphan.

                And note the ceiling on this whole approach: absence is never
                positive evidence of removal, only a failure to contradict it.
                A feature neither org enables looks removed in both, however
                many orgs you add. The release diff has the same ceiling: it
                also lists fields whose feature the target build had off.
                Positive evidence is the platform's schema definitions, or a diff
                removal confirmed as a retirement (the test is in
                skills/schema-validation/references/release-refresh.md). Have one
                of those for EVERY listed field before --aggressive --apply,
                which has no field selector and removes them all; treat org
                absence as a candidate filter, not a verdict.

Usage:
    # Show candidates without modifying anything
    python scripts/erd/cleanup_orphan_erd_fields.py --org <sf_alias> --dry-run

    # Show only the safe-to-remove candidates
    python scripts/erd/cleanup_orphan_erd_fields.py --org <sf_alias> \\
        --safe-only --dry-run

    # Apply safe-only removal
    python scripts/erd/cleanup_orphan_erd_fields.py --org <sf_alias> \\
        --safe-only --apply

    # Cross-validate before aggressive removal. Same release, COMPLEMENTARY shapes.
    # A cross-release pair (an earlier two-org example) makes a field
    # added in the release you did not build look identical to a removed one; a
    # same-shape pair simply cannot disagree, so it corroborates nothing.
    python scripts/erd/cleanup_orphan_erd_fields.py \\
        --orgs rlm-base__264ent,rlm-base__264pde \\
        --aggressive --dry-run

    # NB: the 2026-08-15 264 pass used two orgs, which are BOTH Enterprise.
    # Its orphan verdicts therefore rest on a pair that could not disagree about a
    # shape-gated field. Nothing was deleted on that basis — the 8 fields removed
    # were in the release diff, since confirmed as retired, and the rest were kept and classified —
    # but do not cite that pass as a model for --aggressive --apply.

    # Include custom (__c) fields in the comparison — only when intentionally
    # validating an extended ERD snapshot that contains deployed RLM_*__c or
    # managed-package fields. Default behavior (skipping custom) aligns with
    # the canonical-platform-schema contract documented in AGENTS.md.
    python scripts/erd/cleanup_orphan_erd_fields.py --org <sf_alias> \\
        --include-custom --dry-run

Outputs a candidates.md report listing every orphan and its classification.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Dict, List, Optional, Set, Tuple

import erd_shards  # sibling module: writes erd-data.json and the per-domain shards
from sf_describe import DEFAULT_CONCURRENCY, DescribeError, check_org, describe_sobject  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
ERD_DATA = REPO_ROOT / "docs" / "erds" / "erd-data.json"

# System fields described by every org — should NEVER be in erd-data.json
SYSTEM_FIELDS = {
    "Id", "IsDeleted", "CreatedDate", "CreatedById", "LastModifiedDate",
    "LastModifiedById", "SystemModstamp", "LastActivityDate", "LastViewedDate",
    "LastReferencedDate", "OwnerId", "RecordTypeId", "CurrencyIsoCode",
}


def get_org_fields(org_alias: str, object_name: str,
                   skip_custom: bool = True) -> Optional[Set[str]]:
    """Return the set of field names declared by the org for an object.

    When ``skip_custom`` is True (default), all ``__c``-suffixed fields are
    omitted from the returned set. The ERD is canonical Revenue Cloud
    platform schema; project-deployed (``RLM_*__c``) and managed-package
    fields must not be considered when classifying orphans against the
    default ERD.

    Pass ``skip_custom=False`` (CLI: ``--include-custom``) only for
    project-internal tooling that intentionally wants to consider deployed
    custom fields — e.g. when validating an extended ERD snapshot that
    includes ``RLM_*__c``. See ``AGENTS.md`` for the wider
    custom-fields-excluded contract.

    Returns None if the object doesn't exist in the org (don't treat ERD
    fields as orphans for objects that aren't even in the org). Raises
    DescribeError when the describe did not answer (sf_describe.py): that
    org then has no vote on the object, so main() writes nothing.
    """
    describe = describe_sobject(org_alias, object_name)
    if describe is None:
        return None
    fields = set()
    for f in describe.get("fields", []):
        name = f["name"]
        if skip_custom and name.endswith("__c"):
            continue
        fields.add(name)
    return fields


def collect_org_fields(org_aliases: List[str], object_names: List[str],
                       concurrency: int = DEFAULT_CONCURRENCY, verbose: bool = False,
                       skip_custom: bool = True, errored: Optional[List[str]] = None
                       ) -> Dict[str, Dict[str, Optional[Set[str]]]]:
    """Collect field sets per (org, object) pair.

    ``skip_custom`` is threaded through to :func:`get_org_fields`; see that
    function for the contract. Defaults to True so the orphan workflow stays
    aligned with the canonical-platform-schema rule.

    Returns: { org_alias: { object_name: {field_set} or None } }. A pair whose
    describe errored is left out of its org's map (it has no vote) and is
    appended to ``errored`` as ``"alias/object: reason"``.
    """
    errored = [] if errored is None else errored
    # Plan: parallelize across (org, object) pairs
    result: Dict[str, Dict[str, Optional[Set[str]]]] = {
        alias: {} for alias in org_aliases
    }
    pairs = [(alias, obj) for alias in org_aliases for obj in object_names]
    print(f"Querying {len(pairs)} (org, object) pairs across "
          f"{len(org_aliases)} orgs (concurrency={concurrency}, "
          f"skip_custom={skip_custom})...")
    start = time.time()

    with ThreadPoolExecutor(max_workers=concurrency) as executor:
        futures = {
            executor.submit(get_org_fields, alias, obj, skip_custom): (alias, obj)
            for alias, obj in pairs
        }
        for i, future in enumerate(as_completed(futures), 1):
            alias, obj = futures[future]
            try:
                result[alias][obj] = future.result()
            except Exception as e:  # DescribeError or anything else: not evidence of absence
                print(f"  ERROR {alias}/{obj}: {e}", file=sys.stderr)
                errored.append(f"{alias}/{obj}: {e}")
            if verbose or (i % 50 == 0):
                print(f"  {i}/{len(pairs)} pairs processed...", flush=True)

    elapsed = time.time() - start
    print(f"  Completed in {elapsed:.1f}s")
    return result


def classify_orphan(field_data: dict) -> str:
    """Classify an orphan field.

    Returns one of:
      - 'pdf_artifact'    : empty description + no refersTo (safe to remove)
      - 'documented'      : has a description (legitimate-looking, needs review)
      - 'documented_rel'  : has a refersTo (relationship, needs review)
      - 'malformed'       : couldn't parse the structure

    Safety contract: a field is only ``pdf_artifact`` (auto-removable
    under ``--safe-only``) when it has BOTH an empty description AND no
    ``refersTo``. Relationship orphans (``refersTo`` present) always
    stay in ``documented_rel`` regardless of description — platform-side
    verification is required before removal because relationship
    metadata that ``sf sobject describe`` doesn't surface can mean the
    field exists but is feature-gated, not that it's a PDF artifact.
    """
    if not isinstance(field_data, dict):
        return "malformed"
    desc = (field_data.get("description") or "").strip()
    rt = field_data.get("refersTo")
    if rt:
        return "documented_rel"
    if desc:
        return "documented"
    return "pdf_artifact"


def find_orphans(erd_data: dict, org_data: Dict[str, Dict[str, Optional[Set[str]]]]
                 ) -> List[dict]:
    """Find orphans across all queried orgs.

    A field is an orphan if it appears in the ERD but in NONE of the queried
    orgs (where the object exists in at least one org).

    Returns a list of orphan records:
      [{ object, field, classification, in_org_count, missing_from_org_count }]
    """
    orphans = []
    for obj_name, obj_data in erd_data["objects"].items():
        fields = obj_data.get("fields", {})
        if not isinstance(fields, dict):
            continue

        # Determine which orgs have this object
        org_field_sets = {}
        for alias, alias_data in org_data.items():
            if obj_name in alias_data and alias_data[obj_name] is not None:
                org_field_sets[alias] = alias_data[obj_name]

        if not org_field_sets:
            # Object isn't in any queried org — don't classify as orphan
            continue

        for fname, fdata in fields.items():
            if fname in SYSTEM_FIELDS:
                continue
            # Strip Id suffix for relationship matching (PaymentScheduleId vs PaymentSchedule)
            present_in_any = any(
                fname in fset or
                (fname.endswith("Id") and fname[:-2] in fset) or
                (not fname.endswith("Id") and (fname + "Id") in fset)
                for fset in org_field_sets.values()
            )
            if present_in_any:
                continue

            orphans.append({
                "object": obj_name,
                "field": fname,
                "classification": classify_orphan(fdata),
                "field_data": fdata,
                "missing_from": list(org_field_sets.keys()),
            })

    return orphans


def generate_report(orphans: List[dict], org_aliases: List[str]) -> str:
    """Generate a markdown report of orphan candidates."""
    by_class = {}
    for o in orphans:
        by_class.setdefault(o["classification"], []).append(o)

    lines = [
        "# Orphan ERD Field Candidates",
        "",
        f"Generated: {time.strftime('%Y-%m-%d %H:%M:%S')}",
        f"Orgs queried: {', '.join(org_aliases)}",
        "",
        "## Summary",
        "",
        f"| Classification | Count | Safety |",
        f"|----------------|-------|--------|",
    ]
    safety_map = {
        "pdf_artifact": "Safe to remove",
        "documented": "Review (may be feature-gated)",
        "documented_rel": "Review (relationship may be feature-gated)",
        "malformed": "Review (data quality issue)",
    }
    for cls in ["pdf_artifact", "documented", "documented_rel", "malformed"]:
        count = len(by_class.get(cls, []))
        lines.append(f"| {cls} | {count} | {safety_map[cls]} |")
    lines.append(f"| **Total** | **{len(orphans)}** | |")
    lines.append("")

    # Per-classification detail
    for cls in ["pdf_artifact", "documented", "documented_rel", "malformed"]:
        items = by_class.get(cls, [])
        if not items:
            continue
        lines.extend([
            f"## {cls} ({len(items)})",
            "",
            f"_{safety_map[cls]}_",
            "",
        ])
        # Group by object
        by_object = {}
        for o in items:
            by_object.setdefault(o["object"], []).append(o)
        for obj_name in sorted(by_object):
            lines.append(f"### {obj_name}")
            lines.append("")
            for o in sorted(by_object[obj_name], key=lambda x: x["field"]):
                fd = o["field_data"]
                if isinstance(fd, dict):
                    desc = (fd.get("description") or "").strip()
                    type_ = fd.get("type", "?")
                    rt = fd.get("refersTo", "")
                    suffix = f" -> {rt}" if rt else ""
                    desc_str = f" — {desc[:80]}" if desc else ""
                    lines.append(f"- `{o['field']}` ({type_}){suffix}{desc_str}")
                else:
                    lines.append(f"- `{o['field']}` (malformed: {fd!r})")
            lines.append("")

    return "\n".join(lines)


def apply_removals(erd_data: dict, orphans: List[dict],
                   classes_to_remove: Set[str]) -> Tuple[int, int]:
    """Remove orphans from erd-data.json. Returns (fields_removed, rels_removed)."""
    removed_fields = 0
    removed_rels = 0
    targets = {(o["object"], o["field"]) for o in orphans
               if o["classification"] in classes_to_remove}

    for obj_name, obj_data in erd_data["objects"].items():
        fields = obj_data.get("fields", {})
        if not isinstance(fields, dict):
            continue
        for fname in list(fields.keys()):
            if (obj_name, fname) in targets:
                del fields[fname]
                removed_fields += 1

    # Also remove relationships pointing to removed fields
    rels = erd_data.get("relationships", [])
    new_rels = [
        r for r in rels
        if (r["source"], r.get("field", "")) not in targets
    ]
    removed_rels = len(rels) - len(new_rels)
    erd_data["relationships"] = new_rels

    # Update stats
    total_fields = sum(len(o.get("fields", {})) for o in erd_data["objects"].values())
    erd_data["stats"] = {
        "totalObjects": len(erd_data["objects"]),
        "totalRelationships": len(erd_data["relationships"]),
        "totalFields": total_fields,
        "domains": sorted(set(
            o.get("domain", "Unknown") for o in erd_data["objects"].values()
        )),
    }

    return removed_fields, removed_rels


def main():
    parser = argparse.ArgumentParser(
        description="Identify and clean orphan ERD fields",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--org", help="Single org alias to query")
    parser.add_argument("--orgs",
                        help="Comma-separated org aliases for cross-validation. Same "
                             "release, complementary shapes — same-shape pairs cannot "
                             "disagree about a shape-gated field.")
    parser.add_argument("--safe-only", action="store_true",
                        help="Only act on pdf_artifact orphans (empty description)")
    parser.add_argument("--aggressive", action="store_true",
                        help="Act on all orphan types: --apply removes every orphan listed. Requires --orgs with 2+ distinct "
                             "aliases; confirm each removal against the platform schema definitions, or as a retirement by "
                             "the test in skills/schema-validation/references/release-refresh.md, "
                             "before --apply, since absence is not proof.")
    # --apply and --dry-run are explicitly mutually exclusive. Earlier
    # revisions left both as bare flags, so a user who passed
    # `--apply --dry-run` (e.g. wrapper script that always appends
    # `--dry-run` for safety) would still mutate erd-data.json because only
    # `args.apply` controlled the mutation branch. Reject the combination
    # up-front so the explicit dry-run intent is honored.
    mode_group = parser.add_mutually_exclusive_group()
    mode_group.add_argument("--apply", action="store_true",
                            help="Actually modify erd-data.json (default: dry-run)")
    mode_group.add_argument("--dry-run", action="store_true",
                            help="Don't modify anything (default behavior). "
                                 "Mutually exclusive with --apply.")
    parser.add_argument("--report", default="docs/erds/orphan-candidates.md",
                        help="Output markdown report path (relative to repo root)")
    parser.add_argument("--concurrency", type=int, default=DEFAULT_CONCURRENCY,
                        help=f"Parallel describe calls (default: {DEFAULT_CONCURRENCY}; "
                             "see scripts/erd/sf_describe.py)")
    parser.add_argument(
        "--include-custom",
        action="store_true",
        help="Include custom (__c) fields when reading orgs. Default is to "
             "skip them so orphan classification stays aligned with the "
             "canonical platform schema (see AGENTS.md). Use only when you "
             "intentionally want to consider deployed RLM_*__c or managed-"
             "package fields — e.g. validating an extended ERD snapshot.",
    )
    parser.add_argument("--verbose", action="store_true")
    args = parser.parse_args()

    # Resolve org list
    if args.orgs:
        org_aliases = [a.strip() for a in args.orgs.split(",") if a.strip()]
    elif args.org:
        org_aliases = [args.org]
    else:
        parser.error("--org or --orgs is required")

    if args.aggressive:
        # Count *distinct* aliases. `--orgs a,a` satisfies a length check while giving
        # one org two votes, so a single describe would look like two independent
        # confirmations — and --aggressive deletes fields on the strength of them.
        if len(set(org_aliases)) < 2:
            parser.error(
                "--aggressive requires at least two DISTINCT orgs via --orgs "
                f"(cross-validation); got {len(set(org_aliases))}: "
                f"{','.join(sorted(set(org_aliases))) or '(none)'}. Use the target "
                "release with COMPLEMENTARY shapes (e.g. an ent org plus a pde org) — "
                "orphans are unioned across orgs, so two orgs of the same shape cannot "
                "disagree about a shape-gated field and corroborate nothing. Absence "
                "across orgs is still only a candidate filter, and --apply removes every orphan listed: confirm each against "
                "the platform schema definitions, or as a retirement by the test in "
                "skills/schema-validation/references/release-refresh.md, before --apply."
            )

    if not args.apply:
        args.dry_run = True

    # Load ERD
    if not ERD_DATA.exists():
        print(f"ERROR: {ERD_DATA} not found", file=sys.stderr)
        return 1
    with open(ERD_DATA) as f:
        erd_data = json.load(f)

    object_names = sorted(erd_data["objects"].keys())
    print(f"ERD has {len(object_names)} objects")

    # Query orgs. A canary describe first: an org that reads even Account as not found (sf
    # apiVersion above the org's, a user who cannot read objects) would otherwise give no vote on
    # any object and the run would report zero orphans.
    for alias in org_aliases:
        try:
            check_org(alias)
        except DescribeError as e:
            print(f"ERROR: {e}; nothing written", file=sys.stderr)
            return 1
    errored: List[str] = []
    org_data = collect_org_fields(
        org_aliases, object_names,
        concurrency=args.concurrency, verbose=args.verbose,
        skip_custom=not args.include_custom, errored=errored,
    )

    not_found = {a: sum(1 for v in org_data[a].values() if v is None) for a in org_aliases}
    for alias in org_aliases:
        print(f"  {alias}: {not_found[alias]} of {len(object_names)} objects not found")
    all_missing = [a for a in org_aliases if object_names and not_found[a] == len(object_names)]
    if all_missing:
        print(f"\nERROR: {', '.join(all_missing)} read every object as not found, which means the "
              f"org could not be read, not that the objects are absent; nothing written "
              f"(no report, no removals).", file=sys.stderr)
        return 1

    # A describe that did not answer leaves that org without a vote on the object, so the other
    # orgs alone would decide its orphans: nothing is removed until every pair has answered.
    if errored:
        print(f"\nERROR: {len(errored)} (org, object) describe(s) did not answer; "
              f"nothing written (no report, no removals):",
              file=sys.stderr)
        for line in sorted(errored):
            print(f"  {line}", file=sys.stderr)
        return 1

    # Find orphans
    orphans = find_orphans(erd_data, org_data)
    print(f"\nFound {len(orphans)} orphan field candidates across "
          f"{len(set(o['object'] for o in orphans))} objects")
    by_cls = {}
    for o in orphans:
        by_cls[o["classification"]] = by_cls.get(o["classification"], 0) + 1
    for cls in ["pdf_artifact", "documented", "documented_rel", "malformed"]:
        print(f"  {cls}: {by_cls.get(cls, 0)}")

    # Generate report
    report = generate_report(orphans, org_aliases)
    report_path = REPO_ROOT / args.report
    report_path.parent.mkdir(parents=True, exist_ok=True)
    with open(report_path, "w") as f:
        f.write(report)
    print(f"\nReport written to {report_path}")

    # Apply removals if requested
    if args.apply:
        if args.aggressive:
            classes_to_remove = {"pdf_artifact", "documented", "documented_rel", "malformed"}
        elif args.safe_only:
            classes_to_remove = {"pdf_artifact"}
        else:
            print("\nNo --safe-only or --aggressive specified. Nothing removed.")
            return 0

        # Backup
        backup_path = ERD_DATA.with_suffix(".json.bak")
        with open(backup_path, "w") as f:
            json.dump(erd_data, f, indent=2)
        print(f"Backup written to {backup_path}")

        # Apply
        f_removed, r_removed = apply_removals(erd_data, orphans, classes_to_remove)
        erd_shards.save(erd_data, ERD_DATA)  # erd-data.json plus the per-domain shards

        print(f"\nApplied to {ERD_DATA}:")
        print(f"  Fields removed: {f_removed}")
        print(f"  Relationships removed: {r_removed}")
        print(f"\nNext: re-run validate_erd_against_org.py and build_erds.py")
    else:
        print("\nDry-run mode — no changes made. Use --apply with "
              "--safe-only or --aggressive to remove fields.")

    return 0


if __name__ == "__main__":
    sys.exit(main())
