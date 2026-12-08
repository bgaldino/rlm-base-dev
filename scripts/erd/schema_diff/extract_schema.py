#!/usr/bin/env python3
"""
Extract Revenue Cloud schema from a Salesforce org for cross-release comparison.

Source of object list:
  - Default: reads `docs/erds/erd-data.json` for the canonical RLM object set
  - `--all-objects`: queries `EntityDefinition` via the Tooling API for every
    queryable object in the org (`SELECT QualifiedApiName FROM EntityDefinition
    WHERE IsQueryable = true`)
  - `--objects <file>`: reads object names line-by-line from the file

Source of field metadata:
  - For each object, calls `sf sobject describe --sobject <name>` (NOT
    `FieldDefinition`). This is what populates the per-field `type`,
    `picklistValues`, `referenceTo`, etc. in the output JSON.

Outputs a normalized JSON snapshot that can be diffed between releases (e.g.,
260 vs 262) by `diff_schemas.py`.

Usage:
    python scripts/erd/schema_diff/extract_schema.py --org <alias> \\
        --output scripts/erd/schema_diff/264-schema.json

Use a fresh `prepare_rlm_org` scratch org. Ad-hoc orgs (the old `techido-260`
example) are ruled out for baselines by .cursor/skills/schema-validation/SKILL.md.

KNOWN LIMITATION — this cannot discover objects, only fields.

The default object list comes from `erd-data.json`, so a release diff built from two
default extractions compares the *same key set* on both sides. "Objects added: 0" out
of `diff_schemas.py` is then true by construction and is not evidence that the release
added no objects. `--all-objects` was meant to cover this and does not work: it fails
with EXCEEDED_ID_LIMIT because `EntityDefinition` does not support `queryMore()`.

`describeGlobal` has no such limit and returns **canonical** API names:

    sf sobject list --sobject all --target-org <alias> --json

That distinction matters twice over. Object *describe* is case-insensitive — it accepts
`PriceBookEntry` and answers with `PricebookEntry` — so `validate_erd_against_org.py`
structurally cannot see an ERD object key whose casing is not canonical, and reports it
as present. Only a describeGlobal listing surfaces those. Three such keys are known to
be in `erd-data.json` before the 264 key rename (`PriceBookEntry`, `PriceBook2`,
`PricingAPIExecution`; now `PricebookEntry`, `Pricebook2`, `PricingApiExecution`); because
these snapshots are keyed off the ERD, they inherited that casing and were renamed with it.
A new ERD key is only checked for casing by comparing it with a describeGlobal listing.

Options:
    --org ALIAS         sf CLI target org alias (required)
    --output PATH       Output JSON file path (required)
    --objects FILE      Optional file with object names (one per line); defaults to erd-data.json objects
    --all-objects       Query ALL EntityDefinitions, not just ERD-tracked ones
    --include-custom    Include custom fields (any __c suffix). Default behavior
                        strips ALL custom fields so the schema diff reflects
                        only the canonical Revenue Cloud platform schema.
    --allow-missing     (default) Treat undescribable ERD objects as warnings
                        and exit 0 as long as at least one object was extracted.
                        The shipped ERD list intentionally includes feature-
                        gated objects (e.g. CLM) that a baseline scratch org
                        cannot describe — without this default, the documented
                        release-extraction workflow would always look failed.
    --fail-on-missing   Strict mode — exit 1 if any requested object is not found.
                        Use for CI where partial snapshots aren't OK.
    --concurrency N     Parallel describe calls (default: 4)
    --verbose           Show progress per object

A describe that did not answer (timeout, connection, output that is not JSON) is retried and,
if it still fails, always exits 1 with nothing written, whichever mode: only the platform's
not-found answer counts as missing (scripts/erd/sf_describe.py).
"""

import argparse
import json
import os
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Dict, List, Optional

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from sf_describe import DEFAULT_CONCURRENCY, DescribeError, check_org, describe_sobject  # noqa: E402  (scripts/erd/sf_describe.py)

REPO_ROOT = Path(__file__).resolve().parent.parent.parent.parent
ERD_DATA = REPO_ROOT / "docs" / "erds" / "erd-data.json"

# System fields to exclude from comparison (noise)
SYSTEM_FIELDS = {
    "Id", "IsDeleted", "CreatedDate", "CreatedById", "LastModifiedDate",
    "LastModifiedById", "SystemModstamp", "LastActivityDate", "LastViewedDate",
    "LastReferencedDate",
}


def get_erd_objects() -> list:
    """Load object names from erd-data.json."""
    with open(ERD_DATA) as f:
        data = json.load(f)
    return sorted(data["objects"].keys())


def query_tooling(org_alias: str, soql: str) -> list:
    """Run a Tooling API SOQL query via sf CLI."""
    result = subprocess.run(
        ["sf", "data", "query",
         "--query", soql,
         "--target-org", org_alias,
         "--use-tooling-api",
         "--json"],
        capture_output=True, text=True, timeout=60
    )
    if result.returncode != 0:
        error = result.stderr or result.stdout
        raise RuntimeError(f"Tooling query failed: {error[:500]}")
    data = json.loads(result.stdout)
    records = data.get("result", {}).get("records", [])
    return records


def extract_field_info(field_data: dict) -> dict:
    """Normalize a field describe result into a comparable dict."""
    return {
        "name": field_data["name"],
        "type": field_data.get("type", ""),
        "label": field_data.get("label", ""),
        "length": field_data.get("length", 0),
        "precision": field_data.get("precision", 0),
        "scale": field_data.get("scale", 0),
        "nillable": field_data.get("nillable", False),
        "updateable": field_data.get("updateable", False),
        "createable": field_data.get("createable", False),
        "referenceTo": field_data.get("referenceTo", []),
        "relationshipName": field_data.get("relationshipName"),
        # True for master-detail when reported; a 264 default build reported false on
        # every field, so false does not prove a lookup.
        "cascadeDelete": field_data.get("cascadeDelete"),
        "picklistValues": [
            v["value"] for v in field_data.get("picklistValues", [])
            if v.get("active", True)
        ] if field_data.get("type") in ("picklist", "multipicklist") else [],
        "custom": field_data["name"].endswith("__c"),
    }


def extract_object_schema(org_alias: str, object_name: str,
                          verbose: bool = False,
                          skip_custom: bool = True) -> Optional[dict]:
    """Extract full schema for a single object.

    By default skips ALL custom fields (any ``__c`` suffix). The schema diff
    compares Core Revenue Cloud schema between releases — project-deployed
    custom fields (``RLM_*__c``) and managed package fields would contaminate
    the diff with content unrelated to the platform.
    """
    if verbose:
        print(f"  Describing {object_name}...", flush=True)

    describe = describe_sobject(org_alias, object_name)  # raises DescribeError when no answer
    if describe is None:
        if verbose:
            print(f"    SKIP (not found)", flush=True)
        return None

    fields = {}
    for f in describe.get("fields", []):
        name = f["name"]
        if name in SYSTEM_FIELDS:
            continue
        if skip_custom and name.endswith("__c"):
            continue
        fields[name] = extract_field_info(f)

    return {
        "name": object_name,
        "label": describe.get("label", ""),
        "keyPrefix": describe.get("keyPrefix", ""),
        "queryable": describe.get("queryable", False),
        "createable": describe.get("createable", False),
        "updateable": describe.get("updateable", False),
        "deletable": describe.get("deletable", False),
        "fieldCount": len(fields),
        "fields": fields,
    }


def main():
    parser = argparse.ArgumentParser(description="Extract RLM schema from org")
    parser.add_argument("--org", required=True, help="sf CLI target org alias")
    parser.add_argument("--output", required=True, help="Output JSON path")
    parser.add_argument("--objects", help="File with object names (one per line)")
    parser.add_argument("--all-objects", action="store_true",
                        help="Query ALL objects, not just ERD-tracked")
    parser.add_argument("--verbose", action="store_true")
    parser.add_argument("--concurrency", type=int, default=DEFAULT_CONCURRENCY,
                        help=f"Parallel describe calls (default: {DEFAULT_CONCURRENCY}; "
                             "see scripts/erd/sf_describe.py)")
    parser.add_argument("--include-custom", action="store_true",
                        help="Include custom fields (any __c suffix). "
                        "Default skips ALL custom fields so the diff "
                        "reflects only the canonical Revenue Cloud schema.")
    # Default ERD list now includes feature-gated objects (e.g. CLM,
    # ContractAlertEvaluation) that aren't describable from a baseline
    # scratch org without the corresponding permissions. Treat that as a
    # warning by default so the documented release-extraction workflow
    # produces a useful partial snapshot and still exits 0. Power users who
    # want a strict reproducibility check can opt in with
    # ``--fail-on-missing``.
    miss_group = parser.add_mutually_exclusive_group()
    miss_group.add_argument(
        "--allow-missing",
        action="store_true",
        default=True,
        help="(default) Treat undescribable ERD objects as warnings and exit 0 "
             "as long as at least one object was extracted. Useful when the "
             "default ERD list contains feature-gated objects the target org "
             "doesn't license.",
    )
    miss_group.add_argument(
        "--fail-on-missing",
        action="store_true",
        help="Strict mode — exit 1 if any requested object is not found "
             "(an errored describe always exits 1). Use for CI checks where "
             "partial snapshots aren't acceptable.",
    )
    args = parser.parse_args()
    skip_custom = not args.include_custom
    # --fail-on-missing overrides the default --allow-missing
    fail_on_missing = bool(args.fail_on_missing)

    # Determine object list. Record *how* it was chosen, not just the result: a
    # snapshot enumerated from erd-data.json cannot evidence object additions, and
    # diff_schemas.py has no way to know that from the object list alone.
    if args.objects:
        object_selection = f"--objects {args.objects}"
        with open(args.objects) as f:
            objects = [line.strip() for line in f if line.strip() and not line.startswith("#")]
    elif args.all_objects:
        object_selection = "--all-objects (EntityDefinition)"
        print(f"Querying all EntityDefinitions from {args.org}...")
        records = query_tooling(
            args.org,
            "SELECT QualifiedApiName FROM EntityDefinition WHERE IsQueryable = true ORDER BY QualifiedApiName"
        )
        objects = [r["QualifiedApiName"] for r in records]
        print(f"  Found {len(objects)} queryable objects")
    else:
        object_selection = "erd-data.json"
        objects = get_erd_objects()
        print(f"Using {len(objects)} objects from erd-data.json")
        print("  NOTE: this snapshot cannot evidence object additions or removals — "
              "its key set is the ERD's. See the module docstring.")

    try:
        check_org(args.org)
    except DescribeError as e:
        print(f"  [ERROR] {e}", file=sys.stderr)
        return 1

    # Extract schema for each object
    print(f"Extracting schema from {args.org} ({len(objects)} objects, concurrency={args.concurrency})...")
    schema = {}
    errors = []  # not found: the org says the type does not exist
    failed = []  # errored: the describe did not answer (sf_describe.DescribeError or other)
    start = time.time()

    with ThreadPoolExecutor(max_workers=args.concurrency) as executor:
        futures = {
            executor.submit(extract_object_schema, args.org, obj, args.verbose, skip_custom): obj
            for obj in objects
        }
        for i, future in enumerate(as_completed(futures), 1):
            obj_name = futures[future]
            try:
                result = future.result()
                if result:
                    schema[obj_name] = result
                else:
                    errors.append(obj_name)
            except Exception as e:
                failed.append(f"{obj_name}: {e}")
            if not args.verbose and i % 25 == 0:
                print(f"  {i}/{len(objects)} objects processed...", flush=True)

    elapsed = time.time() - start
    print(f"\nDone in {elapsed:.1f}s")
    print(f"  Extracted: {len(schema)} objects")
    print(f"  Not found: {len(errors)}")
    print(f"  Could not be described (errored): {len(failed)}")
    if errors:
        label = "Failed" if fail_on_missing else "Missing (warning, expected for feature-gated objects)"
        print(f"  {label}: {', '.join(errors[:20])}")
    if failed:
        # Never written: a snapshot would record these live objects as absent.
        print(f"  [ERROR] {len(failed)} describe(s) did not answer; refusing to write a snapshot "
              f"that reads them as missing:", file=sys.stderr)
        for line in sorted(failed):
            print(f"    {line}", file=sys.stderr)
        return 1

    # Guard BEFORE writing so a totally failed extraction never leaves a
    # zero-object snapshot on disk (otherwise the bad artifact can get
    # diffed or committed by accident). Apply the strict / lenient
    # contract here too — see --allow-missing / --fail-on-missing in
    # argparse:
    # - default (allow-missing): success unless we extracted ZERO objects
    # - strict (fail-on-missing): success only when every requested object resolved
    if not schema:
        print(
            "  [ERROR] no objects were extracted; refusing to write empty snapshot.",
            file=sys.stderr,
        )
        return 1
    if fail_on_missing and errors:
        print(
            f"  [ERROR] --fail-on-missing: {len(errors)} object(s) failed to "
            f"describe; refusing to write partial snapshot.",
            file=sys.stderr,
        )
        return 1

    # Build output (we know schema is non-empty and meets the strict contract)
    output = {
        "metadata": {
            "org_alias": args.org,
            "extracted_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "object_count": len(schema),
            "total_fields": sum(obj["fieldCount"] for obj in schema.values()),
            "source": "sf sobject describe",
            "object_selection": object_selection,
        },
        "objects": schema,
    }

    output_path = Path(args.output)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with open(output_path, "w") as f:
        json.dump(output, f, indent=2, sort_keys=True)
    print(f"\nSchema written to {output_path}")
    print(f"  Objects: {output['metadata']['object_count']}")
    print(f"  Fields: {output['metadata']['total_fields']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
