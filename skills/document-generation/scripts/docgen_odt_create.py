"""
Create an OmniDataTransform (Extract or Transform) from a JSON spec file.

Supports creating ODTs from scratch — no source ODT required.
Handles all item types: object queries, field mappings, pass-throughs,
formulas, and array builders.

Org access: writes.

Exit codes: 0 the ODT and all its items were created (or --dry-run, --example); 1 the ODT or an item is not shown
to be created; 2 wrong options, a spec that cannot be used, no `sf` CLI, or an org that cannot be read.

Each run creates a new ODT. After exit 1 an ODT without all its items may be left in the org.
Read the result back with docgen_odt_validate.py, in the same folder, once the run ends.

Usage:
  python3 "<skill_dir>/scripts/docgen_odt_create.py" spec.json --target-org dev-scratch
  python3 "<skill_dir>/scripts/docgen_odt_create.py" spec.json --dry-run

Spec file format (see --example for a full template):
  python3 "<skill_dir>/scripts/docgen_odt_create.py" --example extract > my_extract_spec.json
  python3 "<skill_dir>/scripts/docgen_odt_create.py" --example transform > my_transform_spec.json
"""
import json
import os
import re
import shlex
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE / "_shared")]
_no_bytecode = sys.dont_write_bytecode
sys.dont_write_bytecode = True  # a run leaves no __pycache__ in the skill's folder
try:
    from _odt_cli import OdtArgumentParser, OneOrg, check_org, refusal_detail, run_query, stop  # noqa: E402
    from _soql import soql_escape  # noqa: E402
finally:
    sys.dont_write_bytecode = _no_bytecode


RECORD_ID = re.compile(r"[A-Za-z0-9]{15}|[A-Za-z0-9]{18}")

EXTRACT_EXAMPLE = {
    "_comment": "Extract ODT spec — queries org data for a document template",
    "odt": {
        "Name": "MyDocGenExtract",
        "Type": "Extract",
        "InputType": "JSON",
        "OutputType": "JSON",
        "IsActive": True,
        "IsFieldLevelSecurityEnabled": True,
        "IsNullInputsIncludedInOutput": False,
        "IsManagedUsingStdDesigner": False,
        "VersionNumber": 1,
    },
    "items": [
        {
            "_comment": "Object query — joins Invoice to its parent Account",
            "type": "object_query",
            "InputObjectName": "Invoice",
            "InputFieldName": "Id",
            "OutputFieldName": "Invoice",
            "OutputObjectName": "json",
            "InputObjectQuerySequence": 1,
            "FilterOperator": "=",
            "FilterValue": "Id",
            "FilterGroup": "0",
        },
        {
            "_comment": "Object query — join Account from Invoice",
            "type": "object_query",
            "InputObjectName": "Account",
            "InputFieldName": "Id",
            "OutputFieldName": "Invoice:Account",
            "OutputObjectName": "json",
            "InputObjectQuerySequence": 2,
            "FilterOperator": "=",
            "FilterValue": "Invoice:BillingAccountId",
            "FilterGroup": "0",
        },
        {
            "_comment": "Field mapping — extracts a field from the queried data",
            "type": "field_mapping",
            "InputFieldName": "Invoice:DocumentNumber",
            "OutputFieldName": "InvoiceNumber",
            "OutputObjectName": "json",
            "OutputCreationSequence": 1,
        },
        {
            "_comment": "Field mapping — traversal path uses colons, not dots",
            "type": "field_mapping",
            "InputFieldName": "Invoice:Account:Name",
            "OutputFieldName": "AccountName",
            "OutputObjectName": "json",
            "OutputCreationSequence": 1,
        },
    ],
}

TRANSFORM_EXAMPLE = {
    "_comment": "Transform ODT spec — reshapes Extract output for template tokens",
    "odt": {
        "Name": "MyDocGenTransform",
        "Type": "Transform",
        "InputType": "JSON",
        "OutputType": "JSON",
        "IsActive": True,
        "IsFieldLevelSecurityEnabled": True,
        "IsNullInputsIncludedInOutput": False,
        "IsManagedUsingStdDesigner": False,
        "VersionNumber": 1,
    },
    "items": [
        {
            "_comment": "Pass-through — maps Extract output directly to template token",
            "type": "passthrough",
            "InputFieldName": "InvoiceNumber",
            "OutputFieldName": "InvoiceNumber",
            "OutputObjectName": "json",
            "OutputCreationSequence": 1,
        },
        {
            "_comment": "Formula — builds an array for repeating sections",
            "type": "formula",
            "OutputFieldName": "Formula",
            "OutputObjectName": "Formula",
            "FormulaExpression": "LIST(InvoiceLines, 'InvoiceLineNumber', InvoiceLineNumber, 'Description', Description, 'TotalAmount', TotalAmount)",
            "FormulaResultPath": "InvoiceLines",
            "FormulaSequence": 1,
            "OutputCreationSequence": 0,
        },
        {
            "_comment": "Object output — passes a formula array to template",
            "type": "object_output",
            "InputFieldName": "InvoiceLines",
            "OutputFieldName": "InvoiceLines",
            "OutputObjectName": "json",
            "OutputFieldFormat": "Object",
            "OutputCreationSequence": 1,
        },
    ],
}


def create_record(path, body, org, dry_run=False):
    """(id, None) for a record that the org created, else (None, why).

    Only exit 0, `success` as true and an id in the form of a record's id show a new record. Nothing is sent again.
    `why` is a fixed text, and for a refusal also the codes and fields that `refusal_detail` gives. Nothing else that
    the org or the CLI answered is printed, except an id that comes with a failure. Every `why` ends with `check_first`,
    but for a refusal and a CLI that did not start. A refusal is a list of errors, each with a code that is not blank.
    """
    check_first = "it may exist, so check the org before running again"
    if dry_run:
        print(f"  [DRY RUN] POST {path}")
        print(f"    Body: {json.dumps(body, indent=2)[:200]}...")
        return "DRY_RUN_ID", None

    tmp_path = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w", suffix=".json", delete=False
        ) as f:
            json.dump(body, f)
            tmp_path = f.name

        try:
            result = subprocess.run(
                ["sf", "api", "request", "rest", "--method", "POST",
                 "--body", f"@{tmp_path}", path, "--target-org", org],
                capture_output=True, text=True,
            )
            answer = json.loads(result.stdout)
        except FileNotFoundError:
            return None, "the Salesforce CLI could not be started"
        except OSError:  # it can come after the start
            return None, f"the call to the Salesforce CLI failed: {check_first}"
        except ValueError:
            return None, f"no answer that can be read: {check_first}"
    finally:
        if tmp_path:
            try:
                os.unlink(tmp_path)
            except OSError:
                pass

    if (isinstance(answer, list) and answer
            and all(isinstance(error, dict) and isinstance(error.get("errorCode"), str)
                    and error["errorCode"].strip() for error in answer)):
        return None, f"the org refused it{refusal_detail(answer)}"
    success = isinstance(answer, dict) and answer.get("success") is True
    new_id = answer.get("id") if success else None
    is_id = isinstance(new_id, str) and bool(RECORD_ID.fullmatch(new_id))
    if success and result.returncode != 0:
        named = f" with the id {new_id}" if is_id else ""
        return None, ("the Salesforce CLI reported a failure, but its answer looks like a created record"
                      f"{named}: {check_first}")
    if not is_id:
        return None, f"the answer does not show a new record: {check_first}"
    return new_id, None


def build_item_body(item_spec, odt_id, odt_name):
    body = {
        "Name": odt_name,
        "OmniDataTransformationId": odt_id,
        "OutputObjectName": item_spec.get("OutputObjectName", "json"),
    }

    skip_keys = {"_comment", "type"}
    for k, v in item_spec.items():
        if k not in skip_keys and v is not None:
            body[k] = v

    item_type = item_spec.get("type", "")
    if item_type in ("field_mapping", "passthrough", "object_output"):
        ocs = body.get("OutputCreationSequence")
        if ocs is not None and ocs != 1:
            print(f"  ⚠ WARNING: OutputCreationSequence={ocs} on field mapping "
                  f"'{body.get('OutputFieldName', '?')}' — must be 1 for "
                  f"non-formula items to produce output. Forcing to 1.",
                  file=sys.stderr)
            body["OutputCreationSequence"] = 1

    # A value that is not text, such as a number, is sent as it is: these warnings are about text only.
    if item_type == "object_query" and isinstance(body.get("FilterValue"), str):
        fv = body["FilterValue"]
        ifn = body.get("InputFieldName", "")
        ofn = body.get("OutputFieldName", "")

        if fv and ":" not in fv and not fv.startswith("'") and fv != "Id":
            print(f"  ⚠ WARNING: FilterValue '{fv}' on '{ofn}' "
                  f"is a bare literal — must be single-quoted (e.g., \"'{fv}'\") "
                  f"to generate a WHERE condition. Unquoted literals are silently ignored.",
                  file=sys.stderr)

        if fv and ":" in fv and fv.endswith(":Id") and ifn == "Id":
            print(f"  ⚠ WARNING: InputFieldName='Id' with FilterValue='{fv}' on '{ofn}' "
                  f"— this means WHERE Target.Id = Parent.Id (self-join). "
                  f"For child-of joins, InputFieldName should be the child's FK field "
                  f"(e.g., 'QuoteId', 'ParentId'). For FK lookups, FilterValue "
                  f"should reference the FK field (e.g., 'Parent:Product2Id').",
                  file=sys.stderr)

    return body


def create_odt(spec, org, dry_run=False):
    odt_body = dict(spec["odt"])
    odt_name = odt_body["Name"]

    if odt_body.get("Type") == "Transform":
        if not odt_body.get("InputType"):
            print(f"  ⚠ WARNING: Transform missing InputType — adding 'JSON' "
                  f"(Designer blocks without it).", file=sys.stderr)
            odt_body["InputType"] = "JSON"
        if not odt_body.get("TargetOutputFileName"):
            target = f"{odt_name}(Version 1)"
            print(f"  ⚠ WARNING: Transform missing TargetOutputFileName — "
                  f"adding '{target}' (Designer blocks without it).",
                  file=sys.stderr)
            odt_body["TargetOutputFileName"] = target

    print(f"Creating ODT: {odt_name} (Type={odt_body['Type']})")
    odt_id, why = create_record("/services/data/v68.0/sobjects/OmniDataTransform", odt_body, org, dry_run)
    if odt_id is None:
        print(f"ERROR: creating the ODT is not proven, and no item was sent: {why}", file=sys.stderr)
        sys.exit(1)
    print(f"  Created: {odt_id}")

    items = spec.get("items", [])
    print(f"\nCreating {len(items)} items...")

    success_count = 0
    error_count = 0

    for i, item_spec in enumerate(items, 1):
        item_type = item_spec.get("type", "unknown")
        out_field = item_spec.get("OutputFieldName", "?")
        body = build_item_body(item_spec, odt_id, odt_name)

        item_id, why = create_record("/services/data/v68.0/sobjects/OmniDataTransformItem", body, org, dry_run)
        if item_id is not None:
            print(f"  [{i}/{len(items)}] ✓ {item_type}: {out_field} ({item_id})")
            success_count += 1
        else:
            print(f"  [{i}/{len(items)}] ✗ {out_field} — creating the item is not proven: {why}")
            error_count += 1

    print(f"\nDone: {success_count} created, {error_count} failed")
    if error_count > 0:
        sys.exit(1)
    if odt_id != "DRY_RUN_ID":
        print(f"ODT Id: {odt_id}")
        formula_items = [i for i in items if i.get("type") == "formula"]
        if formula_items and not dry_run:
            _check_formula_converted(odt_id, org)
        print(f"\nNext steps:")
        validate_script = shlex.quote(str(HERE / "docgen_odt_validate.py"))
        print(f"  1. Validate: python3 {validate_script} {shlex.quote(odt_id)} --target-org <the same org>")
        print(f"  2. Re-toggle if editing items later:")
        print(f"     sf api request rest --method PATCH --body @/tmp/p.json ...")

    return odt_id


def _check_formula_converted(odt_id, org):
    """Warn if any formula items have null FormulaConverted (unsupported function)."""
    escaped_id = soql_escape(odt_id)
    query = (
        f"SELECT FormulaExpression, FormulaConverted, FormulaResultPath "
        f"FROM OmniDataTransformItem "
        f"WHERE OmniDataTransformationId = '{escaped_id}' "
        f"AND FormulaExpression != null"
    )
    bad = [r for r in run_query(query, org) or [] if not r.get("FormulaConverted")]
    if bad:
        print(f"\n⚠ WARNING: {len(bad)} formula(s) have null FormulaConverted "
              f"(unsupported function — will silently produce no output):")
        for r in bad:
            print(f"    {r.get('FormulaResultPath','?')}: {r.get('FormulaExpression','?')}")


def read_spec(path):
    """The spec in the file. Exit 2 with one line when it cannot be used, before anything is sent."""
    try:
        with open(path) as f:
            spec = json.load(f)
    except OSError:
        stop(f"the spec file is missing or cannot be read: {path}")
    except ValueError:
        stop(f"the spec file is not JSON: {path}")
    odt = spec.get("odt") if isinstance(spec, dict) else None
    if not isinstance(odt, dict):
        stop("the spec needs an 'odt' key that holds the ODT's fields")
    for field in ("Name", "Type"):
        if not isinstance(odt.get(field), str) or not odt[field].strip():
            stop(f"the spec's 'odt' needs a {field}")
    items = spec.get("items", [])
    if not isinstance(items, list) or not all(isinstance(item, dict) for item in items):
        stop("the spec's 'items' must be a list of objects")
    for number, item in enumerate(items, 1):
        if any(key.lower() == "omnidatatransformationid" for key in item):  # the org ignores the case of a field's name
            stop(f"the spec's item {number} sets OmniDataTransformationId; remove it, as each item goes to the new ODT")
    return spec


def main():
    parser = OdtArgumentParser(description=__doc__)
    parser.add_argument("spec", nargs="?", help="Path to spec JSON file")
    parser.add_argument("--target-org", action=OneOrg,
                        help="sf CLI alias or username of the org; not needed with --dry-run or --example")
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Print API calls without executing",
    )
    parser.add_argument(
        "--example",
        choices=["extract", "transform"],
        help="Print an example spec file and exit",
    )
    args = parser.parse_args()

    if args.example:
        example = EXTRACT_EXAMPLE if args.example == "extract" else TRANSFORM_EXAMPLE
        print(json.dumps(example, indent=2))
        return

    if not args.spec:
        parser.error("spec file required (or use --example)")

    if not args.target_org and not args.dry_run:
        stop("give the org with --target-org (or use --dry-run)")

    spec = read_spec(args.spec)
    if not args.dry_run:
        check_org(args.target_org)
    create_odt(spec, args.target_org, args.dry_run)


if __name__ == "__main__":
    main()
