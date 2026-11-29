#!/usr/bin/env python3
"""erd_reconcile.py - reconcile ERD field metadata with an org describe (live or committed snapshot).

`validate_erd_against_org.py --patch` used to be add-only: a field the ERD already had was never
corrected, so a wrong `type`, `relationshipName`, `refersTo` or flag survived every refresh. This
module is the one place that decides, per field present on both sides, what the org says and what the
ERD must say. The live validator and the offline snapshot check both call it, so the gate and the
repair cannot disagree.

Reconciled from the org (describe vocabulary, one spelling each):
    type              the describe `type` (`dateTime` -> `datetime`, `Boolean` -> `boolean`, ...)
    properties        only the tokens a describe can adjudicate: Create, Update, Nillable. Other tokens
                      (Filter, Group, Sort, idLookup, Autonumber, picklist tokens) have no describe
                      counterpart and are kept as written. Fields with no `properties` stay without, and a
                      field whose last token is removed loses the attribute (never `""`).
    refersTo          the org `referenceTo`, comma-joined and sorted. A polymorphic ERD field keeps
                      the union (`refers_targets`): a build without a feature lists fewer targets,
                      which is not evidence that a target was retired; removal is a hand edit
    relationshipName  the org `relationshipName` of a reference field; an org that reports it null
                      removes the ERD's (no traversal name exists)
    relationshipType  `Lookup` / `Master-Detail`. `cascadeDelete: true` makes a master-detail. A nillable
                      reference is a lookup (a master-detail is never nillable) when the source
                      carries `cascadeDelete` or the ERD's Master-Detail contradicts it; a snapshot
                      field without the flag is otherwise left as it is. A required reference
                      with a field-level `cascadeDelete: false` is NOT evidence of a lookup: the
                      field-level flag was false on every reference of a fresh 264 build (2026-11-29),
                      master-detail-like ones included, so the ERD value is kept. A master-detail is
                      never flattened without evidence. The parent's `childRelationships[].cascadeDelete`
                      is true for those children, but standard lookups such as Task.WhatId cascade too,
                      so it is not used here.
Not reconciled: `description` is documentation prose and no describe field adjudicates it.

    python scripts/erd/erd_reconcile.py normalize   # vocabulary only (no org); rewrites erd-data.json + shards
"""

import re
import sys
from typing import Dict, List, Optional, Tuple

# Spelling variants found in the PDF-derived data -> the one canonical token.
TOKEN_ALIASES = {"createable": "Create", "creatable": "Create", "create": "Create",
                 "updateable": "Update", "update": "Update", "nillable": "Nillable"}
ADJUDICATED = (("Create", "createable"), ("Update", "updateable"), ("Nillable", "nillable"))
NOTE_RE = re.compile(r"^(.*?)\s*\((.+)\)$")
REFERENCE_ATTRS = ("refersTo", "relationshipName", "relationshipType")  # meaningful only on a reference
REL_TYPES = {"lookup": "Lookup", "master-detail": "Master-Detail", "parent-child": "Parent-child"}


# Describe `type` vocabulary: one canonical spelling each (`anyType` is the only camel-case one).
DESCRIBE_TYPES = {t.lower(): t for t in (
    "reference", "string", "picklist", "currency", "datetime", "double", "boolean", "textarea", "int",
    "date", "percent", "address", "phone", "email", "time", "long", "url", "base64", "multipicklist",
    "anyType", "id", "combobox", "encryptedstring", "location", "complexvalue", "json")}


def normalize_type(t):
    """`dateTime` -> `datetime`, `Boolean` -> `boolean`; a value outside the vocabulary is returned unchanged."""
    return DESCRIBE_TYPES.get(t.lower(), t) if isinstance(t, str) else t


def split_properties(text: str) -> Tuple[List[str], Dict[str, str]]:
    """`'Create, Nillable (Available in API version 64.0 and later)'` -> (['Create', 'Nillable'],
    {'Nillable': 'Available in API version 64.0 and later'}): one spelling per flag, prose moved out."""
    tokens, notes = [], {}
    for raw in (text or "").split(","):
        raw = raw.strip()
        if not raw:
            continue
        m = NOTE_RE.match(raw)
        base, note = (m.group(1).strip(), m.group(2).strip()) if m else (raw, None)
        base = TOKEN_ALIASES.get(base.lower(), base)
        if not base:
            continue  # a bare parenthetical names no flag to annotate; an empty token breaks the schema
        if base not in tokens:
            tokens.append(base)
        if note:
            notes[base] = note
    return tokens, notes


def join_properties(tokens: List[str]) -> str:
    return ", ".join(sorted(tokens, key=str.lower))


def org_view(raw: dict) -> dict:
    """The attributes reconciled, from a describe field or a snapshot field (same keys)."""
    return {"type": raw.get("type"), "nillable": bool(raw.get("nillable", True)),
            "updateable": bool(raw.get("updateable", True)), "createable": bool(raw.get("createable", True)),
            "referenceTo": list(raw.get("referenceTo") or []),
            "relationshipName": raw.get("relationshipName"),
            "relationshipNameKnown": "relationshipName" in raw,  # an explicit null clears a stale name
            "cascadeDelete": raw.get("cascadeDelete")}  # None when the source does not carry it


def load_snapshot_objects(path) -> Dict[str, dict]:
    """The `objects` of a committed describe snapshot, with its live overrides merged over it.

    `<release>-schema.json` is a capture of earlier orgs; `<release>-live-overrides.json` (same folder,
    optional) holds the describe fields a later fresh build reported differently or in addition. The
    live describe is ground truth for the release, so an override wins field by field."""
    import json
    from pathlib import Path
    path = Path(path)
    objects = json.loads(path.read_text(encoding="utf-8"))["objects"]
    extra = path.with_name(path.name.replace("-schema.json", "-live-overrides.json"))
    if extra != path and extra.exists():
        for name, fields in json.loads(extra.read_text(encoding="utf-8"))["objects"].items():
            if name not in objects:  # adding an object here would change what counts as uncovered
                raise ValueError(f"{extra.name}: {name} is not in {path.name}; capture it there first")
            objects[name]["fields"].update(fields)
    return objects


def new_reference_type(cascade_delete, nillable) -> Optional[str]:
    """`relationshipType` for a reference the ERD does not have yet: Master-Detail on
    `cascadeDelete: true`, Lookup when nillable (a nillable field is never master-detail), otherwise
    None (omit it: a required reference with a false or missing flag is not evidence of either).
    Unlike `desired()`, a missing flag on a nillable field still gives Lookup: there is no ERD value
    to keep. The edge row in `relationships` defaults an untyped field to `lookup`."""
    if cascade_delete:
        return "Master-Detail"
    if nillable:
        return "Lookup"
    return None


def split_refers(value) -> List[str]:
    if not value:
        return []
    items = value if isinstance(value, list) else value.split(",")
    return [t.strip().rstrip(",") for t in items if t.strip().rstrip(",")]


def refers_targets(erd_targets: List[str], org_targets: List[str]) -> List[str]:
    """The targets `refersTo` must list. A polymorphic field's targets depend on the org's
    features (a build with tax off omits the tax objects), so once the ERD lists more than one
    target, a narrower describe never drops one: keep the sorted union, even when the org names
    a single target (a narrow build can enable just one, which may be new to the ERD). A
    single-target ERD takes the org's list. So a polymorphic `refersTo` is the union of every
    source reconciled against; removing a retired target, or narrowing a list that was wrongly
    polymorphic, is a hand edit. A multi-target list is always sorted, so a rerun is a no-op."""
    if len(erd_targets) > 1:
        return sorted(set(erd_targets) | set(org_targets))
    return sorted(org_targets)


def desired(field: dict, org: dict) -> dict:
    """The field as it must read for `org`: returns the attributes that differ, {attr: new_value}."""
    want = {}
    t = org["type"]
    if t and field.get("type") != t:
        want["type"] = t
    if "properties" in field or "propertyNotes" in field:
        tokens, notes = split_properties(field.get("properties", ""))
        # Notes already moved to `propertyNotes` by an earlier normalize must survive: the clean
        # `properties` no longer carries them, so merge (a note newly found in prose wins).
        notes = {**(field.get("propertyNotes") or {}), **notes}
        for tok, key in ADJUDICATED:
            if org[key] and tok not in tokens:
                tokens.append(tok)
            if not org[key] and tok in tokens:
                tokens.remove(tok)
        props = join_properties(tokens) or None  # no surviving token: drop `properties`, never ""
        if props != (field.get("properties") or None):
            want["properties"] = props
        notes = {k: v for k, v in notes.items() if k in tokens}
        if notes != (field.get("propertyNotes") or {}):
            want["propertyNotes"] = notes
    if org["referenceTo"]:
        refers = ", ".join(refers_targets(split_refers(field.get("refersTo")), org["referenceTo"]))
        if refers != field.get("refersTo"):
            want["refersTo"] = refers
        if org["relationshipName"] and field.get("relationshipName") != org["relationshipName"]:
            want["relationshipName"] = org["relationshipName"]
        elif not org["relationshipName"] and org["relationshipNameKnown"] and "relationshipName" in field:
            want["relationshipName"] = None  # the org has no traversal name: an ERD one is invented
        cur = REL_TYPES.get(str(field.get("relationshipType", "")).lower(), field.get("relationshipType"))
        if org["cascadeDelete"]:
            new = "Master-Detail"
        elif org["nillable"] and (org["cascadeDelete"] is not None or cur == "Master-Detail"):
            new = "Lookup"  # a master-detail field is never nillable
        else:
            # A field-level `cascadeDelete: false` on a required reference is not evidence of a
            # lookup: a fresh 264 build (2026-11-29) reported it false on all 139 reference fields of
            # ten Revenue Cloud objects, including the master-detail-like QuoteLineItem.QuoteId and
            # OrderItem.OrderId. Keep what is there, never invent one.
            new = cur
        if new is not None and new != field.get("relationshipType"):
            want["relationshipType"] = new
    elif (org["type"] or "").lower() != "reference" and org["type"]:
        # Describe positively says this is not a reference: relationship attributes are obsolete.
        for attr in REFERENCE_ATTRS:
            if attr in field:
                want[attr] = None
    return want


def apply(field: dict, want: dict) -> None:
    for k, v in want.items():
        if (k == "propertyNotes" and not v) or (k in REFERENCE_ATTRS + ("properties",) and v is None):
            field.pop(k, None)
        else:
            field[k] = v


def reconcile(erd: dict, org_objects: Dict[str, dict], names=None) -> List[tuple]:
    """Find drift on every field present in both. Returns [(object, field, {attr: (erd, org-wanted)})].
    `org_objects` maps object -> {"fields": {name: raw describe field}}."""
    out = []
    for name, obj in erd["objects"].items():
        if (names is not None and name not in names) or name not in org_objects:
            continue
        org_fields = org_objects[name]["fields"]
        by_lower = {k.lower(): v for k, v in org_fields.items()}
        for fname, field in obj.get("fields", {}).items():
            raw = by_lower.get(fname.lower())
            if raw is None:
                continue
            want = desired(field, org_view(raw))
            if want:
                out.append((name, fname, {k: (field.get(k), v) for k, v in want.items()}))
    return out


def apply_drift(erd: dict, drift: List[tuple]) -> int:
    """Correct every drifted field in place, then bring `relationships` in line with the corrected
    `refersTo` / `relationshipType` (rows for targets a field no longer names are dropped, new
    ERD-node targets are linked, row types follow the field)."""
    for name, fname, changes in drift:
        apply(erd["objects"][name]["fields"][fname], {k: v for k, (_, v) in changes.items()})
    sync_relationships(erd)
    return len(drift)


def field_casing(erd: dict, org_objects: Dict[str, dict], names=None) -> List[tuple]:
    """Fields whose ERD key differs from the platform spelling: [(object, erd key, platform name)].
    Describe matching is case-insensitive, so a wrong-cased key reads as present everywhere else and
    a SOQL path built from it fails."""
    out = []
    for name, obj in erd["objects"].items():
        if (names is not None and name not in names) or name not in org_objects:
            continue
        by_lower = {k.lower(): k for k in org_objects[name]["fields"]}
        for fname in obj.get("fields", {}):
            real = by_lower.get(fname.lower())
            if real and real != fname:
                out.append((name, fname, real))
    return out


def rename_fields(erd: dict, casing: List[tuple]) -> int:
    """Rename each `(object, old, new)` field key in place (order kept) and follow it in `relationships`."""
    for name, old, new in casing:
        fields = erd["objects"][name]["fields"]
        if old not in fields:
            continue
        erd["objects"][name]["fields"] = {(new if k == old else k): v for k, v in fields.items()}
        for r in erd["relationships"]:
            if r["source"] == name and r.get("field") == old:
                r["field"] = new
    return len(casing)


def sync_relationships(erd: dict) -> None:
    """Resync every relationship row against the fields (the whole ERD, not only changed fields)."""
    objects, rels = erd["objects"], erd["relationships"]
    # A row is evidence of a reference only while its source field exists and names its target
    # (placeholder fields such as "Field" and fields that no longer point there are dropped).
    rels[:] = [r for r in rels
               if r["target"] in split_refers(
                   objects.get(r["source"], {}).get("fields", {}).get(r.get("field"), {}).get("refersTo"))]
    seen = {(r["source"], r["target"], r.get("field", "")) for r in rels}
    for name, obj in objects.items():
        for fname, f in obj["fields"].items():
            for target in split_refers(f.get("refersTo")):
                if target in objects and (name, target, fname) not in seen:
                    seen.add((name, target, fname))
                    rels.append({"source": name, "target": target, "field": fname,
                                 "type": str(f.get("relationshipType", "lookup")).lower()})
    for r in rels:
        f = objects.get(r["source"], {}).get("fields", {}).get(r.get("field"))
        if f and f.get("relationshipType"):
            r["type"] = str(f["relationshipType"]).lower()


def normalize_vocabulary(erd: dict) -> int:
    """Vocabulary only, no org: one type spelling, one spelling per property flag with prose moved
    to `propertyNotes`, one `relationshipType` spelling, `refersTo` always a comma-joined string.
    Returns how many fields changed."""
    changed = 0
    for obj in erd["objects"].values():
        for f in obj.get("fields", {}).values():
            before = dict(f)
            if f.get("type"):
                f["type"] = normalize_type(f["type"])
                if f["type"] not in DESCRIBE_TYPES.values():
                    del f["type"]  # not a type (a misread neighbouring column); unknown beats wrong
            if "properties" in f:
                tokens, notes = split_properties(f["properties"])
                props = join_properties(tokens)
                if props:
                    f["properties"] = props
                else:
                    del f["properties"]  # prose only: the schema has no empty property set
                if notes:
                    f["propertyNotes"] = notes
            if f.get("relationshipType"):
                f["relationshipType"] = REL_TYPES.get(f["relationshipType"].lower(), f["relationshipType"])
            if isinstance(f.get("refersTo"), list):
                f["refersTo"] = ", ".join(sorted(split_refers(f["refersTo"])))
            changed += f != before
    sync_relationships(erd)
    return changed


def uncovered(erd: dict, org_objects: Dict[str, dict]) -> List[str]:
    """ERD objects the org source has no describe for: their field metadata cannot be adjudicated."""
    return sorted(set(erd["objects"]) - set(org_objects))


def vocabulary_problems(erd: dict) -> List[str]:
    """Offline checks that need no org: spelling variants and prose left in `properties`."""
    out = []
    for oname, obj in erd["objects"].items():
        for fname, f in obj.get("fields", {}).items():
            where = f"{oname}.{fname}"
            props = f.get("properties", "")
            for raw in props.split(","):
                raw = raw.strip()
                if "(" in raw or raw.lower() in ("createable", "creatable", "updateable"):
                    out.append(f"{where}: properties token {raw!r} is not canonical")
            if f.get("type") and f["type"] not in DESCRIBE_TYPES.values():
                out.append(f"{where}: type {f['type']!r} is not describe vocabulary")
            if isinstance(f.get("refersTo"), list):
                out.append(f"{where}: refersTo is a list")
            rt = f.get("relationshipType")
            if rt and rt not in REL_TYPES.values():
                out.append(f"{where}: relationshipType {rt!r} is not canonical")
    return out


def main(argv=None) -> int:
    import json
    from pathlib import Path
    import erd_shards
    cmd = (argv or sys.argv[1:] or [""])[0]
    if cmd != "normalize":
        print(__doc__)
        return 2
    erd = json.loads(Path(erd_shards.ERD_PATH).read_text(encoding="utf-8"))
    n = normalize_vocabulary(erd)
    erd_shards.save(erd, verified=None)
    print(f"normalized {n} fields")
    return 0


if __name__ == "__main__":
    sys.path.insert(0, str(__import__("pathlib").Path(__file__).resolve().parent))
    sys.exit(main())
