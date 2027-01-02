"""Audit ERD-derived counts against the base and Contracts CLM datasets.

Core Revenue Cloud counts are hand-copied from `erd-data.json`; the AI tooling
README reports the combined viewer counts from both datasets. The headline triple
is swept when the ERD changes, but the **per-domain** counts underneath it were
never checked until this test.

What that cost, measured on the 264 ERD (263 objects):

    Domain Overview table in revenue-cloud-data-model/SKILL.md
      8 of its 9 rows disagreed with the data; the Objects column summed to
      185 against an actual 263, so the table understated the model by 78
      objects while sitting directly under a correct "263 objects" headline.

    domains/*.md headlines
      7 of the 9 disagreed. Only `configurator.md` (4) and `usage.md` (23)
      were right.

15 numbers, not the 13 first counted: the lower tally came from reading Usage
Mgmt's 22 as correct, which it is only if you exclude the `(Core Object)`
variants — the reading this file rejects three paragraphs down. A count is wrong
under the definition you publish, not under the one that flatters it.

The drift is **not** uniformly stale-low, which is why "add the new objects"
would not have found it: `rates.md` and the table both claim 15 Rate Management
objects where the data has 11, an over-claim that predates the 264 refresh — as
in fact every one of these errors does. The per-domain counts in `erd-data.json`
are byte-identical at `release/262`; only `totalFields` moved. So the refresh did
not stale these numbers. They had never been right, and had simply stopped
describing anything measurable. The Approvals row is the clearest
case: it claims 1 object and names `ApprovalSubmission`, while the domain holds 3
and `ApprovalSubmission` is the one tagged with a *different* label
(`Advanced Approvals`).

So this check pins each count to a definition rather than to whatever was true
when someone last counted by hand.

**The definition, stated once here because the docs cannot agree on it
implicitly.** A domain's object count is every object in `erd-data.json` whose
domain resolves to that domain, *including* the `(Core Object)` variants. That is
the only reading under which the per-domain counts sum to the 263 the headline
claims — excluding core objects yields 239, which matches no published figure.
`Advanced Approvals` folds into `Approvals`, mirroring `get_short_domain` in
`scripts/erd/build_erds.py`, which maps that label to the short name "Approvals".
Both Approvals labels now have the same explicit color mapping in the builder
and validator. This suite also checks map agreement, raw-label coverage and
consistent colors for each short domain, and the checked-in viewer payload.
Two operations get from 14 raw labels
to the documented **9**: stripping
the 4 `(Core Object)` suffixes (14 -> 10), then this fold (10 -> 9).

Eight directions are checked, because these fail independently:

1. **`erd-data.json` agrees with itself** — its `stats` block vs the objects,
   fields and relationships actually present. Everything else trusts `stats`
   only after this passes, so a stale generator cannot certify the docs.
2. **Every headline triple matches the totals**, and **every site still states
   one.** The distinctive "N objects, N fields, N relationships" phrasing. The
   second half is the load-bearing half: the first version of this layer asked
   only whether *any* site matched, so a file that reworded its citation — or was
   renamed — left the audit while the run reported clean. Verified: wrong numbers
   in a reworded `scripts/ai/README.md` passed 33/33.
3. **The Statistics block matches the totals.** `docs/erds/README.md` restates all
   three figures plus the domain count as a bullet list, which the triple pattern
   cannot match — so that file was audited at its three prose citations while four
   bullets in it went unchecked.
4. **Every mermaid inventory count matches the diagram it names.** `docs/erds/README.md`
   and `docs/erds/erd-quickstart.md` both inventory the `<domain>.mermaid` files with a
   per-file count — and both carried the *domain* counts corrected above, 16 more
   instances of the same stale set, in files this change already edits. Checked against
   the diagrams, not `erd-data.json`, because they count a different thing: a diagram's
   entity set is determined by what is drawn in it, so it can fall short of its domain
   (objects with no edge worth drawing are left out), match it exactly, or exceed it
   (`usage-management` draws `RatingFrequencyPolicy`, which the data tags Rate
   Management). No fixed ratio holds between the two — an earlier version of this note
   asserted one, and review disproved it from the very counts this file gates.
   Conflating the two is what let them drift, and two of the eight coincidentally
   matched their file, which made the other six look plausible. A third phrasing
   ("all N entities", in prose rather than an inventory) turned up only by
   enumerating every line that names a `.mermaid` file — the manual grep for the
   stale numbers had passed over it twice, because it said "billing domain objects".
5. **Every Domain Overview row matches its domain.** Catches the 8 wrong rows.
6. **Every `domains/*.md` headline matches its domain.** Catches the 7 wrong ones.
7. **The taxonomy is closed and complete** — every domain label in the data folds
   into one of the documented domains, all of them appear in the table, the rows
   sum to the total, every "across N domains" claim matches how many the data
   actually folds to, and the table and the `domains/*.md` set cover the *same*
   domains. This is the direction that catches the *next* refresh rather than this
   one: a new domain label, or a domain silently dropped from the table, is
   invisible to checks 5 and 6 because they only audit rows that exist. The
   two-map agreement is here for the same reason — a domain with a table row but
   no sub-file is invisible to check 6, which iterates the file map, so nothing
   else would name it. The pinned count does move, but it says "something left the
   audit" and prompts you to raise EXPECTED_CHECKS, which would accept the
   unaudited domain. A smoke alarm is not a diagnosis.
8. **Every other figure derived from the data matches it** — the excluded-core
   total and the raw-label count that the definition above quotes to justify
   itself, and the object total where prose states it outside the triple phrasing
   ("covering N objects"). Each is checked *and*
   required to still be cited, so a rewording drops out loudly. These were found
   by listing every numeral in these docs that the data can justify and
   subtracting the gated ones; three earlier rounds each surfaced one more loose
   citation by reading, which is what reading finds. A number quoted to justify a
   rule needs the same gate as the rule.

Two things the pattern deliberately cannot do. It cannot tell the ERD triple from
the org-describe pair, so a doc phrasing that as "254 objects, 3,913 fields, 0
relationships" would fail here — loudly, printing both sides, so the diagnosis is
immediate. And a citation wrapped across more than WINDOW lines escapes the
pattern; that is now a failure of its site's `_states_the_triple` check rather
than a silent skip.
"""

import ast
import json
import os
import re
import sys

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.realpath(__file__))))

# Lines a wrapped citation may span. Widening this only moves the boundary, so it is
# the per-site assertion below — not this number — that makes an escaped citation
# loud: a citation that wraps past WINDOW fails its file's `_states_the_triple`
# check, and if the file has others, the pinned total check count catches the loss.
WINDOW = 3

# The count this file reports when the docs and the data agree. Pinned so that a
# citation, row, headline or whole file leaving the audit shows up as a smaller
# number instead of as "all checks passed" — the failure mode the per-site guards
# above exist to prevent, and the reason `tests/test_branch_scope.py` pins its own.
EXPECTED_CHECKS = 121

ERD_DATA = os.path.join(REPO_ROOT, "docs", "erds", "erd-data.json")
CLM_ERD_DATA = os.path.join(REPO_ROOT, "docs", "erds", "contracts-erd-data.json")
CLM_SCHEMA = os.path.join(REPO_ROOT, "scripts", "erd", "schema_diff", "264-clm-schema.json")
SKILL = os.path.join(
    REPO_ROOT, "skills", "revenue-cloud-data-model", "SKILL.md"
)
AI_README = os.path.join(REPO_ROOT, "scripts", "ai", "README.md")
DOMAINS_DIR = os.path.join(
    REPO_ROOT, "skills", "revenue-cloud-data-model", "references", "domains"
)

# Files that cite a headline triple. Each is checked wherever the phrasing appears;
# scripts/ai/README.md is compared with the combined viewer model, the other pages
# with the core Revenue Cloud baseline.
TRIPLE_SITES = [
    os.path.join(REPO_ROOT, "docs", "erds", "README.md"),
    SKILL,
    os.path.join(REPO_ROOT, "skills", "schema-validation", "SKILL.md"),
    os.path.join(REPO_ROOT, "scripts", "ai", "README.md"),
]

# domains/<file>.md -> the domain label it documents, after folding.
FILE_TO_DOMAIN = {
    "pcm": "Product Catalog Management",
    "pricing": "Salesforce Pricing",
    "rates": "Rate Management",
    "configurator": "Product Configurator",
    "transactions": "Transaction Management",
    "dro": "Dynamic Revenue Orchestrator",
    "usage": "Usage Management",
    "billing": "Billing",
    "approvals": "Approvals",
}

# Domain Overview row label -> domain label. The table uses short names.
ROW_TO_DOMAIN = {
    "PCM": "Product Catalog Management",
    "Pricing": "Salesforce Pricing",
    "Rate Management": "Rate Management",
    "Configurator": "Product Configurator",
    "Transaction Mgmt": "Transaction Management",
    "DRO": "Dynamic Revenue Orchestrator",
    "Usage Mgmt": "Usage Management",
    "Billing": "Billing",
    "Approvals": "Approvals",
}

ERD_DIR = os.path.join(REPO_ROOT, "docs", "erds")

# The `<domain>.mermaid` files, and the two docs that inventory them. Both inventories
# quote a per-file entity count, and both carried the *domain* counts this change
# corrects elsewhere (11/14/15/4/37/27/22/54) — 16 more instances of the same stale
# set (8 diagrams x 2 inventories), in files this change already edits. Two of the
# eight happened to be right, which is what let the rest look plausible. Found by
# review, after the first sweep fixed 15 of the class's 32 instances and declared it
# swept: 15 domain counts + these 16 + the 1 prose citation below.
MERMAID_INVENTORIES = (
    os.path.join(ERD_DIR, "README.md"),
    os.path.join(ERD_DIR, "erd-quickstart.md"),
)

# mermaid file stem -> domain, for the entity-count layer. Distinct from
# FILE_TO_DOMAIN: these are diagram filenames, which use different stems
# (`rate-management` vs the sub-file's `rates`).
MERMAID_TO_DOMAIN = {
    "pcm": "Product Catalog Management",
    "pricing": "Salesforce Pricing",
    "rate-management": "Rate Management",
    "configurator": "Product Configurator",
    "transaction-management": "Transaction Management",
    "dro": "Dynamic Revenue Orchestrator",
    "usage-management": "Usage Management",
    "billing": "Billing",
    "approvals": "Approvals",
}


# tests/ itself, for the shared harness (_harness.py).
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.realpath(__file__))))
from _harness import Harness  # noqa: E402  (tests/ is on sys.path when run directly)

harness = Harness("erd doc counts")
check = harness.check


def fold(raw):
    """Collapse a raw erd-data.json domain label to a documented domain.

    Mirrors `DOMAIN_MAP` in scripts/erd/build_erds.py: the `(Core Object)`
    variants are the same domain as their base, and `Advanced Approvals` is
    displayed as `Approvals`.
    """
    base = raw.replace(" (Core Object)", "").strip()
    return "Approvals" if base == "Advanced Approvals" else base


def load():
    with open(ERD_DATA) as f:
        erd = json.load(f)
    objects = erd.get("objects", {})
    per_domain = {}
    for obj in objects.values():
        domain = fold(obj.get("domain", "?"))
        per_domain[domain] = per_domain.get(domain, 0) + 1
    totals = {
        "objects": len(objects),
        "fields": sum(len(o.get("fields", [])) for o in objects.values()),
        "relationships": len(erd.get("relationships", [])),
    }
    return erd, totals, per_domain


def mermaid_entities(stem):
    """Entity names drawn in `docs/erds/<stem>.mermaid`.

    An `erDiagram` body declares an entity either on a line of its own or as either
    side of a relationship, so both forms count — a node named only in a relationship
    is still drawn.
    """
    path = os.path.join(ERD_DIR, f"{stem}.mermaid")
    names = set()
    with open(path) as f:
        for line in f.read().split("\n")[1:]:
            s = line.strip()
            if not s or s.startswith("%%"):
                continue
            solo = re.match(r"^([A-Za-z_]\w*)$", s)
            if solo:
                names.add(solo.group(1))
                continue
            pair = re.match(r"^([A-Za-z_]\w*)\s+[|}o][^\s]*\s+([A-Za-z_]\w*)\s*:", s)
            if pair:
                names.update(pair.groups())
    return names


def num(text):
    """`4,252` -> 4252, and a comma-only cell -> None rather than a traceback.

    `[\\d,]+` matches `,`, which `int("")` turns into an uncaught ValueError — a
    crash where the point of this file is to report a `[FAIL]`.
    """
    digits = text.replace(",", "")
    return int(digits) if digits.isdigit() else None


def rel(path):
    return os.path.relpath(path, REPO_ROOT)


def domain_overview_rows():
    """Parse the Domain Overview table: [(lineno, row label, claimed count)]."""
    rows = []
    with open(SKILL) as f:
        lines = f.read().split("\n")
    in_table = False
    for lineno, line in enumerate(lines, 1):
        if line.startswith("## Domain Overview"):
            in_table = True
            continue
        if in_table:
            # Any heading ends the section, not just `## `. A `###` subsection would
            # otherwise let rows of a *different* table into this one's audit.
            if line.startswith("#"):
                break
            m = re.match(r"\|\s*\*\*([^*|]+)\*\*\s*\|\s*([\d,]+)\+?\s*\|", line)
            if m:
                rows.append((lineno, m.group(1).strip(), num(m.group(2))))
    return rows


def main():
    erd, totals, per_domain = load()

    print("=" * 116)
    print("erd-data.json internal consistency")
    stats = erd.get("stats", {})
    for key, stat_key in (
        ("objects", "totalObjects"),
        ("fields", "totalFields"),
        ("relationships", "totalRelationships"),
    ):
        check(
            f"stats.{stat_key}_matches_content",
            stats.get(stat_key) == totals[key],
            f"stats says {stats.get(stat_key)}, content has {totals[key]} — "
            "regenerate the ERD rather than editing the stats block",
        )

    print()
    print("erd-data.json is the composition of docs/erds/data/ shards")
    for sub in ("", "schema_diff"):
        sys.path.insert(0, os.path.join(REPO_ROOT, "scripts", "erd", sub))
    import erd_shards
    problems = erd_shards.check()
    check("shards_compose_to_erd_data", not problems, "; ".join(problems[:3]))

    # A shard missing a stamp key must fail check(); work on a copy of the shards.
    import copy
    shards = erd_shards.read_shards()
    dom = next(n for n in shards if n not in erd_shards.RESERVED)
    broken = copy.deepcopy(shards)
    del broken[dom]["provenance"]["verifiedOn"]
    check("shards_missing_stamp_is_reported", bool(erd_shards.shape_problems(broken)))

    print("object discovery from committed snapshots")
    import diff_schemas
    sd = os.path.join(REPO_ROOT, "scripts", "erd", "schema_diff")
    # The raw committed snapshots: the committed diff was built from them.
    snap = {n: json.loads(open(os.path.join(sd, f"{n}-schema.json"), encoding="utf-8").read())
            for n in ("262", "264")}
    found = diff_schemas.discovered_objects(snap["262"], snap["264"])
    committed = json.loads(open(os.path.join(sd, "262-vs-264-diff.json"), encoding="utf-8").read())
    check("object_discovery_matches_committed_diff",
          found["added"] == committed["objects_discovered_added"]
          and found["removed"] == committed["objects_discovered_removed"],
          f"recomputed +{len(found['added'])}/-{len(found['removed'])}; regenerate the diff")

    print("skill-manifest erd_data block")
    mtxt = open(os.path.join(REPO_ROOT, ".claude", "skill-manifest.yml"), encoding="utf-8").read()
    block = mtxt[mtxt.index("    erd_data:"):mtxt.index("    qb_scenario:")]
    for key, want in (("object_count", totals["objects"]), ("field_count", totals["fields"]),
                      ("relationship_count", totals["relationships"])):
        got = re.search(rf"^\s+{key}:\s*(\d+)", block, re.M)
        check(f"manifest_erd_{key}", bool(got) and int(got.group(1)) == want,
              f"manifest says {got.group(1) if got else 'nothing'}, erd-data.json has {want}")

    print("adding whole objects from a describe")
    import validate_erd_against_org as validator
    fake = {"name": "ZzRecipient", "fields": [
        {"name": "Id", "type": "id", "label": "Id", "referenceTo": []},
        {"name": "QuoteId", "type": "reference", "label": "Quote ID", "referenceTo": ["Quote"],
         "relationshipName": "Quote", "cascadeDelete": True},
        {"name": "ServiceAddress", "type": "address", "label": "Addr", "referenceTo": []},
        {"name": "Note__c", "type": "string", "label": "Custom", "referenceTo": []},
        {"name": "Kind", "type": "picklist", "label": "Kind", "referenceTo": []}]}
    # Quote already has a field pointing at the new object: its incoming edge must be added too.
    sample = {"objects": {"Quote": {"domain": "x", "domainShort": "x", "fields": {
        "ZzId": {"refersTo": "ZzRecipient", "relationshipType": "Lookup"}}}}, "relationships": []}
    n_obj, n_rel = validator.build_object_entries(
        sample, {"zzrecipient": fake}, "Transaction Management (Core Object)")
    entry = sample["objects"]["ZzRecipient"]
    check("add_objects_builds_entries_and_edges",
          (n_obj, n_rel) == (1, 2) and set(entry["fields"]) == {"QuoteId", "ServiceAddress", "Kind"}
          and entry["fields"]["QuoteId"]["relationshipType"] == "Master-Detail"
          and {(r["source"], r["target"], r["field"]) for r in sample["relationships"]}
          == {("ZzRecipient", "Quote", "QuoteId"), ("Quote", "ZzRecipient", "ZzId")}
          and entry["domainShort"] == "Transactions")

    rel_keys = {(r["source"], r["target"], r.get("field")) for r in erd["relationships"]}
    missing = [(n, f) for n, o in erd["objects"].items() for f, x in o["fields"].items()
               if x.get("refersTo") in ("QuoteLineItemRecipient", "OrderItemRecipient", "ServiceAddress") and (n, x["refersTo"], f) not in rel_keys]
    check("recipient_fields_have_relationship_rows", not missing, f"no edge for {missing}")

    import copy
    again = copy.deepcopy(erd)
    check("every_reference_field_has_a_relationship_row_and_relinking_adds_zero",
          validator.link_new_objects(again) == 0)
    # On fields the 264 snapshot also has, the ERD agrees with it on reference-ness: a refersTo
    # the snapshot lacks is stale doc metadata that relinking turns into a false edge, and a
    # real reference must carry the reference type.
    snap_objects = snap["264"]["objects"]
    def agrees(x, snap_field):
        if snap_field.get("referenceTo"):
            return bool(x.get("refersTo")) and x.get("type") == "reference"
        return not x.get("refersTo") and x.get("type") != "reference"
    disagree = [(n, f) for n, o in erd["objects"].items() for f, x in o["fields"].items()
                if f in snap_objects.get(n, {}).get("fields", {})
                and not agrees(x, snap_objects[n]["fields"][f])]
    check("reference_type_and_refersTo_agree_with_the_snapshot", not disagree,
          f"disagree: {disagree}")

    # An org patch keeps every target of a polymorphic field and links the ones that are ERD nodes.
    sample = {"objects": {"Quote": {"domain": "x", "fields": {}}}, "relationships": []}
    poly = validator.FieldInfo("ZzWhatId", "reference", "What", ["Quote", "NotInErd"],
                               None, True, True, False)
    diff = validator.ObjectDiff("Quote", "x", rels_in_org_not_erd=[poly])
    first = validator.patch_erd(sample, [diff])
    # An object missing from the ERD is left to --add-objects.
    absent = validator.ObjectDiff("NotInErd", "x", rels_in_org_not_erd=[poly])
    check("patch_links_every_polymorphic_target_once",
          first == (1, 1, 0) and validator.patch_erd(sample, [diff, absent]) == (0, 0, 0)
          and validator.link_new_objects(sample, {"Quote"}) == 0 and "NotInErd" not in sample["objects"]
          and sample["objects"]["Quote"]["fields"]["ZzWhatId"]["refersTo"] == "NotInErd, Quote"  # sorted
          and sample["stats"]["totalRelationships"] == 1)

    real_describe = validator.describe_sobject
    validator.describe_sobject = lambda org, name: {"name": "PricebookEntry", "fields": []}
    try:
        d = validator.diff_object("PriceBookEntry", {"domain": "x", "fields": {}}, "o", [])
    finally:
        validator.describe_sobject = real_describe
    check("validator_reports_wrong_cased_erd_key",
          d.org_exists and d.canonical_name == "PricebookEntry")

    print("domain color mappings")
    maps = []
    for script in ("scripts/erd/build_erds.py", "scripts/erd/validate_erd_against_org.py"):
        with open(os.path.join(REPO_ROOT, script)) as f:
            tree = ast.parse(f.read(), filename=script)
        # Read the constants without importing the live-org validator's dependencies.
        maps.append(next(
            ast.literal_eval(node.value) for node in tree.body
            if isinstance(node, ast.Assign)
            and any(isinstance(target, ast.Name) and target.id == "DOMAIN_MAP"
                    for target in node.targets)
        ))
    check("builder_and_validator_domain_maps_agree", maps[0] == maps[1],
          "DOMAIN_MAP differs between the HTML builder and org validator")
    with open(CLM_ERD_DATA) as f:
        clm_erd = json.load(f)
    with open(CLM_SCHEMA) as f:
        clm_schema = json.load(f)
    clm_totals = {
        "objects": len(clm_erd.get("objects", {})),
        "fields": sum(len(o.get("fields", {})) for o in clm_erd.get("objects", {}).values()),
        "relationships": len(clm_erd.get("relationships", [])),
    }
    for key, stat_key in (("objects", "totalObjects"), ("fields", "totalFields"),
                          ("relationships", "totalRelationships")):
        check(f"clm_extension_stats_{key}_match_content",
              clm_erd.get("stats", {}).get(stat_key) == clm_totals[key],
              f"CLM stats says {clm_erd.get('stats', {}).get(stat_key)}, content has {clm_totals[key]}")
    source_objects = clm_schema.get("objects", {})
    extension_matches_source = set(clm_erd["objects"]).issubset(source_objects)
    for name, obj in clm_erd["objects"].items():
        source_fields = source_objects.get(name, {}).get("fields", {})
        if obj.get("queryable") != source_objects.get(name, {}).get("queryable"):
            extension_matches_source = False
        for field_name, field in obj.get("fields", {}).items():
            source_field = source_fields.get(field_name)
            if not source_field or source_field.get("type") != field.get("type"):
                extension_matches_source = False
                break
            refs = field.get("refersTo", [])
            if refs and sorted(r.casefold() for r in refs) != sorted(
                    r.casefold() for r in source_field.get("referenceTo", [])):
                extension_matches_source = False
                break
    check("clm_extension_nodes_and_fields_match_source_schema", extension_matches_source,
          "extension contains an object, field, type or relationship target absent from its 264 source schema")

    raw_domains = {obj["domain"] for obj in erd["objects"].values()}
    raw_domains |= {obj["domain"] for obj in clm_erd["objects"].values()}
    unmapped = sorted(raw_domains - maps[0].keys())
    check("all_erd_domains_have_explicit_colors", not unmapped,
          f"raw domain labels would render with the fallback color: {unmapped}")
    colors_by_short = {}
    for entry in maps[0].values():
        colors_by_short.setdefault(entry["short"], set()).add(entry["color"])
    conflicts = {name: sorted(colors) for name, colors in colors_by_short.items()
                 if len(colors) != 1}
    check("each_short_domain_has_one_color", not conflicts,
          f"aliases for the same displayed domain disagree: {conflicts}")

    with open(os.path.join(ERD_DIR, "revenue-cloud-erd.html")) as f:
        html = f.read()
    marker = "const D="
    assignment = html[html.index(marker) + len(marker):].lstrip()
    payload, end = json.JSONDecoder().raw_decode(assignment)
    check("html_payload_ends_at_assignment_semicolon",
          assignment[end:].lstrip().startswith(";"),
          "viewer payload has trailing content or no assignment semicolon; "
          "regenerate with python scripts/erd/build_erds.py")
    actual_nodes = sorted((node["id"], node.get("dom"), node.get("c"))
                          for node in payload["nodes"])
    combined_objects = {**erd["objects"], **clm_erd["objects"]}
    expected_nodes = sorted(
        (name, maps[0].get(obj["domain"], {}).get("short"),
         maps[0].get(obj["domain"], {}).get("color"))
        for name, obj in combined_objects.items()
    )
    # Compare lists, not just keyed dictionaries: duplicate nodes must fail too.
    check("html_domain_colors_match_erd_mapping", actual_nodes == expected_nodes,
          "checked-in viewer has missing, extra, duplicate or stale domain/color nodes; "
          "regenerate with python scripts/erd/build_erds.py")
    actual_queryability = {node["id"]: node.get("q") for node in payload["nodes"]}
    queryability_matches = all(
        actual_queryability.get(name) == obj.get("queryable")
        for name, obj in clm_erd["objects"].items()
    )
    check("html_queryability_flags_match_clm_schema", queryability_matches,
          "viewer queryability badges drift from the CLM extension metadata")
    expected_links = set()
    node_ids = {row[0] for row in expected_nodes}
    for relationship in erd.get("relationships", []) + clm_erd.get("relationships", []):
        if relationship["source"] in node_ids and relationship["target"] in node_ids:
            expected_links.add((relationship["source"], relationship["target"], relationship["field"]))
    actual_links = {(link["source"], link["target"], link["field"])
                    for link in payload.get("links", [])}
    check("html_relationships_match_merged_sources", actual_links == expected_links,
          f"viewer has {len(actual_links)} links; the two source datasets define {len(expected_links)}")

    print()
    print("headline triples")
    # Matched over a 3-line sliding window, not per line, because two of these four
    # citations are wrapped mid-phrase — `scripts/ai/README.md` breaks between "263"
    # and "objects". A per-line pattern reported both files clean while auditing
    # neither. The optional qualifier before "relationship" is for the same reason:
    # that file says "674 verified relationship edges", not "674 relationships".
    triple = re.compile(
        r"([\d,]+)\s+objects,\s+([\d,]+)\s+(?:platform\s+)?fields,\s+"
        r"([\d,]+)\s+(?:\w+\s+)?relationships?"
    )
    combined_want = (totals["objects"] + clm_totals["objects"],
                     totals["fields"] + clm_totals["fields"],
                     len({(r["source"], r["target"], r["field"])
                          for r in erd.get("relationships", []) + clm_erd.get("relationships", [])}))
    triples = 0
    for path in TRIPLE_SITES:
        # Per site, not in aggregate. A global "did anything match?" only fires when
        # every site drops out at once, so one file rewording its citation — or being
        # renamed — took itself out of the audit while the run reported clean. Both
        # were demonstrated on `scripts/ai/README.md`, which is *also* the file the
        # last sweep already missed once and the only one whose citation wraps.
        if not os.path.isfile(path):
            check(f"{rel(path)}_exists", False,
                  "a site that restates the figures is missing — remove it from "
                  "TRIPLE_SITES deliberately or fix the path; skipping it silently is "
                  "how a file leaves the audit")
            continue
        with open(path) as f:
            lines = f.read().split("\n")
        here = 0
        for i, line in enumerate(lines):
            window = " ".join(lines[i:i + WINDOW])
            for m in triple.finditer(window):
                # Count a match only where it starts, so overlapping windows do not
                # report the same citation three times.
                if m.start() >= len(line) + 1:
                    continue
                here += 1
                got = (num(m.group(1)), num(m.group(2)), num(m.group(3)))
                want = combined_want if path == AI_README else (
                    totals["objects"], totals["fields"], totals["relationships"])
                check(
                    f"{rel(path)}:{i + 1}_triple",
                    got == want,
                    f"doc says {got}, erd-data.json has {want}",
                )
        triples += here
        check(f"{rel(path)}_states_the_triple", here > 0,
              f"no citation in {rel(path)} matched the triple pattern — it was "
              f"reworded, or wrapped across more than {WINDOW} lines, and this file "
              "stopped being audited")

    combined_reference_fields = sum(
        1 for obj in combined_objects.values()
        for field in obj.get("fields", {}).values()
        if field.get("type") == "reference" or "refersTo" in field
    )
    with open(AI_README) as f:
        ai_readme = f.read()
    ref_match = re.search(r"([\d,]+)\s+reference fields", ai_readme)
    check("combined_reference_field_count_is_cited", ref_match is not None,
          "scripts/ai/README.md no longer states the combined reference-field count")
    if ref_match:
        check("combined_reference_field_count_matches_data",
              num(ref_match.group(1)) == combined_reference_fields,
              f"doc says {num(ref_match.group(1))}, combined data has {combined_reference_fields}")

    print()
    print("Statistics block")
    # `docs/erds/README.md` restates all three totals *and* the domain count as a
    # bullet list, which the triple pattern cannot match — so the file was audited at
    # three prose citations while four bullets in it went unchecked. Found by review.
    stat_bullets = {
        "Total Objects": totals["objects"],
        "Total Fields": totals["fields"],
        "Total Relationships": totals["relationships"],
        "Total Domains": len(per_domain),
    }
    readme = os.path.join(REPO_ROOT, "docs", "erds", "README.md")
    with open(readme) as f:
        readme_lines = f.read().split("\n")
    for label, expected in stat_bullets.items():
        hits = [
            (i + 1, num(m.group(1)))
            for i, line in enumerate(readme_lines)
            for m in [re.match(rf"-\s+\*\*{label}:\*\*\s+([\d,]+)", line)]
            if m
        ]
        # Absence is a failure, not a skip: these bullets are the densest restatement
        # of the figures in the repo, so a reworded label must not quietly drop them.
        check(f"statistics_{label.replace(' ', '_').lower()}_present", len(hits) == 1,
              f"expected exactly 1 `- **{label}:** N` bullet in {rel(readme)}, "
              f"found {len(hits)}")
        for lineno, claimed in hits:
            check(f"{rel(readme)}:{lineno}_{label.replace(' ', '_').lower()}",
                  claimed == expected,
                  f"bullet says {claimed}, erd-data.json has {expected}")

    print()
    print("mermaid entity inventories")
    # These quote a per-*file* count, not a per-domain one, so they are checked against
    # the diagrams rather than against erd-data.json. Conflating the two is what let
    # them drift: the numbers they carried were the stale domain counts, and two of the
    # eight coincidentally matched their file, which made the rest look plausible.
    drawn = {stem: len(mermaid_entities(stem)) for stem in MERMAID_TO_DOMAIN}
    # This map's *values* were dead until review pointed it out — the layer keyed off
    # the stems alone, so a new domain could get its table row and its `domains/*.md`
    # (both required above) while its diagram and both inventory entries were simply
    # absent, and nothing here would say so. Only the pinned count moved: the same
    # "bump the pin and accept an unaudited domain" hole closed for the other two maps
    # one round earlier, still open in the map added by that same round.
    only_map = sorted(set(MERMAID_TO_DOMAIN.values()) - set(per_domain))
    only_data = sorted(set(per_domain) - set(MERMAID_TO_DOMAIN.values()))
    check("every_domain_has_a_diagram", not only_map and not only_data,
          f"mapped to a diagram but absent from the data: {only_map}; in the data with "
          f"no diagram: {only_data} — every domain needs a `<stem>.mermaid` and a line "
          "in both inventories")
    for path in MERMAID_INVENTORIES:
        with open(path) as f:
            body = f.read()
        for stem, count in sorted(drawn.items()):
            # Three phrasings, because there are three in the docs: `(N entities)`, a
            # `| N |` table cell, and the prose `all N entities`. The third was found
            # only by enumerating every line naming a `.mermaid` file — a manual grep
            # for the stale numbers had already missed it twice, since it called them
            # "billing domain objects" rather than entities.
            hits = []
            for i, line in enumerate(body.split("\n")):
                if f"{stem}.mermaid" not in line:
                    continue
                m = re.search(r"\((\d+)\s+entit|\|\s*(\d+)\s*\||all\s+(\d+)\s+entit",
                              line)
                if m:
                    hits.append((i + 1, num(next(g for g in m.groups() if g))))
            # Absence fails: `approvals.mermaid` was in neither inventory, so eight of
            # the nine domains were listed and nothing reported the ninth as missing.
            check(f"{rel(path)}_lists_{stem}", len(hits) >= 1,
                  f"no entity count for `{stem}.mermaid` in {rel(path)} — a diagram "
                  "left the inventory, or its phrasing drifted past all three patterns")
            # Every citation, not just the first: a file may legitimately state the
            # count more than once, and the extra ones are exactly where drift hides.
            for lineno, claimed in hits:
                check(f"{rel(path)}:{lineno}_{stem}_entities", claimed == count,
                      f"claims {claimed} entities, {stem}.mermaid draws {count}")

    print()
    print("Domain Overview table")
    rows = domain_overview_rows()
    check("domain_overview_table_parsed", len(rows) == len(ROW_TO_DOMAIN),
          f"parsed {len(rows)} rows, expected {len(ROW_TO_DOMAIN)} — a row stopped "
          "matching, so it left the audit silently")
    seen = set()
    for lineno, label, claimed in rows:
        domain = ROW_TO_DOMAIN.get(label)
        if domain is None:
            check(f"row_{label}_is_a_known_domain", False,
                  f"{rel(SKILL)}:{lineno} row **{label}** maps to no domain — add it "
                  "to ROW_TO_DOMAIN or fix the label")
            continue
        seen.add(domain)
        actual = per_domain.get(domain, 0)
        check(
            f"row_{label}_count",
            claimed == actual,
            f"{rel(SKILL)}:{lineno} claims {claimed}, {domain} has {actual}",
        )
    # `None` skipped, not summed: `num()` returns it for a malformed cell, and
    # `sum()` over it raises TypeError *before* this check or the pinned count can
    # report — a traceback in place of a `[FAIL]`. The row's own comparison above
    # already fails on `None`, so dropping it here loses no signal.
    counted = [c for _, _, c in rows if c is not None]
    check("domain_overview_row_sum", sum(counted) == totals["objects"],
          f"rows sum to {sum(counted)}, total is {totals['objects']} — a domain is "
          "missing from the table or double-counted")

    print()
    print("domains/*.md headlines")
    # The trailing `+` is deliberate: `pricing.md` read "14+ objects" against an
    # actual 27, and a pattern without it skipped the file and reported "no count
    # to audit" — a wrong number hiding behind a blind spot in the audit meant to
    # catch it. An approximate count is still a claim, so it is still checked.
    headline = re.compile(r"\b([\d,]+)\+?\s+(?:core\s+)?objects?\b")
    for stem, domain in sorted(FILE_TO_DOMAIN.items()):
        path = os.path.join(DOMAINS_DIR, f"{stem}.md")
        if not os.path.isfile(path):
            check(f"{stem}.md_exists", False, f"{rel(path)} is missing")
            continue
        # Scoped to the preamble — everything before the first `## ` section — rather
        # than to a fixed line budget. These files also state *data-plan* object counts
        # further down (`approvals.md`: "2 objects across 2 objectSets"), so a fixed
        # window that the front matter outgrew would start checking the wrong number
        # instead of reporting a missing one.
        with open(path) as f:
            head = []
            for line in f.read().split("\n"):
                if line.startswith("## "):
                    break
                head.append(line)
        found = None
        for lineno, line in enumerate(head, 1):
            m = headline.search(line)
            if m and num(m.group(1)) is not None:
                found = (lineno, num(m.group(1)))
                break
        actual = per_domain.get(domain, 0)
        if found is None:
            # Failed, not noted. Every one of these files states its object count,
            # so absence means a headline was deleted or reworded past the pattern —
            # and a *noted* absence still exits 0, which is how a deleted count
            # leaves the audit while the run reports clean. Demonstrated: the note
            # form survived the mutation that removed dro.md's count.
            check(f"{stem}.md_states_a_count", False,
                  f"{rel(path)} states no object count in its preamble — a headline "
                  "was deleted or reworded, taking it out of this audit")
            continue
        lineno, claimed = found
        check(
            f"{stem}.md_headline",
            claimed == actual,
            f"{rel(path)}:{lineno} claims {claimed}, {domain} has {actual}",
        )

    print()
    print("taxonomy is closed and complete")
    documented = set(ROW_TO_DOMAIN.values())
    unknown = sorted(d for d in per_domain if d not in documented)
    check("every_data_domain_is_documented", not unknown,
          f"erd-data.json carries domain(s) no doc covers: {unknown} — a new domain "
          "needs a table row, a references/domains/*.md, and a DOMAIN_MAP entry")
    missing = sorted(documented - seen)
    check("every_documented_domain_has_a_row", not missing,
          f"documented domain(s) absent from the Domain Overview table: {missing}")
    # The two maps must agree, asserted directly. A domain that reaches the data and
    # the table but never gets a `domains/*.md` is invisible to the headline layer,
    # which iterates FILE_TO_DOMAIN — so nothing here would have named it. The pinned
    # count does move, but it reports "a citation, row, headline or file left the
    # audit" and prompts you to raise EXPECTED_CHECKS, which is precisely the wrong
    # action: bumping it accepts an unaudited domain. A smoke alarm is not a diagnosis.
    only_row = sorted(set(ROW_TO_DOMAIN.values()) - set(FILE_TO_DOMAIN.values()))
    only_file = sorted(set(FILE_TO_DOMAIN.values()) - set(ROW_TO_DOMAIN.values()))
    check("table_and_sub_files_cover_the_same_domains",
          not only_row and not only_file,
          f"in the table with no domains/*.md: {only_row}; with a sub-file but no "
          f"table row: {only_file} — every domain needs both")
    # Against the DATA, not against a literal. `len(set(ROW_TO_DOMAIN.values())) == 9`
    # was the first version and it audited nothing: both sides were constants in this
    # file, so it could not fail. The quantity that actually moves is the number of
    # folded domains in erd-data.json, and what it must agree with is the "across N
    # domains" the docs claim — so both are read from their sources.
    raw = [o.get("domain", "?") for o in erd["objects"].values()]
    raw_labels = len(set(raw))
    excluding_core = sum(1 for d in raw if not d.endswith("(Core Object)"))
    check("documented_domains_match_the_data",
          len(documented) == len(per_domain),
          f"{len(documented)} domains documented, {len(per_domain)} in the data "
          f"({raw_labels} raw labels before folding)")

    # The two figures the count *definition* quotes. Both were published as bare prose
    # and appeared in a failure message only — so `239` and `14 raw labels` could drift
    # while all other checks passed, in the same paragraph that tells the reader this
    # file enforces the definition. A number cited to justify a rule needs the same
    # gate as the rule.
    # Two more sites state the object total in prose the triple regex cannot see —
    # found by listing every ERD-justifiable numeral in these docs and subtracting the
    # gated ones, rather than by reading for it. Rounds 3 and 5 each surfaced one more
    # loose citation because the sweep looked for the phrasings it already knew.
    derived = {
        r"excluding those variants gives (\d+)": ("excluding_core_total", excluding_core),
        r"(\d+) raw labels": ("raw_label_count", raw_labels),
        r"covering ([\d,]+) objects": ("prose_object_total", len(erd["objects"])),
        r"sum to the (\d+) above": ("domain_sum_total", len(erd["objects"])),
    }
    for pattern, (name, expected) in derived.items():
        hits = []
        # dict.fromkeys, not a set: SKILL is itself a TRIPLE_SITES entry, and a plain
        # concatenation double-counted every hit while keeping order deterministic.
        for path in dict.fromkeys([SKILL, *TRIPLE_SITES]):
            if not os.path.isfile(path):
                continue
            with open(path) as f:
                for lineno, line in enumerate(f.read().split("\n"), 1):
                    for m in re.finditer(pattern, line):
                        hits.append((path, lineno, num(m.group(1))))
        check(f"{name}_is_cited", len(hits) >= 1,
              f"no doc states `{pattern}` — the phrasing changed and this figure "
              "stopped being audited")
        for path, lineno, claimed in hits:
            check(f"{rel(path)}:{lineno}_{name}", claimed == expected,
                  f"doc says {claimed}, the data gives {expected}")
    claim = re.compile(r"across\s+([\d,]+)\s+domains")
    claims = 0
    combined_domains = len({obj.get("domainShort", obj.get("domain", "Unknown"))
                            for obj in combined_objects.values()})
    for path in TRIPLE_SITES:
        if not os.path.isfile(path):
            continue
        with open(path) as f:
            for lineno, line in enumerate(f.read().split("\n"), 1):
                for m in claim.finditer(line):
                    claims += 1
                    is_combined_viewer_claim = (
                        path == AI_README
                        or (path == os.path.join(ERD_DIR, "README.md")
                            and "integrated viewer" in line)
                    )
                    expected_domains = combined_domains if is_combined_viewer_claim else len(per_domain)
                    check(f"{rel(path)}:{lineno}_domain_count",
                          num(m.group(1)) == expected_domains,
                          f"doc says {num(m.group(1))} domains, the data folds to "
                          f"{expected_domains}")
    check("domain_count_is_claimed_somewhere", claims > 0,
          "no doc states `across N domains` — the phrasing changed and this direction "
          "stopped auditing anything")

    # Counted like any other check, so the summary cannot read "N/N passed" next to a
    # non-zero exit. `ran` is sampled before the call, so the pin does not count itself.
    print()
    ran = len(harness.results)
    check("check_count_is_pinned", ran == EXPECTED_CHECKS,
          f"ran {ran} checks, expected {EXPECTED_CHECKS} — a citation, row, headline "
          "or file left the audit; if the change was deliberate, update "
          "EXPECTED_CHECKS")

    print("=" * 116)
    print(
        f"({totals['objects']} objects / {totals['fields']:,} fields / "
        f"{totals['relationships']} relationships across {len(per_domain)} domains, "
        f"{triples} triple citations)"
    )
    return harness.finish()


if __name__ == "__main__":
    sys.exit(main())
