"""Mechanical gate for an ERD refresh: field metadata, shard schemas, generated diagrams, viewer build.

`docs/erds/erd-data.json` carries a `type`, flags, `refersTo`, `relationshipName` and
`relationshipType` for every field. `validate_erd_against_org.py --patch` was add-only, so a wrong value
on a field the ERD already had survived every refresh; about 1,100 types contradicted the org describe.
This suite fails when any of that disagrees with the committed 264 describe snapshot
(`scripts/erd/schema_diff/264-schema.json`), and carries a negative control for each gate so a gate that
stopped firing is itself a failure.

    python tests/erd/test_erd_field_gate.py

Offline: it reads committed files only.
"""

import copy
import json
import os
import re
import sys
import tempfile

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
ERD_DIR = os.path.join(REPO, "docs", "erds")
SD = os.path.join(REPO, "scripts", "erd", "schema_diff")
sys.path.insert(0, os.path.join(REPO, "scripts", "erd"))
# tests/ itself, for the shared harness (_harness.py).
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.realpath(__file__))))

import build_erds  # noqa: E402
import build_mermaid  # noqa: E402
import erd_reconcile as rec  # noqa: E402
import erd_schema  # noqa: E402
import erd_shards  # noqa: E402
import validate_erd_against_org as validator  # noqa: E402


from _harness import Harness  # noqa: E402  (tests/ is on sys.path when run directly)

harness = Harness("erd field gate")
check = harness.check


def load(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def main():
    erd = load(os.path.join(ERD_DIR, "erd-data.json"))
    snap = load(os.path.join(SD, "264-schema.json"))
    objs = snap["objects"]
    print("field metadata agrees with the 264 describe snapshot")
    drift = rec.reconcile(erd, objs)
    check("no_field_disagrees_with_the_snapshot", not drift,
          f"{len(drift)} fields, e.g. {drift[:2]}; run validate_erd_against_org.py --snapshot "
          f"scripts/erd/schema_diff/264-schema.json --patch")
    lowered = {n: {k.lower(): v for k, v in objs[n]["fields"].items()} for n in objs}
    type_wrong = [(n, f) for n, o in erd["objects"].items() if n in objs
                  for f, x in o["fields"].items()
                  if f.lower() in lowered[n] and x.get("type") != lowered[n][f.lower()]["type"]]
    check("zero_type_contradictions_on_covered_objects", not type_wrong, f"{len(type_wrong)}: {type_wrong[:3]}")
    casing = rec.field_casing(erd, objs)
    check("no_field_key_is_miscased_against_the_snapshot", not casing,
          f"{casing[:3]}; run validate_erd_against_org.py --snapshot ... --patch")
    check("no_vocabulary_variants_left", not rec.vocabulary_problems(erd), "; ".join(rec.vocabulary_problems(erd)[:3]))
    listed = open(os.path.join(SD, "264-uncovered-objects.txt"), encoding="utf-8").read().split()
    check("uncovered_objects_file_lists_every_object_the_snapshot_lacks",
          listed == rec.uncovered(erd, objs), f"file {len(listed)} vs computed {len(rec.uncovered(erd, objs))}")
    note = erd["metadata"]["note"]
    m = re.search(r"\((\d+) objects / (\d+) fields\)", note)
    check("metadata_note_snapshot_counts_match",
          bool(m) and (int(m.group(1)), int(m.group(2))) == (
              snap["metadata"]["object_count"], snap["metadata"]["total_fields"]),
          f"note {m.groups() if m else None}, snapshot {snap['metadata']['object_count']}/{snap['metadata']['total_fields']}")
    blind = validator.SNAPSHOT_BLIND_FIELDS
    absent = sum(1 for n, o in erd["objects"].items() if n in objs for f in o["fields"]
                 if f.lower() not in {k.lower() for k in objs[n]["fields"]} and f not in validator.SYSTEM_FIELDS
                 and f not in blind)
    m = re.search(r"(\d+) ERD fields remain absent from the 264 describe snapshot", note)
    check("metadata_note_absent_field_count_matches_the_snapshot", bool(m) and int(m.group(1)) == absent,
          f"note says {m.group(1) if m else None}, snapshot comparison finds {absent}")

    print("negative controls: each mutation is reported")
    name, fname = "Invoice", "BillingAccountId"
    base = erd["objects"][name]["fields"][fname]
    check("control_clean_field_has_no_drift", not rec.desired(base, rec.org_view(objs[name]["fields"][fname])))
    for label, mutate in (
        ("wrong_type", lambda f: f.update(type="string")),
        ("wrong_relationshipName", lambda f: f.update(relationshipName="Wrong")),
        ("wrong_refersTo", lambda f: f.update(refersTo="Contact")),
        ("wrong_flag", lambda f: f.update(properties="Filter, Group, Nillable, Sort, Update")),
    ):
        broken = copy.deepcopy(base)
        mutate(broken)
        check(f"control_{label}", bool(rec.desired(broken, rec.org_view(objs[name]["fields"][fname]))))
    md = {"type": "reference", "refersTo": "Account", "relationshipType": "Master-Detail"}
    nillable = dict(rec.org_view(objs[name]["fields"][fname]), nillable=True, referenceTo=["Account"],
                    relationshipName="Account")
    check("control_nillable_master_detail_is_a_contradiction",
          rec.desired(md, nillable).get("relationshipType") == "Lookup")
    live = dict(nillable, cascadeDelete=True)
    check("control_org_cascadeDelete_decides_master_detail_and_never_flattens",
          rec.desired({"type": "reference", "refersTo": "Account", "relationshipType": "Lookup"}, live)
          .get("relationshipType") == "Master-Detail"
          and "relationshipType" not in rec.desired(md, live))
    required = dict(nillable, nillable=False, cascadeDelete=False)
    check("control_required_reference_with_cascadeDelete_false_keeps_the_erd_value",
          "relationshipType" not in rec.desired(md, required)
          and "relationshipType" not in rec.desired({"type": "reference", "refersTo": "Account"}, required))
    poly = dict(nillable, referenceTo=["Account", "Contact"], relationshipName="What")
    unsorted = {"type": "reference", "refersTo": "Lead, Account", "relationshipName": "What"}
    want = rec.desired(unsorted, poly)
    rec.apply(unsorted, want)
    check("control_polymorphic_union_is_sorted_once_then_stable",
          want.get("refersTo") == "Account, Contact, Lead" and rec.desired(unsorted, poly) == {})
    check("control_narrower_polymorphic_describe_keeps_every_erd_target",
          "refersTo" not in rec.desired({"type": "reference", "refersTo": "Account, Contact, Lead",
                                         "relationshipName": "What"}, poly)
          and rec.desired({"type": "reference", "refersTo": "Account, Lead", "relationshipName": "What"},
                          poly).get("refersTo") == "Account, Contact, Lead"
          and rec.desired({"type": "reference", "refersTo": "Lead", "relationshipName": "What"},
                          dict(poly, referenceTo=["Contact", "Account"])).get("refersTo") == "Account, Contact"
          and "refersTo" not in rec.desired({"type": "reference", "refersTo": "Account, Contact",
                                             "relationshipName": "What"}, dict(poly, referenceTo=["Account"]))
          and rec.desired({"type": "reference", "refersTo": "Account, Contact", "relationshipName": "What"},
                          dict(poly, referenceTo=["Lead"])).get("refersTo") == "Account, Contact, Lead")
    check("control_new_reference_type_follows_the_reconcile_rule",
          rec.new_reference_type(True, False) == "Master-Detail"
          and rec.new_reference_type(False, True) == "Lookup"
          and rec.new_reference_type(None, True) == "Lookup"
          and rec.new_reference_type(False, False) is None
          and rec.new_reference_type(None, False) is None)
    # The callers use it: a new required reference with cascadeDelete false gets no relationshipType.
    req = {"name": "ZzRequired", "fields": [
        {"name": "AccountId", "type": "reference", "label": "Account", "referenceTo": ["Account"],
         "relationshipName": "Account", "nillable": False, "cascadeDelete": False}]}
    scratch = {"objects": {}, "relationships": []}
    validator.build_object_entries(scratch, {"zzrequired": req}, "Transaction Management (Core Object)")
    built = scratch["objects"]["ZzRequired"]["fields"]["AccountId"]
    target = {"objects": {"Quote": {"domain": "x", "fields": {}}}, "relationships": []}
    info = validator.FieldInfo("ZzAccountId", "reference", "Account", ["Account"], "ZzAccount",
                               False, True, False, cascade_delete=False)
    validator.patch_erd(target, [validator.ObjectDiff("Quote", "x", rels_in_org_not_erd=[info])])
    check("control_callers_omit_relationshipType_on_a_new_required_reference",
          "relationshipType" not in built
          and "relationshipType" not in target["objects"]["Quote"]["fields"]["ZzAccountId"])
    check("control_properties_prose_and_spellings_normalize",
          rec.split_properties("Createable, Nillable (Available in API version 64.0 and later), Updateable")
          == (["Create", "Nillable", "Update"], {"Nillable": "Available in API version 64.0 and later"}))
    copy_erd = copy.deepcopy(erd)
    copy_erd["objects"][name]["fields"][fname]["type"] = "date"
    check("control_reconcile_flags_a_scratch_copy", len(rec.reconcile(copy_erd, objs)) == 1)
    fixed = copy.deepcopy(copy_erd)
    rec.apply_drift(fixed, rec.reconcile(fixed, objs))
    miscased = copy.deepcopy(erd)
    miscased["objects"]["BillingAccount"]["fields"] = {
        ("AccountID" if k == "AccountId" else k): v for k, v in erd["objects"]["BillingAccount"]["fields"].items()}
    found = rec.field_casing(miscased, objs)
    check("control_miscased_field_key_is_reported_and_renamed",
          found == [("BillingAccount", "AccountID", "AccountId")]
          and rec.rename_fields(miscased, found) == 1 and not rec.field_casing(miscased, objs)
          and "AccountId" in miscased["objects"]["BillingAccount"]["fields"])
    check("control_apply_repairs_and_is_idempotent", not rec.reconcile(fixed, objs)
          and fixed["objects"][name]["fields"][fname]["type"] == "reference")

    print("validator: existing fields are compared, not only added")
    fake = {"name": "Invoice", "fields": [dict(objs[name]["fields"][fname], type="string")]}
    d = validator.diff_object("Invoice", {"domain": "x", "fields": {fname: dict(base)}}, "o", [],
                              describe_fn=lambda org, n: fake)
    check("diff_object_reports_drift_on_an_existing_field",
          [f for f, _ in d.field_drift] == [fname] and "type" in d.field_drift[0][1])
    out = copy.deepcopy(erd)
    validator.patch_drift(out, [validator.ObjectDiff("Invoice", "x", field_drift=d.field_drift)])
    check("patch_drift_corrects_it", out["objects"]["Invoice"]["fields"][fname]["type"] == "string")

    print("shard JSON Schemas")
    shards = erd_shards.read_shards()
    check("shards_validate_against_their_schemas", not erd_shards.shape_problems(shards),
          "; ".join(erd_shards.shape_problems(shards)[:3]))
    dom = next(n for n in shards if n not in erd_shards.RESERVED)
    first = next(iter(shards[dom]["objects"]))
    some = next(iter(shards[dom]["objects"][first]["fields"]))
    for label, mutate in (
        ("bad_type", lambda s: s[dom]["objects"][first]["fields"][some].update(type="Properties")),
        ("prose_in_properties", lambda s: s[dom]["objects"][first]["fields"][some].update(
            properties="Nillable (Available in API version 64.0 and later)")),
        ("unknown_field_key", lambda s: s[dom]["objects"][first]["fields"][some].update(bogus=1)),
        ("bad_stamp_date", lambda s: s[dom]["provenance"].update(verifiedOn="yesterday")),
    ):
        broken = copy.deepcopy(shards)
        mutate(broken)
        check(f"schema_rejects_{label}", bool(erd_shards.shape_problems(broken)))
    try:
        erd_schema.validate({}, {"type": "object", "oneOf": []})
        unsupported = False
    except ValueError:
        unsupported = True
    check("unsupported_schema_keyword_raises_instead_of_passing", unsupported)
    other = next(n for n in shards if n not in erd_shards.RESERVED and n != dom)
    clash = copy.deepcopy(shards)
    clash[other]["objects"][first] = clash[dom]["objects"][first]
    try:
        erd_shards.compose(clash)
        composed = True
    except ValueError:
        composed = False
    check("compose_fails_when_a_shard_redefines_another_shards_object", not composed)

    print("shard stamps name the release they were last verified against")
    domains = {n: s for n, s in shards.items() if n not in erd_shards.RESERVED}
    check("split_changes_no_shard_of_the_committed_data", erd_shards.split(erd, domains) == shards)
    for key, value in (("release", "266"), ("apiVersion", "69.0")):
        for at in ("metadata", dom):  # the metadata moves on, or one shard is left behind
            stale = copy.deepcopy(shards)
            (stale[erd_shards.META]["metadata"] if at == "metadata" else stale[dom]["provenance"])[key] = value
            named = [n for n in domains if any(p.startswith(f"{n}: ") and key in p for p in erd_shards.shape_problems(stale))]
            check(f"check_names_every_shard_with_another_{key}_{'all' if at == 'metadata' else 'one'}",
                  named == (list(domains) if at == "metadata" else [dom]), str(named))
    refreshed = copy.deepcopy(erd)
    refreshed["metadata"].update(release="266", apiVersion="69.0", lastRefreshedOn="2027-03-01")
    restamped = erd_shards.split(refreshed, domains)
    check("a_refresh_restamps_every_shard_changed_or_not",
          all(restamped[n]["provenance"] == {**s["provenance"], "release": "266", "apiVersion": "69.0",
                                             "verifiedOn": "2027-03-01"} for n, s in domains.items()))
    check("a_refresh_changes_no_shards_objects",
          all(restamped[n]["objects"] == s["objects"] for n, s in domains.items()))
    check("a_refreshed_set_has_no_problem", not erd_shards.shape_problems(restamped))

    print("generated Mermaid diagrams")
    generated = build_mermaid.build(erd)
    stale = [f for f, c in generated.items()
             if not os.path.exists(os.path.join(ERD_DIR, f))
             or open(os.path.join(ERD_DIR, f), encoding="utf-8").read() != c]
    check("mermaid_files_equal_the_generated_output", not stale, f"stale: {stale}; run build_mermaid.py")
    rels = {(r["source"], r["target"], r["field"]) for r in erd["relationships"]}
    bad = []
    for fname_, content in generated.items():
        for line in content.splitlines():
            m = re.match(r"^\s+(\w+) \}o--\|\| (\w+) : (\w+)$", line)
            if m and (m.group(1), m.group(2), m.group(3)) not in rels:
                bad.append((fname_, m.groups()))
    check("every_mermaid_edge_is_a_relationship_row_of_the_data", not bad, str(bad[:3]))
    edge_fields = [(s, f, t) for c in generated.values() for s, t, f in
                   re.findall(r"^\s+(\w+) \}o--\|\| (\w+) : (\w+)$", c, re.M)]
    check("every_mermaid_edge_names_a_field_the_source_has_pointing_at_the_target",
          all(f in erd["objects"][s]["fields"] and t in rec.split_refers(erd["objects"][s]["fields"][f].get("refersTo"))
              for s, f, t in edge_fields))
    check("mermaid_edge_counts_stay_under_the_renderer_limit",
          all(c.count("}o--||") <= 500 and len(c) <= 50000 for c in generated.values()))
    with tempfile.TemporaryDirectory() as tmp:
        tdir = type(build_mermaid.ERD_DIR)(tmp)
        for f, c in generated.items():
            (tdir / f).write_text(c, encoding="utf-8")
        check("stale_files_is_empty_for_the_generated_output", not build_mermaid.stale_files(erd, tdir))
        (tdir / "pcm.mermaid").write_text(generated["pcm.mermaid"] + "    Product2 }o--|| Product2 : NoSuchField\n",
                                          encoding="utf-8")
        check("control_a_hand_added_edge_is_reported_stale", build_mermaid.stale_files(erd, tdir) == ["pcm.mermaid"])
        (tdir / "pcm.mermaid").write_text(generated["pcm.mermaid"], encoding="utf-8")
        (tdir / "billing.mermaid").unlink()
        check("control_a_missing_file_is_reported_stale", build_mermaid.stale_files(erd, tdir) == ["billing.mermaid"])
    check("every_generated_comment_line_is_a_valid_mermaid_comment",
          not any(build_mermaid.invalid_comments(c) for c in generated.values())
          and not any(build_mermaid.invalid_comments(open(os.path.join(ERD_DIR, f), encoding="utf-8").read())
                      for f in generated))
    check("control_a_single_percent_comment_is_invalid",
          build_mermaid.invalid_comments("erDiagram\n    % x\n    %% y\n") == [2])

    print("build_erds --verify fails on a malformed viewer payload")
    html = open(os.path.join(ERD_DIR, "revenue-cloud-erd.html"), encoding="utf-8").read()
    at = html.index("const D=") + len("const D=")
    payload, end = json.JSONDecoder().raw_decode(html[at:])
    cases = {
        "clean": (html, False),
        "concatenated_payloads": (html[:at + end] + json.dumps(payload) + html[at + end:], True),
        "missing_terminator": (html[:at + end] + html[at + end:].replace(";", "", 1), True),
        "missing_critical_object": (html[:at] + json.dumps(dict(payload, nodes=[
            n for n in payload["nodes"] if n["id"] != "Invoice"])) + html[at + end:], True),
        "no_assignment": (html.replace("const D=", "const E="), True),
    }
    for label, (text, should_fail) in cases.items():
        with tempfile.NamedTemporaryFile("w", suffix=".html", delete=False, encoding="utf-8") as tmp:
            tmp.write(text)
        try:
            import contextlib
            import io
            with contextlib.redirect_stdout(io.StringIO()):
                problems = build_erds.verify(tmp.name)
        finally:
            os.unlink(tmp.name)
        check(f"verify_{label}_{'fails' if should_fail else 'passes'}", bool(problems) == should_fail, str(problems))

    print("reconcile: idempotent notes, reference -> scalar clears relationship attributes")
    f = {"type": "boolean", "properties": "Create, Nillable", "propertyNotes": {"Nillable": "Available in API version 64.0 and later"}}
    org = rec.org_view({"type": "boolean", "nillable": True, "createable": True, "updateable": False})
    want = rec.desired(f, org)
    check("reconcile_keeps_existing_property_notes", "propertyNotes" not in want, str(want))
    g = {"type": "string", "properties": "Create (new in 64.0), Update"}
    rec.apply(g, rec.desired(g, rec.org_view({"type": "string", "createable": True, "updateable": True})))
    check("reconcile_second_pass_is_noop",
          not rec.desired(g, rec.org_view({"type": "string", "createable": True, "updateable": True})), str(g))
    h = {"type": "reference", "refersTo": "Product2", "relationshipName": "Product", "relationshipType": "Lookup"}
    e2 = {"objects": {"A": {"fields": {"ProductId": h}}, "Product2": {"fields": {}}},
          "relationships": [{"source": "A", "target": "Product2", "field": "ProductId", "type": "lookup"}]}
    d2 = rec.reconcile(e2, {"A": {"fields": {"ProductId": {"type": "string", "referenceTo": []}}}})
    rec.apply_drift(e2, d2)
    check("reference_to_scalar_clears_relationship_attributes",
          h == {"type": "string"} and not e2["relationships"], f"{h} {e2['relationships']}")

    print("reconcile and import never write a value the shard schema rejects")
    ib = {"type": "boolean", "properties": "Create, Nillable, Update"}
    ib_org = rec.org_view({"type": "boolean", "nillable": False, "createable": False, "updateable": False})
    rec.apply(ib, rec.desired(ib, ib_org))
    check("removing_every_property_token_drops_the_attribute",
          ib == {"type": "boolean"} and not rec.desired(ib, ib_org), str(ib))
    stale = {"type": "reference", "refersTo": "OrderItem", "relationshipName": "Invented", "relationshipType": "Lookup"}
    rec.apply(stale, rec.desired(stale, rec.org_view(
        {"type": "reference", "referenceTo": ["OrderItem"], "relationshipName": None})))
    check("describe_null_relationship_name_removes_a_stale_one", "relationshipName" not in stale, str(stale))
    kept = {"type": "reference", "refersTo": "OrderItem", "relationshipName": "Parent", "relationshipType": "Lookup"}
    check("source_without_relationship_name_keeps_the_erd_one",
          not rec.desired(kept, rec.org_view({"type": "reference", "referenceTo": ["OrderItem"]})))
    e3 = {"objects": {"A": {"fields": {"f": {"type": "string", "properties": ""}}}}, "relationships": []}
    rec.normalize_vocabulary(e3)
    check("normalize_drops_an_empty_property_set", e3["objects"]["A"]["fields"]["f"] == {"type": "string"},
          str(e3["objects"]["A"]["fields"]["f"]))
    e4 = {"objects": {"A": {"fields": {"f": {"type": "string", "properties": "Create, (Available in API version 64.0)"}}}},
          "relationships": []}
    rec.normalize_vocabulary(e4)
    check("normalize_skips_a_bare_parenthetical", e4["objects"]["A"]["fields"]["f"] == {"type": "string", "properties": "Create"},
          str(e4["objects"]["A"]["fields"]["f"]))
    sample = {"objects": {}, "relationships": []}
    validator.build_object_entries(sample, {"zz": {"name": "ZzLine", "fields": [
        {"name": "ParentLineId", "type": "reference", "label": "Parent", "referenceTo": ["ZzLine"],
         "relationshipName": None}]}}, "Transaction Management (Core Object)")
    check("import_omits_a_null_relationship_name",
          "relationshipName" not in sample["objects"]["ZzLine"]["fields"]["ParentLineId"],
          str(sample["objects"]["ZzLine"]["fields"]["ParentLineId"]))

    check("api_version_annotations_survive_in_data",
          bool(erd["objects"]["FulfillmentPlan"]["fields"]["SourceIdentifier"].get("propertyNotes"))
          and bool(erd["objects"]["ProductFulfillmentScenario"]["fields"]["ProductId"].get("propertyNotes")))

    print("=" * 100)
    return harness.finish()


if __name__ == "__main__":
    sys.exit(main())
