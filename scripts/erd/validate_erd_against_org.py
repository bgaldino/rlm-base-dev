#!/usr/bin/env python3
"""
Validate ERD data (docs/erds/erd-data.json) against a live Salesforce org.

Uses `sf sobject describe` to fetch real metadata for each object in the ERD,
then compares fields and relationships against what's documented. Produces a
gap report showing missing fields, extra fields, and missing relationships.

Prerequisites:
    - sf CLI authenticated to the target org (`sf org login web --alias <alias>`)
    - The target org must be set as default or passed via --org

Usage:
    python scripts/erd/validate_erd_against_org.py --org beta
    python scripts/erd/validate_erd_against_org.py --org beta --objects PriceBookRateCard,RateCard
    python scripts/erd/validate_erd_against_org.py --org beta --domain "Rate Management"
    python scripts/erd/validate_erd_against_org.py --org beta --patch  # auto-patch erd-data.json
    python scripts/erd/validate_erd_against_org.py --org beta --report /tmp/erd-validation.md

Options:
    --org ALIAS           Target org alias (required)
    --objects OBJ,OBJ     Comma-separated list of objects to validate (default: all)
    --domain DOMAIN       Only validate objects in this domain
    --patch               Auto-patch erd-data.json with discovered fields/relationships
    --add-objects OBJ,OBJ Describe these objects in the org and add them to the ERD
                          (needs --add-domain); writes erd-data.json and the shards
    --add-domain DOMAIN   ERD domain label for --add-objects, e.g.
                          "Transaction Management (Core Object)"
    --report PATH         Write markdown gap report to file
    --verbose             Show per-object detail during scan, including each drifted field
    --concurrency N       Parallel describe calls (default: 4; see "Describe failures")
    --attempts N          Describe attempts per object before it counts as errored (default: 3)
    --timeout SECONDS     Timeout for one describe call (default: 60)
    --include-custom      Include custom fields (any __c suffix). Default
                          behavior strips ALL custom fields so the ERD
                          reflects only the canonical Revenue Cloud schema.
    --help                Show this help

Describe failures:
    An object counts as "not found" only when `sf sobject describe --json` fails with the
    platform's own answer that the type does not exist: an error named NOT_FOUND or
    INVALID_TYPE, or the message "The requested resource does not exist" (the REST describe
    404). Every other failure (the timeout, a dropped connection, output that is not JSON,
    any other error) is retried with a short backoff, and an object that still fails is
    listed as errored, separately from the objects not found. Any errored object makes the
    run exit 1, and with --patch nothing is written: a describe that did not answer is not
    evidence that an object is absent. Each describe is its own `sf` (Node) process; 4 (down
    from 10) is the default because many at once are more likely to time out [inferred: not
    measured]. Raise it on a fast machine; an errored object tells you to lower it.
    Before the scan one describe of Account must succeed: an org that reads it as not found (sf
    apiVersion above the org's, a user who cannot read objects) aborts the run at once with exit 1
    instead of reporting every object as absent. A login error named in sf_describe.FATAL_NAMES
    (INVALID_SESSION_ID, NamedOrgNotFound, NoOrgFound, NoAuthInfoFound) is not retried, and after
    the first one no further sf call is made against that org (beyond describes already in
    flight), so a session that expires mid-scan marks the remaining objects errored without a call
    each; any other failure of the Account canary aborts after the retries. Which of those names sf
    reports for an expired login is [Open: check by running the validator against an org whose
    login has expired].
    The not-found strings come from the sf CLI's describe path (plugin-schema calls jsforce,
    which names its error after the REST errorCode) [Measured: 2026-11-29, 264, fresh default
    build: a made-up type and the gated AssetTag both exit 1 with name NOT_FOUND, message "The
    requested resource does not exist", context SObjectDescribe], and a user without read access
    to an object got NOT_FOUND from `sf sobject describe` [Measured: 2026-11-19, 264, scratch,
    one org; skills/decision-tables/references/refresh-permissions.md].

What a live reconcile records, and so who must run it:
    relationshipType  Master-Detail from the describe's `cascadeDelete: true`; Lookup for a nillable
                      reference. A required reference with a field-level `cascadeDelete: false`
                      keeps the ERD value (the field-level flag was false on every reference,
                      master-detail-like ones included) [Measured: 2026-11-29, 264, fresh default
                      build; scripts/erd/erd_reconcile.py desired()]. A new required reference gets
                      no relationshipType [Repo: erd_reconcile.new_reference_type]; its row in
                      `relationships` still reads `lookup`, the default for any untyped reference
                      field.
    Create / Update   from the describe's `createable` / `updateable` / `nillable`
    Nillable          [Repo: scripts/erd/erd_reconcile.py ADJUDICATED]. Describe reports
                      createable and updateable for the running user, field-level security
                      included [inferred: platform describe semantics, not measured here].
    not found         also follows the running user: a user without read access to an object
                      got NOT_FOUND (see "Describe failures").
    So run a reconcile as a System Administrator on a full build of the release; run as a
    restricted user it records that user's access as schema. An object gated by an org
    setting carries `gatedBy` (and a `note`) in its ERD entry and is reported as absent as
    expected, not as missing [Repo: this file, diff_object].
"""

import argparse
import json
import os
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Set, Tuple

import erd_reconcile  # sibling module: what an org says about a field the ERD already has
import erd_shards  # sibling module: writes erd-data.json and the per-domain shards
import sf_describe  # sibling module: one describe, not found vs errored
from sf_describe import (  # noqa: E402,F401  (re-exported: the tests and callers use these names)
    BACKOFF_SECONDS, DEFAULT_ATTEMPTS, DEFAULT_CONCURRENCY, DEFAULT_TIMEOUT, ERRORED,
    EXPECTED_ABSENT, NOT_FOUND, NOT_FOUND_MESSAGES, NOT_FOUND_NAMES, OK, DescribeError,
    DescribeFatal, check_org, classify_describe, describe_sobject, is_not_found)


# ── Domain color mapping (must match build_erds.py / erd-data.json) ──────────
DOMAIN_MAP = {
    "Product Catalog Management": {"short": "PCM", "color": "#42a5f5"},
    "Product Catalog Management (Core Object)": {"short": "PCM", "color": "#42a5f5"},
    "Salesforce Pricing": {"short": "Pricing", "color": "#ab47bc"},
    "Rate Management": {"short": "Rates", "color": "#ec407a"},
    "Product Configurator": {"short": "Configurator", "color": "#26c6da"},
    "Configurator": {"short": "Configurator", "color": "#26c6da"},
    "Transaction Management": {"short": "Transactions", "color": "#ffa726"},
    "Transaction Management (Core Object)": {"short": "Transactions", "color": "#ffa726"},
    "Advanced Approvals": {"short": "Approvals", "color": "#8d6e63"},
    "Approvals": {"short": "Approvals", "color": "#8d6e63"},
    "Dynamic Revenue Orchestrator": {"short": "DRO", "color": "#66bb6a"},
    "Usage Management": {"short": "Usage", "color": "#5c6bc0"},
    "Usage Management (Core Object)": {"short": "Usage", "color": "#5c6bc0"},
    "Billing": {"short": "Billing", "color": "#ef5350"},
    "Billing (Core Object)": {"short": "Billing", "color": "#ef5350"},
    "Contracts & CLM": {"short": "Contracts", "color": "#14b8a6"},
}

# Fields to always skip (system/audit fields not useful in ERD)
SYSTEM_FIELDS = {
    "Id", "IsDeleted", "CreatedDate", "CreatedById", "LastModifiedDate",
    "LastModifiedById", "SystemModstamp", "LastActivityDate", "OwnerId",
    "RecordTypeId", "CurrencyIsoCode",
}

# The snapshot extractor (schema_diff/extract_schema.py) also drops these two, so a snapshot cannot say
# whether an object has them. A live describe can, and still reports an ERD claim the org lacks.
SNAPSHOT_BLIND_FIELDS = {"LastViewedDate", "LastReferencedDate"}


@dataclass
class FieldInfo:
    """Metadata about a single field from the org."""
    name: str
    type: str
    label: str
    reference_to: List[str]
    relationship_name: Optional[str]
    nillable: bool
    updateable: bool
    custom: bool
    namespace: Optional[str] = None
    cascade_delete: Optional[bool] = None  # master-detail marker; None when the source lacks it


@dataclass
class ObjectDiff:
    """Diff between ERD and org for a single object."""
    object_name: str
    domain: str
    org_exists: bool = True
    # OK, NOT_FOUND (the org says the type does not exist), EXPECTED_ABSENT (not found, and the
    # ERD entry names the org setting that gates it in `gatedBy`), or ERRORED (no answer).
    status: str = OK
    fields_in_org_not_erd: List[FieldInfo] = field(default_factory=list)
    fields_in_erd_not_org: List[str] = field(default_factory=list)
    rels_in_org_not_erd: List[FieldInfo] = field(default_factory=list)
    rels_in_erd_not_org: List[Tuple[str, str]] = field(default_factory=list)
    # [(field, {attr: (erd value, org value)})] for fields the ERD already has (erd_reconcile)
    field_drift: List[Tuple[str, dict]] = field(default_factory=list)
    # [(ERD key, platform spelling)] for field keys whose casing differs
    field_case: List[Tuple[str, str]] = field(default_factory=list)
    erd_field_count: int = 0
    org_field_count: int = 0
    error: Optional[str] = None
    # Platform spelling when it differs from the ERD key. Object describe is
    # case-insensitive, so without this a wrong-cased key reads as "present".
    canonical_name: Optional[str] = None


def parse_org_fields(describe_result: dict, skip_custom: bool = True) -> List[FieldInfo]:
    """Parse field metadata from a describe result.

    By default skips ALL custom fields (anything ending in ``__c``). The ERD
    represents the canonical Revenue Cloud schema, so custom fields deployed
    by the project itself (e.g. ``RLM_*__c``) or any managed package
    (``namespace__Field__c``) must NOT leak in. Pass ``skip_custom=False``
    only for project-internal tooling that needs to see custom additions.
    """
    fields = []
    for f in describe_result.get("fields", []):
        name = f["name"]
        # Skip system fields
        if name in SYSTEM_FIELDS:
            continue
        # Detect custom fields (bare or managed) and skip when requested
        custom = name.endswith("__c")
        namespace = None
        if custom and "__" in name[:-3]:
            parts = name.split("__")
            if len(parts) >= 3:
                namespace = parts[0]
        if custom and skip_custom:
            continue

        ref_to = f.get("referenceTo", [])
        rel_name = f.get("relationshipName")

        fields.append(FieldInfo(
            name=name,
            type=f.get("type", ""),
            label=f.get("label", ""),
            reference_to=ref_to if ref_to else [],
            relationship_name=rel_name,
            nillable=f.get("nillable", True),
            updateable=f.get("updateable", True),
            custom=custom,
            namespace=namespace,
            cascade_delete=f.get("cascadeDelete"),
        ))
    return fields


def diff_object(
    object_name: str,
    erd_obj: dict,
    org_alias: str,
    erd_relationships: List[dict],
    skip_custom: bool = True,
    describe_fn=None,
    blind_fields: frozenset = frozenset(),
) -> ObjectDiff:
    """Compare a single object between ERD and org (`describe_fn(org, name)` replaces the live
    describe, e.g. with a committed snapshot). `describe_fn` returns the describe, None for an
    object the source does not have, or raises DescribeError when it could not tell."""
    domain = erd_obj.get("domain", "Unknown")
    diff = ObjectDiff(object_name=object_name, domain=domain)

    erd_fields = erd_obj.get("fields", {})
    diff.erd_field_count = len(erd_fields)
    erd_field_names = {k.lower(): k for k in erd_fields}

    # Describe from org
    try:
        describe = (describe_fn or describe_sobject)(org_alias, object_name)
    except DescribeError as e:
        diff.org_exists, diff.status = False, ERRORED
        diff.error = f"Could not describe {object_name}: {e}"
        return diff
    if describe is None:
        diff.org_exists = False
        if erd_obj.get("gatedBy"):
            diff.status = EXPECTED_ABSENT
            diff.error = f"{object_name} is not in this org; expected: gated by {erd_obj['gatedBy']}"
        else:
            diff.status = NOT_FOUND
            diff.error = f"{object_name} does not exist in this org (describe: not found)"
        return diff

    if describe.get("name") and describe["name"] != object_name:
        diff.canonical_name = describe["name"]

    org_fields = parse_org_fields(describe, skip_custom=skip_custom)
    diff.org_field_count = len(org_fields)

    org_field_map = {f.name.lower(): f for f in org_fields}

    # Fields in org but not in ERD
    for f in org_fields:
        if f.name.lower() not in erd_field_names:
            if f.reference_to:
                diff.rels_in_org_not_erd.append(f)
            else:
                diff.fields_in_org_not_erd.append(f)

    # Fields in ERD but not in org
    for erd_name in erd_fields:
        if (erd_name.lower() not in org_field_map and erd_name not in SYSTEM_FIELDS
                and erd_name not in blind_fields):
            diff.fields_in_erd_not_org.append(erd_name)

    # Fields both sides have: a wrong type / relationshipName / refersTo / flag survives --patch's
    # add-only branches, so it is reported here and corrected by erd_reconcile.
    raw_fields = {f["name"].lower(): f for f in describe.get("fields", [])}
    for fname in erd_fields:
        raw = raw_fields.get(fname.lower())
        if raw is not None:
            if raw["name"] != fname:
                diff.field_case.append((fname, raw["name"]))
            want = erd_reconcile.desired(erd_fields[fname], erd_reconcile.org_view(raw))
            if want:
                diff.field_drift.append(
                    (fname, {k: (erd_fields[fname].get(k), v) for k, v in want.items()}))

    # Check relationships: ERD says source -> target, does org confirm?
    erd_rels_out = [r for r in erd_relationships if r["source"] == object_name]
    for rel in erd_rels_out:
        field_name = rel.get("field", "")
        if field_name and field_name.lower() not in org_field_map:
            diff.rels_in_erd_not_org.append((field_name, rel["target"]))

    return diff


def link_new_objects(erd_data: dict, new_names: set = None) -> int:
    """Add the relationship rows touching `new_names` that are missing: the new objects' own
    reference fields and existing objects' fields that point at them. `None` means every
    object (a backfill). Every target of a polymorphic field is linked; targets must exist in the
    ERD. Returns rows added; a second run adds 0."""
    objects, rels = erd_data["objects"], erd_data["relationships"]
    seen = {(r["source"], r["target"], r.get("field", "")) for r in rels}
    added = 0
    for name, obj in objects.items():
        for fname, f in obj["fields"].items():
            targets = f.get("refersTo") or []
            if isinstance(targets, str):  # a polymorphic field's targets are comma-joined
                targets = [t.strip() for t in targets.split(",")]
            for target in targets:
                if (new_names is None or name in new_names or target in new_names) and target in objects \
                        and (name, target, fname) not in seen:
                    seen.add((name, target, fname))
                    rels.append({"source": name, "target": target, "field": fname,
                                 "type": f.get("relationshipType", "lookup").lower()})
                    added += 1
    return added


def build_object_entries(erd_data: dict, describes: Dict[str, dict], domain: str,
                         skip_custom: bool = True) -> Tuple[int, int]:
    """Add whole objects, from org describes, to `erd_data`. Returns (objects, relationships).

    `describes` maps a requested name to its describe result; the entry is keyed by the
    describe's canonical `name`, never the spelling that was asked for.
    """
    short = DOMAIN_MAP.get(domain, {}).get("short")
    if short is None:
        raise ValueError(f"unknown ERD domain {domain!r}; known: {sorted(DOMAIN_MAP)}")
    objects, rels = erd_data["objects"], erd_data["relationships"]
    entries = {}
    for describe in describes.values():
        name = describe["name"]
        if name in objects:
            raise ValueError(f"{name} is already in the ERD; use --objects/--patch to refresh it")
        fields = {}
        for fi in parse_org_fields(describe, skip_custom=skip_custom):
            entry = {"description": fi.label or "", "type": fi.type or "string"}
            if fi.reference_to:
                entry["refersTo"] = ", ".join(sorted(fi.reference_to))
                if fi.relationship_name:  # a describe null means no traversal name; the schema wants a string
                    entry["relationshipName"] = fi.relationship_name
                rel = erd_reconcile.new_reference_type(fi.cascade_delete, fi.nillable)
                if rel:
                    entry["relationshipType"] = rel
            fields[fi.name] = entry
        entries[name] = {"domain": domain, "domainShort": short,
                         "isStandard": "(Core Object)" in domain, "fields": fields}
    objects.update(entries)
    return len(entries), link_new_objects(erd_data, set(entries))


def patch_erd(erd_data: dict, diffs: List[ObjectDiff]) -> Tuple[int, int, int]:
    """Apply org discoveries back into erd-data.json. Returns (fields_added, rels_added, fields_removed)."""
    objects = erd_data["objects"]
    relationships = erd_data["relationships"]

    fields_added = 0
    fields_removed = 0
    patched = set()

    for diff in diffs:
        if not diff.org_exists or diff.error:
            continue
        if diff.object_name not in objects:  # new objects go through --add-objects
            continue
        obj_fields = objects[diff.object_name]["fields"]

        # Add missing reference fields (relationships)
        for f in diff.rels_in_org_not_erd:
            if f.name not in obj_fields:
                obj_fields[f.name] = {
                    "description": f.label or "",
                    "type": "reference",
                    "refersTo": ", ".join(sorted(f.reference_to)),
                }
                if f.relationship_name:
                    obj_fields[f.name]["relationshipName"] = f.relationship_name
                rel = erd_reconcile.new_reference_type(f.cascade_delete, f.nillable)
                if rel:
                    obj_fields[f.name]["relationshipType"] = rel
                fields_added += 1
                patched.add(diff.object_name)

        # Add missing data fields
        for f in diff.fields_in_org_not_erd:
            if f.name not in obj_fields:
                entry = {
                    "description": f.label or "",
                    "type": f.type or "string",
                }
                obj_fields[f.name] = entry
                fields_added += 1

    # Link the patched objects' reference fields, and any pointing at them
    rels_added = link_new_objects(erd_data, patched)

    # Update stats
    total_fields = sum(len(o.get("fields", {})) for o in objects.values())
    erd_data["stats"] = {
        "totalObjects": len(objects),
        "totalRelationships": len(relationships),
        "totalFields": total_fields,
        "domains": sorted(set(o.get("domain", "Unknown") for o in objects.values())),
    }

    return fields_added, rels_added, fields_removed


def patch_drift(erd_data: dict, diffs: List[ObjectDiff]) -> int:
    """Correct fields the ERD already had that disagree with the org (type, properties flags,
    refersTo, relationshipName, relationshipType) and resync `relationships`. Returns fields corrected."""
    drift = [(d.object_name, fname, changes) for d in diffs
             if d.org_exists and not d.error and d.object_name in erd_data["objects"]
             for fname, changes in d.field_drift]
    n = erd_reconcile.apply_drift(erd_data, drift)
    n += erd_reconcile.rename_fields(erd_data, [(d.object_name, old, new) for d in diffs
                                                if d.org_exists and not d.error
                                                and d.object_name in erd_data["objects"]
                                                for old, new in d.field_case])
    erd_data["stats"] = erd_shards.stats_for(erd_data)
    return n


def verbose_status(d: ObjectDiff) -> str:
    if d.status == ERRORED:
        return f"ERROR - {d.error}"
    if d.status == NOT_FOUND:
        return "NOT FOUND"
    if d.status == EXPECTED_ABSENT:
        return "ABSENT (expected: gatedBy)"
    gaps = len(d.fields_in_org_not_erd) + len(d.rels_in_org_not_erd)
    parts = ([f"+{gaps} missing"] if gaps else []) + (
        [f"{len(d.field_drift)} drifted"] if d.field_drift else [])
    return ", ".join(parts) or "OK"


def drift_rows(d: ObjectDiff) -> List[Tuple[str, str, object, object]]:
    """(field, attribute, ERD value, org value) for each disagreeing attribute, sorted."""
    return [(fname, attr, erd_v, org_v)
            for fname, changes in sorted(d.field_drift, key=lambda x: x[0])
            for attr, (erd_v, org_v) in sorted(changes.items())]


def _cell(value) -> str:
    if value is None or value == "" or value == {}:
        return "(none)"
    text = json.dumps(value, ensure_ascii=False) if isinstance(value, dict) else str(value)
    return text.replace("|", "\\|").replace("\n", " ")


def generate_report(diffs: List[ObjectDiff]) -> str:
    """Generate a markdown gap report."""
    lines = [
        "# ERD Validation Report",
        f"",
        f"Generated: {time.strftime('%Y-%m-%d %H:%M:%S')}",
        "",
    ]

    # Summary stats
    total_objs = len(diffs)
    missing_objs = sum(1 for d in diffs if d.status == NOT_FOUND)
    gated_objs = sum(1 for d in diffs if d.status == EXPECTED_ABSENT)
    errored_objs = sum(1 for d in diffs if d.status == ERRORED)
    total_drift = sum(len(d.field_drift) for d in diffs)
    objs_with_gaps = sum(1 for d in diffs if d.org_exists and (
        d.fields_in_org_not_erd or d.rels_in_org_not_erd))
    total_missing_fields = sum(len(d.fields_in_org_not_erd) for d in diffs)
    total_missing_rels = sum(len(d.rels_in_org_not_erd) for d in diffs)
    total_extra_erd = sum(len(d.fields_in_erd_not_org) for d in diffs)

    lines.extend([
        "## Summary",
        "",
        f"| Metric | Count |",
        f"|--------|-------|",
        f"| Objects validated | {total_objs} |",
        f"| Objects not found in org | {missing_objs} |",
        f"| Objects absent as expected (gated by an org setting) | {gated_objs} |",
        f"| Objects that could not be described (errored) | {errored_objs} |",
        f"| Existing ERD fields whose metadata disagrees with the org | {total_drift} |",
        f"| Objects with field gaps | {objs_with_gaps} |",
        f"| Fields in org missing from ERD | {total_missing_fields} |",
        f"| Relationships in org missing from ERD | {total_missing_rels} |",
        f"| ERD fields not found in org | {total_extra_erd} |",
        "",
    ])

    errored = [d for d in diffs if d.status == ERRORED]
    if errored:
        lines.extend([
            "## Objects That Could Not Be Described",
            "",
            "The describe failed after every retry (timeout, connection, unparseable output or",
            "another error), so this run says nothing about them. Rerun; `--patch` writes nothing",
            "while any object is listed here.",
            "",
        ])
        for d in sorted(errored, key=lambda x: x.object_name):
            lines.append(f"- `{d.object_name}` ({d.domain}): {d.error}")
        lines.append("")

    # Objects not found in org
    not_found = [d for d in diffs if d.status == NOT_FOUND]
    if not_found:
        lines.extend([
            "## Objects Not Found in Org",
            "",
            "The org answered that these `erd-data.json` objects do not exist (NOT_FOUND /",
            "INVALID_TYPE). They may need a license, a permission or a feature, or the running",
            "user may lack read access to them.",
            "",
        ])
        for d in sorted(not_found, key=lambda x: x.object_name):
            lines.append(f"- `{d.object_name}` ({d.domain})")
        lines.append("")

    gated = [d for d in diffs if d.status == EXPECTED_ABSENT]
    if gated:
        lines.extend([
            "## Objects Absent as Expected",
            "",
            "Not found, and the ERD entry records the org setting that gates them (`gatedBy`).",
            "",
        ])
        for d in sorted(gated, key=lambda x: x.object_name):
            lines.append(f"- `{d.object_name}` ({d.domain}): {d.error.split('expected: ', 1)[-1]}")
        lines.append("")

    # Per-object gaps (only objects with issues)
    gaps = [d for d in diffs if d.org_exists and (
        d.fields_in_org_not_erd or d.rels_in_org_not_erd or d.fields_in_erd_not_org
        or d.field_drift or d.field_case)]

    if gaps:
        lines.extend([
            "## Per-Object Gaps",
            "",
        ])

        for d in sorted(gaps, key=lambda x: (-len(x.rels_in_org_not_erd) - len(x.fields_in_org_not_erd), x.object_name)):
            lines.append(f"### {d.object_name}")
            lines.append(f"Domain: {d.domain} | ERD fields: {d.erd_field_count} | Org fields: {d.org_field_count}")
            lines.append("")

            if d.rels_in_org_not_erd:
                lines.append("**Relationships in org, missing from ERD:**")
                lines.append("")
                lines.append("| Field | Type | References |")
                lines.append("|-------|------|------------|")
                for f in sorted(d.rels_in_org_not_erd, key=lambda x: x.name):
                    refs = ", ".join(f.reference_to) if f.reference_to else "?"
                    lines.append(f"| `{f.name}` | {f.type} | {refs} |")
                lines.append("")

            if d.fields_in_org_not_erd:
                lines.append(f"**Data fields in org, missing from ERD ({len(d.fields_in_org_not_erd)}):**")
                lines.append("")
                # Group by type
                by_type = {}
                for f in d.fields_in_org_not_erd:
                    by_type.setdefault(f.type, []).append(f)
                for t in sorted(by_type):
                    names = ", ".join(f"`{f.name}`" for f in sorted(by_type[t], key=lambda x: x.name))
                    lines.append(f"- *{t}*: {names}")
                lines.append("")

            if d.fields_in_erd_not_org:
                lines.append(f"**ERD fields not found in org ({len(d.fields_in_erd_not_org)}):**")
                lines.append("")
                for name in sorted(d.fields_in_erd_not_org):
                    lines.append(f"- `{name}`")
                lines.append("")

            if d.field_drift:
                lines.append(f"**ERD fields whose metadata disagrees with the org ({len(d.field_drift)}):**")
                lines.append("")
                lines.append("| Field | Attribute | ERD value | Org value |")
                lines.append("|-------|-----------|-----------|-----------|")
                for fname, attr, erd_v, org_v in drift_rows(d):
                    lines.append(f"| `{fname}` | {attr} | {_cell(erd_v)} | {_cell(org_v)} |")
                lines.append("")

            if d.field_case:
                lines.append(f"**ERD field keys whose casing differs from the platform ({len(d.field_case)}):**")
                lines.append("")
                for old, new in sorted(d.field_case):
                    lines.append(f"- `{old}` -> `{new}`")
                lines.append("")

    # Clean objects
    clean = [d for d in diffs if d.org_exists and not (
        d.fields_in_org_not_erd or d.rels_in_org_not_erd or d.fields_in_erd_not_org
        or d.field_drift or d.field_case)]
    if clean:
        lines.extend([
            f"## Complete Objects ({len(clean)})",
            "",
            "These objects have no gaps between ERD and org:",
            "",
        ])
        for d in sorted(clean, key=lambda x: x.object_name):
            lines.append(f"- `{d.object_name}` ({d.erd_field_count} fields)")
        lines.append("")

    return "\n".join(lines)


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Validate ERD data against a live Salesforce org",
        # The docstring's "Describe failures" and "What a live reconcile records" sections.
        epilog=__doc__[__doc__.index("Describe failures:"):],
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--org", help="Target org alias (required unless --snapshot)")
    parser.add_argument("--snapshot", help="Compare against a committed describe snapshot "
                        "(e.g. scripts/erd/schema_diff/264-schema.json) instead of a live org; "
                        "needs no org and no sf CLI")
    parser.add_argument("--uncovered-file", help="With --snapshot: write the ERD objects the snapshot "
                        "does not cover (their field metadata cannot be adjudicated) to this file")
    parser.add_argument("--objects", help="Comma-separated object names to validate")
    parser.add_argument("--domain", help="Only validate objects in this domain")
    parser.add_argument("--patch", action="store_true", help="Auto-patch erd-data.json")
    parser.add_argument("--add-objects", help="Comma-separated objects to describe and add")
    parser.add_argument("--add-domain", help="ERD domain label for --add-objects")
    parser.add_argument("--report", help="Write markdown report to file")
    parser.add_argument("--verbose", action="store_true",
                        help="Show per-object progress and every drifted field (ERD value -> org value)")
    parser.add_argument("--concurrency", type=int, default=DEFAULT_CONCURRENCY,
                        help=f"Parallel describe calls (default: {DEFAULT_CONCURRENCY})")
    parser.add_argument("--attempts", type=int, default=DEFAULT_ATTEMPTS,
                        help=f"Describe attempts per object before it counts as errored "
                        f"(default: {DEFAULT_ATTEMPTS})")
    parser.add_argument("--timeout", type=int, default=DEFAULT_TIMEOUT,
                        help=f"Seconds allowed for one describe call (default: {DEFAULT_TIMEOUT})")
    parser.add_argument("--include-custom", action="store_true",
                        help="Include custom fields (any __c suffix). Default "
                        "behavior strips ALL custom fields, including project-"
                        "deployed RLM_*__c fields and managed package fields, "
                        "so the ERD reflects only the canonical Revenue Cloud "
                        "schema.")

    args = parser.parse_args(argv)
    if args.concurrency < 1 or args.attempts < 1 or args.timeout < 1:
        parser.error("--concurrency, --attempts and --timeout must be at least 1")
    if not args.org and not args.snapshot:
        parser.error("--org is required unless --snapshot is given")
    if args.uncovered_file and not args.snapshot:
        parser.error("--uncovered-file only applies with --snapshot (a live org is asked about each object)")
    if args.snapshot and (args.add_objects or args.org):
        parser.error("--snapshot reads a committed file: it takes neither --org nor --add-objects")
    skip_custom = not args.include_custom

    # Find repo root (script lives at scripts/erd/, so go up two levels)
    script_dir = Path(__file__).resolve().parent
    repo_root = script_dir.parent.parent
    erd_path = repo_root / "docs" / "erds" / "erd-data.json"

    if not erd_path.exists():
        print(f"ERROR: {erd_path} not found")
        sys.exit(1)

    # Load ERD data
    with open(erd_path) as f:
        erd_data = json.load(f)

    objects = erd_data["objects"]
    relationships = erd_data["relationships"]

    if args.add_objects:
        if not args.add_domain:
            print("ERROR: --add-objects needs --add-domain")
            sys.exit(2)
        try:
            check_org(args.org, args.attempts, args.timeout)
        except DescribeError as e:
            print(f"ERROR: {e}")
            sys.exit(1)
        describes = {}
        for name in (n.strip() for n in args.add_objects.split(",") if n.strip()):
            try:
                describes[name] = describe_sobject(args.org, name, args.attempts, args.timeout)
            except DescribeError as e:
                print(f"ERROR: could not describe {name} in org '{args.org}': {e}")
                sys.exit(1)
            if describes[name] is None:
                print(f"ERROR: {name} does not exist in org '{args.org}' (describe: not found)")
                sys.exit(1)
        n_obj, n_rel = build_object_entries(erd_data, describes, args.add_domain, skip_custom)
        erd_shards.save(erd_data, erd_path, verified={
            "release": erd_data["metadata"].get("release", ""),
            "apiVersion": erd_data["metadata"].get("apiVersion", "")})
        print(f"Added {n_obj} objects and {n_rel} relationships to {erd_path}")
        print("Run `python scripts/erd/build_erds.py` to rebuild the HTML ERD")
        return 0

    # Filter objects
    if args.objects:
        obj_names = [o.strip() for o in args.objects.split(",")]
    elif args.domain:
        obj_names = [name for name, obj in objects.items() if obj.get("domain") == args.domain]
    else:
        obj_names = list(objects.keys())

    def describe_fn(org, name):
        return describe_sobject(org, name, args.attempts, args.timeout)
    source = f"org '{args.org}'"
    if args.snapshot:
        snap = erd_reconcile.load_snapshot_objects(args.snapshot)
        by_lower = {k.lower(): k for k in snap}

        def describe_fn(_org, name):  # a snapshot field dict is a describe field (same keys)
            key = by_lower.get(name.lower())
            return None if key is None else {"name": key, "fields": list(snap[key]["fields"].values())}
        source = f"snapshot {Path(args.snapshot).name}"

    print(f"Validating {len(obj_names)} objects against {source}...")
    print(f"ERD: {len(objects)} objects, {len(relationships)} relationships")
    print()

    # Verify sf CLI is available
    try:
        if not args.snapshot:
            subprocess.run(["sf", "--version"], capture_output=True, timeout=10)
    except FileNotFoundError:
        print("ERROR: sf CLI not found. Install via: npm install -g @salesforce/cli")
        sys.exit(1)
    if not args.snapshot:
        try:
            check_org(args.org, args.attempts, args.timeout)
        except DescribeError as e:
            print(f"ERROR: {e}")
            sys.exit(1)

    # Run describes in parallel
    diffs: List[ObjectDiff] = []
    start_time = time.time()
    completed = 0

    with ThreadPoolExecutor(max_workers=args.concurrency) as executor:
        futures = {}
        for name in obj_names:
            erd_obj = objects.get(name, {})
            future = executor.submit(
                diff_object, name, erd_obj, args.org, relationships, skip_custom, describe_fn,
                frozenset(SNAPSHOT_BLIND_FIELDS) if args.snapshot else frozenset()
            )
            futures[future] = name

        for future in as_completed(futures):
            name = futures[future]
            completed += 1
            try:
                diff = future.result()
            except Exception as e:  # never drop an object: an unexpected failure is an error too
                diff = ObjectDiff(name, objects.get(name, {}).get("domain", "Unknown"),
                                  org_exists=False, status=ERRORED, error=f"{type(e).__name__}: {e}")
            diffs.append(diff)
            if args.verbose or diff.status == ERRORED:
                print(f"  [{completed}/{len(obj_names)}] {name}: {verbose_status(diff)}")
            if args.verbose:
                for fname, attr, erd_v, org_v in drift_rows(diff):
                    print(f"      drift {fname}.{attr}: ERD {_cell(erd_v)} -> org {_cell(org_v)}")
                for old, new in diff.field_case:
                    print(f"      casing {old} -> {new}")

    elapsed = time.time() - start_time
    print(f"\nScanned {len(diffs)} objects in {elapsed:.1f}s")

    # Summary
    missing = sum(1 for d in diffs if d.status == NOT_FOUND)
    gated = sorted(d.object_name for d in diffs if d.status == EXPECTED_ABSENT)
    errored = sorted(d.object_name for d in diffs if d.status == ERRORED)
    with_gaps = sum(1 for d in diffs if d.org_exists and (
        d.fields_in_org_not_erd or d.rels_in_org_not_erd))
    new_fields = sum(len(d.fields_in_org_not_erd) for d in diffs)
    new_rels = sum(len(d.rels_in_org_not_erd) for d in diffs)
    extra_erd = sum(len(d.fields_in_erd_not_org) for d in diffs)

    drifted = sum(len(d.field_drift) for d in diffs)
    drifted_or_cased = drifted + sum(len(d.field_case) for d in diffs)  # what gates and --patch act on
    print(f"  Objects not in {'snapshot' if args.snapshot else 'org'}: {missing}")
    print(f"  Objects absent as expected (gatedBy in the ERD): {len(gated)}"
          + (f" ({', '.join(gated)})" if gated else ""))
    print(f"  Objects that could not be described (errored after {args.attempts} attempt(s)): "
          f"{len(errored)}")
    for d in sorted((d for d in diffs if d.status == ERRORED), key=lambda x: x.object_name):
        print(f"    {d.object_name}: {d.error}")
    print(f"  Fields whose type/flags/relationship metadata disagree with the source: {drifted}")
    print(f"  Objects with gaps: {with_gaps}")
    miscased = [d for d in diffs if d.canonical_name]
    print(f"  ERD field keys whose casing differs from the platform name: "
          f"{sum(len(d.field_case) for d in diffs)}")
    print(f"  ERD object keys whose casing differs from the platform name: {len(miscased)}")
    for d in miscased:
        print(f"    {d.object_name} -> {d.canonical_name}")
    print(f"  Fields in org missing from ERD: {new_fields}")
    print(f"  Relationships in org missing from ERD: {new_rels}")
    print(f"  ERD fields not in org: {extra_erd}")

    # Patch mode. A describe that did not answer is not evidence, so any errored object refuses
    # the whole patch: patching the rest would stamp shards "verified" on a partial reading.
    if args.patch and errored:
        print(f"\nERROR: --patch refused, nothing written: {len(errored)} object(s) could not be "
              f"described: {', '.join(errored)}. Rerun (lower --concurrency or raise --timeout).")
    elif args.patch and (new_fields > 0 or new_rels > 0 or drifted_or_cased > 0):
        print(f"\nPatching {erd_path}...")
        fa, ra, fr = patch_erd(erd_data, diffs)
        fixed = patch_drift(erd_data, diffs)
        print(f"  Corrected {fixed} existing fields")
        # Writes erd-data.json and the per-domain shards; a shard whose objects changed, or whose
        # stamp names another release than the metadata, gets a fresh provenance stamp.
        erd_shards.save(erd_data, erd_path, verified={
            "release": erd_data["metadata"].get("release", ""),
            "apiVersion": erd_data["metadata"].get("apiVersion", "")})
        print(f"  Added {fa} fields, {ra} relationships")
        print(f"  Run `python scripts/erd/build_erds.py` to rebuild the HTML ERD")

    if args.uncovered_file:
        names = erd_reconcile.uncovered(erd_data, snap)
        Path(args.uncovered_file).write_text(
            "\n".join(names) + "\n", encoding="utf-8")
        print(f"\n{len(names)} ERD objects the snapshot does not cover -> {args.uncovered_file}")

    # Report
    if args.report:
        report = generate_report(diffs)
        report_path = repo_root / args.report
        report_path.parent.mkdir(parents=True, exist_ok=True)
        with open(report_path, "w") as f:
            f.write(report)
        print(f"\nReport written to {report_path}")

    # Exit code
    # A snapshot cannot describe every ERD object; --uncovered-file lists them instead of failing.
    # An object absent as expected (gatedBy) does not fail; an errored one always does.
    if errored:
        print(f"\nFAILED: {len(errored)} object(s) errored: {', '.join(errored)}")
        sys.exit(1)
    if (missing > 0 and not args.snapshot) or with_gaps > 0 or miscased or drifted_or_cased > 0:
        sys.exit(1)
    return 0


if __name__ == "__main__":
    sys.exit(main() or 0)
