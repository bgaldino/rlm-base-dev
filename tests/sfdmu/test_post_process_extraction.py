"""Regression guard for scripts/post_process_extraction.py (todo pack 182).

`get_object_name_from_query` and `parse_select_fields` parse SOQL out of a plan's
`export.json`. A hand-edited export.json can carry a non-string `query` (e.g. a JSON
list), which used to hit `.upper()` on a list and raise AttributeError straight out of
the caller — aborting the whole post-processing run over one malformed declaration. The
validator's equivalent pair was hardened for exactly this in PR #397; these copies were
not. This suite pins the `isinstance(query, str)` guards and proves:

  1. a non-string query is skipped (returns ""/[]) rather than raising,
  2. a whole-plan parse survives a malformed entry — it is RECORDED (not silently
     dropped), and the command then refuses to process or sync the plan rather than
     letting the object's raw CSV overwrite the tracked plan CSV, and
  3. well-formed queries still parse identically (no regression on the #N/A backfill
     logic that consumes the object name + fields).

The same crash class reaches `get_key_columns` via a non-string `externalId` (another
hand-editable export.json field, which hits `.split(";")`); that guard is pinned here too.

Offline, no org: `python tests/sfdmu/test_post_process_extraction.py`.
"""
import importlib.util
import json
import os
import shutil
import contextlib
import io
import csv
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
MODULE_PATH = ROOT / "scripts" / "post_process_extraction.py"
# tests/ itself, for the shared harness (_harness.py).
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.realpath(__file__))))


from _harness import Harness  # noqa: E402  (tests/ is on sys.path when run directly)

harness = Harness("post process extraction")
check = harness.check


def _load_module():
    """Import the script by path. Import must be side-effect-free (the run lives under
    `if __name__ == '__main__'`)."""
    spec = importlib.util.spec_from_file_location("post_process_extraction", MODULE_PATH)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_non_string_query_is_guarded(m):
    for bad in ([], ["SELECT Id FROM Account"], {"q": "x"}, None, 42):
        raised_name = raised_fields = False
        name = fields = None
        try:
            name = m.get_object_name_from_query(bad)
        except Exception:
            raised_name = True
        try:
            fields = m.parse_select_fields(bad)
        except Exception:
            raised_fields = True
        check(f"get_object_name_from_query({type(bad).__name__}) returns '' without raising",
              not raised_name and name == "", f"raised={raised_name} name={name!r}")
        check(f"parse_select_fields({type(bad).__name__}) returns [] without raising",
              not raised_fields and fields == [], f"raised={raised_fields} fields={fields!r}")


def test_well_formed_query_unchanged(m):
    q = "SELECT Id, Name, Product2.StockKeepingUnit FROM Account WHERE Name != null"
    check("object name parsed from a well-formed query",
          m.get_object_name_from_query(q) == "Account", m.get_object_name_from_query(q))
    check("select fields parsed from a well-formed query",
          m.parse_select_fields(q) == ["Id", "Name", "Product2.StockKeepingUnit"],
          m.parse_select_fields(q))
    # No FROM / no SELECT edge cases keep their prior contract.
    check("query without FROM yields no object name", m.get_object_name_from_query("SELECT Id") == "")
    check("query without SELECT/FROM yields no fields", m.parse_select_fields("garbage") == [])
    # A query ending at `FROM ` (only whitespace after) must return "" — not raise
    # IndexError on rest.split()[0] — so it flows into the controlled malformed handling.
    for terminated in ("SELECT Id FROM ", "select id from ", "SELECT Id FROM \t\n"):
        raised = False
        name = None
        try:
            name = m.get_object_name_from_query(terminated)
        except Exception:
            raised = True
        check(f"FROM-terminated query {terminated!r} returns '' without raising",
              not raised and name == "", f"raised={raised} name={name!r}")


def test_whole_plan_parse_records_malformed_entry(m):
    """A malformed (list) query must not abort parse_plan_structure, but it must be
    RECORDED in the `malformed` list — not silently dropped — so the caller can fail
    before syncing. Well-formed objects still parse."""
    export_json = {
        "objects": [
            {"query": "SELECT Id, Name FROM Account", "operation": "Upsert", "externalId": "Name"},
            {"query": ["SELECT Id FROM Product2"], "operation": "Upsert"},  # malformed: list
            {"query": "SELECT Id FROM Pricebook2", "operation": "Upsert", "externalId": "Id"},
        ]
    }
    raised = False
    result, passes, malformed = {}, {}, []
    try:
        result, passes, malformed = m.parse_plan_structure(export_json)
    except Exception:
        raised = True
    check("parse_plan_structure does not raise on a malformed query entry", not raised)
    check("well-formed objects still parsed", set(result) == {"Account", "Pricebook2"},
          sorted(result))
    check("malformed entry is not injected into plan_structure", "Product2" not in result)
    check("malformed entry is recorded in the malformed list",
          len(malformed) == 1 and malformed[0]["query"] == ["SELECT Id FROM Product2"],
          malformed)
    # Only an absent or empty STRING slot is non-malformed.
    _, _, absent = m.parse_plan_structure({"objects": [{"operation": "Upsert"}]})
    check("absent query is not flagged malformed", absent == [], absent)
    _, _, empty_str = m.parse_plan_structure({"objects": [{"query": ""}]})
    check("explicit empty-string query is not flagged malformed", empty_str == [], empty_str)

    # Every non-string value is malformed — including the FALSY ones a plain
    # truthiness test would have dropped back onto the unsafe raw-CSV sync path.
    for falsy in ([], {}, 0, False, None):
        _, _, mal = m.parse_plan_structure({"objects": [{"query": falsy}]})
        check(f"falsy non-string query {falsy!r} is flagged malformed",
              len(mal) == 1 and mal[0]["query"] == falsy, mal)
    # A non-empty string that fails to parse (no FROM) is also malformed.
    _, _, garbage = m.parse_plan_structure({"objects": [{"query": "SELECT nonsense"}]})
    check("non-empty unparseable string query is flagged malformed", len(garbage) == 1, garbage)


def test_non_string_external_id_is_guarded(m):
    """`externalId` is read from the same hand-editable export.json and reaches
    `.split(";")`. A populated non-string value (e.g. ["Name"]) must not raise — the
    `not external_id` check alone doesn't catch it. Falls back to all plan headers."""
    headers = ["Id", "Name", "Code"]
    for bad in (["Name"], {"f": "Name"}, 7):
        raised = False
        out = None
        try:
            out = m.get_key_columns(headers, bad)
        except Exception:
            raised = True
        check(f"get_key_columns with a {type(bad).__name__} externalId does not raise",
              not raised, f"raised={raised}")
        check(f"non-string externalId falls back to all headers ({type(bad).__name__})",
              out == headers, out)
    # Well-formed externalId still maps to the matching key columns.
    check("well-formed externalId maps to matching key columns",
          m.get_key_columns(headers, "Name;Code") == ["Name", "Code"],
          m.get_key_columns(headers, "Name;Code"))


def test_copy_to_plan_refuses_on_malformed_query(m):
    """End-to-end guard for the corruption path both reviewers flagged: a malformed
    query drops the object from plan_structure, and under --copy-to-plan sync_to_plan
    would otherwise copy the object's RAW extracted CSV over the tracked plan CSV,
    bypassing all processing and exiting 0. The run must exit nonzero and leave the
    tracked plan CSV byte-for-byte untouched."""
    with tempfile.TemporaryDirectory() as td:
        td = Path(td)
        plan = td / "plan"
        extraction = td / "extraction"
        plan.mkdir()
        extraction.mkdir()

        # export.json with a well-formed object and a malformed (list) query.
        (plan / "export.json").write_text(json.dumps({"objects": [
            {"query": "SELECT Id, Name FROM Account", "operation": "Upsert", "externalId": "Name"},
            {"query": ["SELECT Id, Name FROM Pricebook2"], "operation": "Upsert"},  # malformed
        ]}), encoding="utf-8")

        # Tracked, already-processed plan CSV for the malformed object — the file that
        # must NOT be clobbered by the raw extract.
        tracked = plan / "Pricebook2.csv"
        tracked_bytes = b"Name,IsStandard\nStandard Price Book,true\n"
        tracked.write_bytes(tracked_bytes)
        (plan / "Account.csv").write_bytes(b"Name\nAcme\n")

        # Raw extraction CSVs (different content — what a silent sync would overwrite with).
        (extraction / "Pricebook2.csv").write_bytes(b"Id,Name,IsStandard\n01s,RAW,false\n")
        (extraction / "Account.csv").write_bytes(b"Id,Name\n001,Acme\n")

        r = subprocess.run(
            [sys.executable, str(MODULE_PATH), str(extraction), str(plan),
             "--copy-to-plan", "--output-dir", str(td / "out")],
            capture_output=True, text=True,
        )
        check("--copy-to-plan run exits nonzero on a malformed query", r.returncode != 0,
              f"returncode={r.returncode}\n{(r.stdout + r.stderr)[-400:]}")
        check("failure output flags the malformed declaration as CRITICAL",
              "CRITICAL" in r.stdout, r.stdout[-400:])
        check("the tracked plan CSV was NOT overwritten by the raw extract",
              tracked.read_bytes() == tracked_bytes, tracked.read_text(encoding="utf-8"))


def test_both_array_plan_prepends_top_level_pass(m):
    """pack 168 caller-level regression: a non-empty top-level `objects` alongside a
    non-empty `objectSets` is unshifted as pass index 0 (ahead of objectSets), so its
    declarations must reach `plan_structure` and `passes`. The old exclusive fallback
    here ("objectSets wins outright") dropped the top-level pass entirely for a
    both-arrays plan — its records land in the extraction but never enter the roundtrip.
    Pins the integration point directly, so it cannot revert while the helper test
    (normalize_object_sets) still passes."""
    export_json = {
        "objectSets": [
            {"objects": [
                {"query": "SELECT Id FROM RateCard", "operation": "Upsert", "externalId": "Name"},
                {"query": "SELECT Id FROM Product2", "operation": "Upsert", "externalId": "StockKeepingUnit"},
            ]},
        ],
        "objects": [
            {"query": "SELECT Id FROM Account", "operation": "Upsert", "externalId": "Name"},
            {"query": "SELECT Id FROM Product2", "operation": "Upsert", "externalId": "ProductCode"},
        ],
    }
    result, passes, malformed = m.parse_plan_structure(export_json)
    check("both-array: top-level-only Account reaches plan_structure",
          "Account" in result, sorted(result))
    check("both-array: objectSets RateCard also present",
          "RateCard" in result, sorted(result))
    check("both-array: no false malformed entries", malformed == [], malformed)
    # The top-level pass is unshifted to index 0, ahead of the objectSets pass (index 1).
    check("top-level Account is pass index 0",
          passes["Account"][0][0] == 0, passes.get("Account"))
    check("objectSets RateCard is pass index 1",
          passes["RateCard"][0][0] == 1, passes.get("RateCard"))
    # An object declared in BOTH passes appears twice in `passes`; plan_structure keeps
    # the first (top-level) entry.
    check("Product2 tracked in both passes", len(passes.get("Product2", [])) == 2,
          passes.get("Product2"))
    check("plan_structure keeps Product2's top-level (first) declaration",
          result.get("Product2", {}).get("externalId") == "ProductCode", result.get("Product2"))


def test_top_level_pass_subquery_uses_outer_object(m):
    """pack 168 + round-6: get_object_name_from_query / parse_select_fields now delegate to
    the shared subquery-aware parsers. A top-level pass declaration carrying a SELECT-clause
    subquery must attribute to the OUTER object with the outer field list — not the child
    object with a truncated one (which would skip/mis-transform the outer object's CSV)."""
    export_json = {
        "objects": [
            {"query": "SELECT Id, Name, (SELECT Id FROM Contacts) FROM Account",
             "operation": "Upsert", "externalId": "Name"},
        ],
    }
    result, passes, malformed = m.parse_plan_structure(export_json)
    check("subquery query resolves to the outer object (Account), not the child (Contacts)",
          set(result) == {"Account"}, sorted(result))
    check("subquery is not flagged malformed", malformed == [], malformed)
    check("outer fields are read, not the subquery's",
          result["Account"]["fields"] == ["Id", "Name"], result["Account"]["fields"])
    # The helper functions delegate too (tested by name elsewhere).
    check("get_object_name_from_query is subquery-aware",
          m.get_object_name_from_query("SELECT Id, (SELECT Id FROM Contacts) FROM Account") == "Account")
    check("parse_select_fields drops the subquery's fields",
          m.parse_select_fields("SELECT Id, (SELECT Id FROM Contacts) FROM Account") == ["Id"])


def test_pass2_override_rebuilds_composite_keys(m):
    """A pass-2 objectset_source override is generated with its `$$` key and nested
    `Parent.$$` reference rebuilt from component columns, not left blank (#659 review)."""
    with tempfile.TemporaryDirectory() as d:
        root = Path(d)
        plan, ext, out = root / "plan", root / "ext", root / "out"
        (plan / "objectset_source" / "object-set-2").mkdir(parents=True)
        ext.mkdir()
        (plan / "objectset_source" / "object-set-2" / "Child.csv").write_text(
            "$$Product.StockKeepingUnit$UsageResource.Code,Parent.$$Name$Type,Description\n")
        (ext / "Child.csv").write_text(
            "Product.StockKeepingUnit,UsageResource.Code,Parent.Name,Parent.Type,Description\n"
            "QB-DB,UR-CPU,P1,Usage,hello\n")
        passes = {"Child": [(0, {}), (1, {})]}
        m.generate_objectset_source(str(ext), str(plan), str(out), passes, False)
        row = (out / "objectset_source" / "object-set-2" / "Child.csv").read_text().splitlines()[1].split(",")
        check("pass-2 override: $$ key rebuilt from its components", row[0] == "QB-DB;UR-CPU", repr(row))
        check("pass-2 override: nested Parent.$$ reference rebuilt", row[1] == "P1;Usage", repr(row))
        check("pass-2 override: plain columns still copied", row[2] == "hello", repr(row))
        # #N/A is normalised to blank, and a pass-N Status is kept as extracted (Active),
        # never rewritten to Draft the way the root CSV is: overrides that activate
        # (qb-billing, qb-tax) depend on it.
        (plan / "objectset_source" / "object-set-2" / "Child.csv").write_text(
            "$$Product.StockKeepingUnit$UsageResource.Code,Description,Status\n")
        (ext / "Child.csv").write_text(
            "Product.StockKeepingUnit,UsageResource.Code,Description,Status\n"
            "QB-DB,UR-CPU,#N/A,Active\n")
        m.generate_objectset_source(str(ext), str(plan), str(out), passes, False)
        row = (out / "objectset_source" / "object-set-2" / "Child.csv").read_text().splitlines()[1].split(",")
        check("pass-2 override: #N/A normalised, Status kept as extracted",
              row == ["QB-DB;UR-CPU", "", "Active"], repr(row))
        # A nested reference whose components aren't all extracted verbatim stays blank;
        # no suffix guess (BillingTreatment.BillingPolicy.Name must not become the row's Name).
        (plan / "objectset_source" / "object-set-2" / "Child.csv").write_text(
            "BillingTreatment.$$Name$BillingPolicy.Name,Name\n")
        (ext / "Child.csv").write_text("Name,BillingTreatment.Name\nItem A,Treatment A\n")
        m.generate_objectset_source(str(ext), str(plan), str(out), passes, False)
        row = (out / "objectset_source" / "object-set-2" / "Child.csv").read_text().splitlines()[1].split(",")
        check("pass-2 override: partial nested reference left blank, not guessed",
              row == ["", "Item A"], repr(row))
        # The P;P;P case: no component column at all, but the row has its own Name.
        (plan / "objectset_source" / "object-set-2" / "Child.csv").write_text(
            "DefaultTaxTreatment.$$Name$LegalEntity.Name$TaxPolicy.Name,DefaultTaxTreatment.Name,Name\n")
        (ext / "Child.csv").write_text("Name,DefaultTaxTreatment.Name\nPolicy P,Treatment T\n")
        m.generate_objectset_source(str(ext), str(plan), str(out), passes, False)
        row = (out / "objectset_source" / "object-set-2" / "Child.csv").read_text().splitlines()[1].split(",")
        check("pass-2 override: no components -> blank, never the row's own Name repeated",
              row[0] == "", repr(row))
        check("pass-2 override: plain columns copied as extracted",
              row[1:] == ["Treatment T", "Policy P"], repr(row))
        # The real qb-billing three-component nested reference, all components extracted.
        (plan / "objectset_source" / "object-set-2" / "Child.csv").write_text(
            "BillingTreatment.$$Name$BillingPolicy.Name$LegalEntity.Name\n")
        (ext / "Child.csv").write_text(
            "BillingTreatment.Name,BillingTreatment.BillingPolicy.Name,BillingTreatment.LegalEntity.Name\n"
            "BT USA,Billing Policy - Advance,Default Legal Entity - US\n")
        m.generate_objectset_source(str(ext), str(plan), str(out), passes, False)
        line = (out / "objectset_source" / "object-set-2" / "Child.csv").read_text().splitlines()[1]
        check("pass-2 override: three-component nested reference rebuilt",
              line == "BT USA;Billing Policy - Advance;Default Legal Entity - US", repr(line))
        # A code blanked by extraction is restored from the org code map before the key is built.
        (plan / "objectset_source" / "object-set-2" / "Child.csv").write_text(
            "$$Product.StockKeepingUnit$UsageResource.Code\n")
        (ext / "Child.csv").write_text(
            "Product.StockKeepingUnit,UsageResource.Code,UsageResource.Name\nQB-DB,#N/A,CPU Time\n")
        m.generate_objectset_source(str(ext), str(plan), str(out), passes, False,
                                    code_map={"Child": {"UsageResource.Code": {"CPU Time": "UR-CPU"}}})
        line = (out / "objectset_source" / "object-set-2" / "Child.csv").read_text().splitlines()[1]
        check("pass-2 override: code backfilled from the org map before the key is built",
              line == "QB-DB;UR-CPU", repr(line))


def test_composite_keys_drop_empty_parts(m):
    """A `$$` value drops its empty parts, as SFDMU 5.8.0 does when it builds the target-side
    key (`MigrationJobTask._getRecordFieldValue`). Keeping one (`A;B;0;` for a blank
    UpperBound) never matches, so an Upsert inserts a duplicate (todo 298: qb-rates RABT,
    qb-pcm ProductRelatedComponent)."""
    check("join_composite_parts: trailing empty part dropped",
          m.join_composite_parts(["P", "RC", "0", ""]) == "P;RC;0")
    check("join_composite_parts: leading and middle empty parts dropped",
          m.join_composite_parts(["", "QB-API", "", "PCG"]) == "QB-API;PCG")
    check("join_composite_parts: all empty -> blank", m.join_composite_parts(["", ""]) == "")
    # Root path: align_columns builds the absent $$ column from its components.
    headers, rows = m.align_columns(
        ["Product.StockKeepingUnit", "LowerBound", "UpperBound"], [["QB-DB", "0", ""]],
        ["$$Product.StockKeepingUnit$LowerBound$UpperBound", "UpperBound"], "Child")
    check("align_columns: built $$ key omits the blank UpperBound", rows[0][0] == "QB-DB;0", repr(rows))
    # #N/A components normalised to blank are dropped too, not left as ';;'.
    rows = m.normalize_na_values([["#N/A;QB-API;#N/A;PCG"]], ["$$A$B$C$D"])
    check("normalize_na_values: #N/A parts dropped from a $$ value", rows[0][0] == "QB-API;PCG", repr(rows))
    # Pass-N override path.
    with tempfile.TemporaryDirectory() as d:
        root = Path(d)
        plan, ext, out = root / "plan", root / "ext", root / "out"
        (plan / "objectset_source" / "object-set-2").mkdir(parents=True)
        ext.mkdir()
        (plan / "objectset_source" / "object-set-2" / "Child.csv").write_text(
            "$$Product.StockKeepingUnit$LowerBound$UpperBound\n")
        (ext / "Child.csv").write_text("Product.StockKeepingUnit,LowerBound,UpperBound\nQB-DB,0,\n")
        m.generate_objectset_source(str(ext), str(plan), str(out), {"Child": [(0, {}), (1, {})]}, False)
        line = (out / "objectset_source" / "object-set-2" / "Child.csv").read_text().splitlines()[1]
        check("pass-2 override: rebuilt $$ key omits the blank part", line == "QB-DB;0", repr(line))


def test_excluded_uses_js_truthiness(m):
    """pack 168 + round-7: `excluded` is read with SFDMU's JS truthiness. `[]`/`{}` are
    falsy in Python but truthy in JS, so SFDMU skips such a declaration — this parse must
    too (else the object enters plan_structure and its raw CSV is transformed/synced).
    Falsy JS values (`0`, `False`, absent) leave the object live."""
    excluded_js_truthy = {"objects": [
        {"query": "SELECT Id FROM Account", "operation": "Upsert", "externalId": "Name", "excluded": []},
        {"query": "SELECT Id FROM Product2", "operation": "Upsert", "externalId": "StockKeepingUnit", "excluded": {}},
    ]}
    result, _, malformed = m.parse_plan_structure(excluded_js_truthy)
    check("excluded: [] / {} are JS-truthy -> both dropped from plan_structure",
          result == {}, sorted(result))
    check("JS-truthy excluded declarations are not flagged malformed", malformed == [], malformed)
    # Falsy JS values keep the object live.
    live = {"objects": [
        {"query": "SELECT Id FROM Account", "operation": "Upsert", "externalId": "Name", "excluded": 0},
        {"query": "SELECT Id FROM Product2", "operation": "Upsert", "externalId": "SKU", "excluded": False},
    ]}
    result2, _, _ = m.parse_plan_structure(live)
    check("excluded: 0 / False are JS-falsy -> objects stay live",
          set(result2) == {"Account", "Product2"}, sorted(result2))


def test_differently_keyed_object_keeps_plan_schema(m):
    """An extraction aligned to a reference plan keeps the plan's own columns for an object the
    plan lists in `$ownSchemaObjects` (todo 319, #666 review). q3-rates keys RateCardEntry with the selling
    model, and qb-rates' four-part headers would drop it, so IS001's two entries (One Time 9.99,
    none 3) came out with the same key and a reload duplicated one. Objects keyed the same way
    still take the reference schema."""
    repo = Path(__file__).resolve().parent.parent.parent
    q3 = repo / "datasets/sfdmu/q3/en-US/q3-rates"
    qb = repo / "datasets/sfdmu/qb/en-US/qb-rates"
    with tempfile.TemporaryDirectory() as td:
        td = Path(td)
        plan, extraction, out = td / "plan", td / "extraction", td / "out"
        shutil.copytree(q3, plan, ignore=shutil.ignore_patterns("source", "target", "reports"))
        extraction.mkdir()
        # A raw extraction: individual columns only, no $$ keys (SFDMU never writes them).
        (extraction / "RateCardEntry.csv").write_text(
            "Product.StockKeepingUnit,RateCard.Name,RateCard.Type,UsageResource.Code,"
            "RateUnitOfMeasure.UnitCode,ProductSellingModel.Name,Rate,Status\n"
            "IS001,Internet Service Pack,Base,DS,USD,One Time,9.99,Active\n"
            "IS001,Internet Service Pack,Base,DS,USD,,3,Active\n", encoding="utf-8")
        # The header SFDMU writes for the q3 tier query (measured): it adds the parent entry's
        # key fields, RateCardEntry.ProductSellingModel.Name included.
        (extraction / "RateAdjustmentByTier.csv").write_text(
            "AdjustmentType,AdjustmentValue,LowerBound,UpperBound,Product.StockKeepingUnit,"
            "RateCardEntry.RateCard.Name,RateUnitOfMeasure.UnitCode,UsageResource.Code,"
            "RateCardEntry.Product.StockKeepingUnit,RateCardEntry.UsageResource.Code,"
            "RateCardEntry.RateUnitOfMeasure.UnitCode,RateCardEntry.ProductSellingModel.Name\n"
            "Percentage,5,1,10,IS001,Internet Service Pack,USD,DS,IS001,DS,USD,One Time\n",
            encoding="utf-8")
        (extraction / "RateCard.csv").write_text(
            "Name,Type,EffectiveFrom\nInternet Service Pack,Base,2025-01-01T00:00:00.000+0000\n",
            encoding="utf-8")
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            m.process_extraction(str(extraction), str(plan), str(out), diff_only=False,
                                 copy_to_plan=False, verbose=False, reference_plan_dir=str(qb))
        with open(out / "RateCardEntry.csv", newline="", encoding="utf-8") as fh:
            rows = list(csv.reader(fh))
        key = "$$Product.StockKeepingUnit$RateCard.Name$UsageResource.Code$RateUnitOfMeasure.UnitCode$ProductSellingModel.Name"
        check("RateCardEntry keeps the plan's five-part key column", key in rows[0], rows[0][:3])
        if key in rows[0]:
            i = rows[0].index(key)
            vals = [r[i] for r in rows[1:]]
            check("the two IS001 entries keep distinct keys", len(set(vals)) == 2, vals)
        check("the run says why it kept the plan's schema",
              "RateCardEntry: plan keeps its own schema" in buf.getvalue(), buf.getvalue()[-300:])
        with open(out / "RateAdjustmentByTier.csv", newline="", encoding="utf-8") as fh:
            rabt_headers = next(csv.reader(fh))
        check("the tiers keep their five-part RateCardEntry reference",
              "RateCardEntry." + key in rabt_headers, [h for h in rabt_headers if h.startswith("RateCardEntry.")])
        if "RateCardEntry." + key in rabt_headers:
            with open(out / "RateAdjustmentByTier.csv", newline="", encoding="utf-8") as fh:
                rabt = list(csv.DictReader(fh))
            got = rabt[0]["RateCardEntry." + key]
            check("the tier's reference value matches its entry's key",
                  got == "IS001;Internet Service Pack;DS;USD;One Time", got)
        with open(out / "RateCard.csv", newline="", encoding="utf-8") as fh:
            rc_headers = next(csv.reader(fh))
        with open(qb / "RateCard.csv", newline="", encoding="utf-8") as fh:
            qb_headers = next(csv.reader(fh))
        check("a same-keyed object (RateCard) still takes the reference schema",
              rc_headers == qb_headers, rc_headers)


def test_own_schema_objects_is_validated(m):
    """`$ownSchemaObjects` must be a list of names: a bare string would become a set of letters
    and silently turn the opt-in off. An unknown name is reported rather than ignored."""
    for value, should_fail in (("RateCardEntry", True), (["RateCardEntry", 3], True),
                               (["NotAPlanObject"], False)):
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            plan, extraction = td / "plan", td / "extraction"
            plan.mkdir(); extraction.mkdir()
            (plan / "export.json").write_text(json.dumps({"$ownSchemaObjects": value, "objects": [
                {"query": "SELECT Name FROM Account", "operation": "Upsert", "externalId": "Name"}]}),
                encoding="utf-8")
            (extraction / "Account.csv").write_text("Name\nAcme\n", encoding="utf-8")
            buf = io.StringIO()
            try:
                with contextlib.redirect_stdout(buf):
                    m.process_extraction(str(extraction), str(plan), str(td / "out"), diff_only=False,
                                         copy_to_plan=False, verbose=False, reference_plan_dir=None)
                failed = False
            except SystemExit:
                failed = True
            if should_fail:
                check(f"$ownSchemaObjects={value!r} is refused", failed and "CRITICAL" in buf.getvalue(),
                      buf.getvalue()[-200:])
            else:
                check("an unknown $ownSchemaObjects name is reported",
                      not failed and "NotAPlanObject" in buf.getvalue(), buf.getvalue()[-200:])


def main():
    print("=" * 80)
    print("post_process_extraction.py regression guard (pack 182)")
    print("=" * 80)
    m = _load_module()
    test_non_string_query_is_guarded(m)
    test_well_formed_query_unchanged(m)
    test_whole_plan_parse_records_malformed_entry(m)
    test_non_string_external_id_is_guarded(m)
    test_copy_to_plan_refuses_on_malformed_query(m)
    test_both_array_plan_prepends_top_level_pass(m)
    test_top_level_pass_subquery_uses_outer_object(m)
    test_excluded_uses_js_truthiness(m)
    test_pass2_override_rebuilds_composite_keys(m)
    test_composite_keys_drop_empty_parts(m)
    test_differently_keyed_object_keeps_plan_schema(m)
    test_own_schema_objects_is_validated(m)
    print("=" * 80)
    return harness.finish()


if __name__ == "__main__":
    sys.exit(main())
