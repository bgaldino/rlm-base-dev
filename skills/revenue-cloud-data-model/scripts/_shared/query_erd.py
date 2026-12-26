#!/usr/bin/env python3
# GENERATED COPY of scripts/ai/query_erd.py. Do not edit: change the source and run scripts/ai/sync_skill_copies.py.
"""Look up objects, fields and relationships in the combined Revenue Cloud and Contracts CLM data model.

    query_erd.py describe Product2         # fields, relationships, domain
    query_erd.py relationships Product2    # all objects linked to and from it
    query_erd.py domain Billing            # all objects in a domain
    query_erd.py path Product2 Invoice     # relationship path between two objects
    query_erd.py search usage              # objects and fields whose name contains the text
    query_erd.py stats                     # counts for each domain
    query_erd.py search -- -x              # after `--`, a word may start with a dash

It reads `erd-data.json` and `contracts-erd-data.json`: the two beside this file, or else those in the
repository's `docs/erds/`. The data describes one release and no org.

Org access: none.
Exit 0 with the answer, also when it is that nothing was found; 2 for a wrong command, or when a data file is
missing or cannot be read.
"""

import argparse
import json
import sys
from collections import defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
NAMES = ("erd-data.json", "contracts-erd-data.json")
#: How many words each command needs. More are part of the text for `domain` and `search`, and are ignored otherwise.
COMMANDS = {"describe": 1, "relationships": 1, "domain": 1, "path": 2, "search": 1, "stats": 0}


def load_file(path):
    """One data file. A ValueError names it when it is not JSON or has not the shape that the commands rely on."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except ValueError as exc:
        raise ValueError(f"{path} is not JSON: {exc}") from None

    def table(value):
        return isinstance(value, dict) and all(isinstance(row, dict) for row in value.values())

    links = data.get("relationships", []) if isinstance(data, dict) else None
    if not (isinstance(links, list) and all(isinstance(r, dict) and {"source", "target", "field"} <= set(r) for r in links)
            and isinstance(data.get("metadata"), dict) and data.get("objects") and table(data["objects"])
            and all(table(obj.get("fields", {})) for obj in data["objects"].values())):
        raise ValueError(f"{path} does not hold objects with their fields and relationships")
    return data


def data_folder():
    """The folder of the data: this file's own, or else the repository's `docs/erds/`."""
    places = [HERE, *(root / "docs" / "erds" for root in list(HERE.parents)[1:2])]
    for place in places:
        if (place / NAMES[0]).exists():
            return place
    raise ValueError(f"there is no {NAMES[0]} in {' or '.join(map(str, places))}")


def load_erd():
    """The two data files as one."""
    folder = data_folder()
    erd, clm = (load_file(folder / name) for name in NAMES)
    collisions = set(erd.get("objects", {})) & set(clm.get("objects", {}))
    if collisions:
        raise ValueError(f"contracts-erd-data.json repeats objects of erd-data.json: {sorted(collisions)}")
    erd["objects"].update(clm.get("objects", {}))
    seen = {(r["source"], r["target"], r["field"]) for r in erd.get("relationships", [])}
    for rel in clm.get("relationships", []):
        key = (rel["source"], rel["target"], rel["field"])
        if key not in seen:
            erd.setdefault("relationships", []).append(rel)
            seen.add(key)
    erd["metadata"]["clmExtension"] = clm.get("metadata", {})
    erd["metadata"]["viewerTitle"] = "Revenue Cloud + Contracts CLM"
    return erd


def get_domain_short(obj_data):
    return obj_data.get("domainShort", obj_data.get("domain", "Unknown"))


def extract_refs(field_data):
    """Extract referenced object names from a field's refersTo."""
    refs_raw = field_data.get("refersTo", "")
    if not refs_raw:
        return []
    if isinstance(refs_raw, list):
        return [r.strip().rstrip(",") for r in refs_raw if r.strip().rstrip(",")]
    return [r.strip().rstrip(",") for r in refs_raw.split(",") if r.strip().rstrip(",")]


def build_relationship_index(erd):
    """Build forward and reverse relationship indexes."""
    outgoing = defaultdict(list)  # object -> [(field, target_object)]
    incoming = defaultdict(list)  # target_object -> [(source_object, field)]

    for obj_name, obj_data in erd["objects"].items():
        for field_name, field_data in obj_data.get("fields", {}).items():
            if field_data.get("type") == "reference" or "refersTo" in field_data:
                for ref in extract_refs(field_data):
                    if ref and ref in erd["objects"]:
                        outgoing[obj_name].append((field_name, ref))
                        incoming[ref].append((obj_name, field_name))

    return outgoing, incoming


def cmd_describe(erd, obj_name):
    obj_name_match = find_object(erd, obj_name)
    if not obj_name_match:
        print(f"Object '{obj_name}' not found. Try the command: search \"{obj_name}\"")
        return

    obj_data = erd["objects"][obj_name_match]
    domain = obj_data.get("domain", "Unknown")
    domain_short = get_domain_short(obj_data)
    fields = obj_data.get("fields", {})

    ref_fields = {}
    data_fields = {}
    for fname, fdata in sorted(fields.items()):
        if fdata.get("type") == "reference" or "refersTo" in fdata:
            ref_fields[fname] = fdata
        else:
            data_fields[fname] = fdata

    print(f"\n{obj_name_match}")
    print(f"  Domain: {domain} ({domain_short})")
    print(f"  Fields: {len(fields)} total ({len(ref_fields)} relationships, {len(data_fields)} data)")
    if "queryable" in obj_data:
        print(f"  SOQL-queryable: {'yes' if obj_data['queryable'] else 'no'}")
    print(f"  Standard: {obj_data.get('isStandard', obj_data.get('is_standard', 'unknown'))}")

    if ref_fields:
        print(f"\n  Relationship Fields ({len(ref_fields)}):")
        for fname, fdata in sorted(ref_fields.items()):
            refs = extract_refs(fdata)
            rel_name = fdata.get("relationshipName", "")
            targets = ", ".join(refs) if refs else "?"
            desc = fdata.get("description", "")[:80]
            suffix = f" ({rel_name})" if rel_name else ""
            print(f"    {fname}{suffix} → {targets}")
            if desc:
                print(f"      {desc}")

    if data_fields:
        print(f"\n  Data Fields ({len(data_fields)}):")
        for fname, fdata in sorted(data_fields.items()):
            ftype = fdata.get("type", "?")
            desc = fdata.get("description", "")[:80]
            print(f"    {fname} ({ftype}){': ' + desc if desc else ''}")


def cmd_relationships(erd, obj_name):
    obj_name_match = find_object(erd, obj_name)
    if not obj_name_match:
        print(f"Object '{obj_name}' not found.")
        return

    outgoing, incoming = build_relationship_index(erd)

    print(f"\n{obj_name_match} — Relationships\n")

    out = outgoing.get(obj_name_match, [])
    if out:
        print(f"  Outgoing (this object references):")
        for field, target in sorted(out, key=lambda x: x[1]):
            target_domain = get_domain_short(erd["objects"].get(target, {}))
            print(f"    {field} → {target} [{target_domain}]")

    inc = incoming.get(obj_name_match, [])
    if inc:
        print(f"\n  Incoming (referenced by):")
        for source, field in sorted(inc, key=lambda x: x[0]):
            source_domain = get_domain_short(erd["objects"].get(source, {}))
            print(f"    {source}.{field} [{source_domain}]")

    if not out and not inc:
        print("  No relationships found.")


def cmd_domain(erd, domain_name):
    matches = []
    for obj_name, obj_data in sorted(erd["objects"].items()):
        d = obj_data.get("domain", "")
        ds = get_domain_short(obj_data)
        if domain_name.lower() in d.lower() or domain_name.lower() in ds.lower():
            matches.append((obj_name, obj_data))

    if not matches:
        domains = sorted(set(get_domain_short(d) for d in erd["objects"].values()))
        print(f"No objects found for domain '{domain_name}'.")
        print(f"Available domains: {', '.join(domains)}")
        return

    domain_label = matches[0][1].get("domain", domain_name)
    print(f"\n{domain_label} — {len(matches)} objects\n")

    for obj_name, obj_data in matches:
        fields = obj_data.get("fields", {})
        ref_count = sum(1 for f in fields.values()
                        if f.get("type") == "reference" or "refersTo" in f)
        print(f"  {obj_name} ({len(fields)} fields, {ref_count} relationships)")


def cmd_path(erd, start, end):
    start_match = find_object(erd, start)
    end_match = find_object(erd, end)
    if not start_match:
        print(f"Start object '{start}' not found.")
        return
    if not end_match:
        print(f"End object '{end}' not found.")
        return

    outgoing, _ = build_relationship_index(erd)

    visited = {start_match}
    queue = [(start_match, [(start_match, None, None)])]

    while queue:
        current, path = queue.pop(0)
        if current == end_match:
            print(f"\nPath: {start_match} → {end_match} ({len(path) - 1} hops)\n")
            for i, (obj, field, via) in enumerate(path):
                domain = get_domain_short(erd["objects"].get(obj, {}))
                if i == 0:
                    print(f"  {obj} [{domain}]")
                else:
                    print(f"    ↓ {field}")
                    print(f"  {obj} [{domain}]")
            return

        for field, target in outgoing.get(current, []):
            if target not in visited:
                visited.add(target)
                queue.append((target, path + [(target, field, current)]))

    _, incoming = build_relationship_index(erd)
    visited = {start_match}
    queue = [(start_match, [(start_match, None, None)])]

    while queue:
        current, path = queue.pop(0)
        if current == end_match:
            print(f"\nPath: {start_match} → {end_match} ({len(path) - 1} hops, reverse traversal)\n")
            for i, (obj, field, via) in enumerate(path):
                domain = get_domain_short(erd["objects"].get(obj, {}))
                if i == 0:
                    print(f"  {obj} [{domain}]")
                else:
                    print(f"    ↑ {via}.{field}")
                    print(f"  {obj} [{domain}]")
            return

        for source, field in incoming.get(current, []):
            if source not in visited:
                visited.add(source)
                queue.append((source, path + [(source, field, source)]))

    print(f"\nNo path found between {start_match} and {end_match}.")


def cmd_search(erd, query):
    query_lower = query.lower()
    obj_matches = []
    field_matches = []

    for obj_name, obj_data in sorted(erd["objects"].items()):
        if query_lower in obj_name.lower():
            obj_matches.append((obj_name, obj_data))

        for field_name, field_data in obj_data.get("fields", {}).items():
            if query_lower in field_name.lower():
                field_matches.append((obj_name, field_name, field_data))

    if obj_matches:
        print(f"\nObjects matching '{query}' ({len(obj_matches)}):\n")
        for obj_name, obj_data in obj_matches:
            domain = get_domain_short(obj_data)
            field_count = len(obj_data.get("fields", {}))
            print(f"  {obj_name} [{domain}] ({field_count} fields)")

    if field_matches:
        print(f"\nFields matching '{query}' ({len(field_matches)}):\n")
        for obj_name, field_name, field_data in field_matches[:50]:
            ftype = field_data.get("type", "?")
            refs = extract_refs(field_data)
            if refs:
                print(f"  {obj_name}.{field_name} ({ftype}) → {', '.join(refs)}")
            else:
                print(f"  {obj_name}.{field_name} ({ftype})")
        if len(field_matches) > 50:
            print(f"  ... and {len(field_matches) - 50} more")

    if not obj_matches and not field_matches:
        print(f"No results for '{query}'.")


def cmd_stats(erd):
    domain_counts = defaultdict(int)
    total_fields = 0
    ref_field_count = 0

    for obj_data in erd["objects"].values():
        domain = get_domain_short(obj_data)
        domain_counts[domain] += 1
        fields = obj_data.get("fields", {})
        total_fields += len(fields)
        for fdata in fields.values():
            if fdata.get("type") == "reference" or "refersTo" in fdata:
                ref_field_count += 1

    # Use the canonical, post-orphan-cleanup edge count from
    # `relationships[]`, not the on-the-fly reference-field tally. Earlier
    # versions printed the field tally (1,135) as "Total Relationships",
    # which conflated reference-fields with verified edges and disagreed
    # with `stats.totalRelationships` in the source datasets. The Contracts CLM
    # extension contributes only edges that are not already in the base graph.
    total_rels = len(erd.get("relationships", []))

    # Read release/version from the JSON metadata block (added by the 262
    # refresh) instead of hardcoding. Fall back gracefully for older
    # snapshots that didn't carry metadata.
    meta = erd.get("metadata", {})
    release = meta.get("release")
    label = meta.get("releaseLabel")
    api = meta.get("apiVersion")
    if release and label and api:
        title = meta.get("viewerTitle", "Revenue Cloud Data Model")
        header = f"{title} — Release {release} ({label}, API v{api})"
    else:
        header = "Revenue Cloud Data Model"
    print(f"\n{header}\n")
    print(f"  Total Objects:       {len(erd['objects'])}")
    print(f"  Total Fields:        {total_fields}")
    print(f"  Reference Fields:    {ref_field_count}")
    print(f"  Total Relationships: {total_rels}  (verified edges in relationships[])")
    print(f"  Domains:             {len(domain_counts)}\n")

    print(f"  {'Domain':<30} {'Objects':>8}")
    print(f"  {'─' * 30} {'─' * 8}")
    for domain, count in sorted(domain_counts.items(), key=lambda x: -x[1]):
        print(f"  {domain:<30} {count:>8}")


def find_object(erd, name):
    """Case-insensitive object name lookup."""
    if name in erd["objects"]:
        return name
    name_lower = name.lower()
    for obj_name in erd["objects"]:
        if obj_name.lower() == name_lower:
            return obj_name
    return None


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", type=str.lower, choices=COMMANDS)
    parser.add_argument("words", nargs="*", help="the object, the two objects of a path, the domain or the text")
    args = parser.parse_args(argv)
    command, words = args.command, args.words
    if len(words) < COMMANDS[command]:
        parser.error(f"{command} needs {COMMANDS[command]} name(s) after it")
    try:
        erd = load_erd()
    except (OSError, ValueError) as exc:
        print(f"query_erd: cannot read the data: {exc}", file=sys.stderr)
        return 2

    if command == "describe":
        cmd_describe(erd, words[0])
    elif command == "relationships":
        cmd_relationships(erd, words[0])
    elif command == "domain":
        cmd_domain(erd, " ".join(words))
    elif command == "path":
        cmd_path(erd, words[0], words[1])
    elif command == "search":
        cmd_search(erd, " ".join(words))
    else:
        cmd_stats(erd)
    return 0


if __name__ == "__main__":
    sys.exit(main())
