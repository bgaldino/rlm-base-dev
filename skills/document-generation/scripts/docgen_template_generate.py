"""
Trigger full document generation (DGP) via REST API and poll for completion.

Creates a DocumentGenerationProcess record, polls until completion, and
returns the generated ContentDocument ID(s). Supports both ODT-based and
ContextService-based templates.

This enables end-to-end template testing from the CLI: verify that an
Extract + Transform + .docx template produces a valid document, without
needing to click through the UI.

Org access: writes.

Exit codes: 0 the document was generated (or --dry-run); 1 a template the org does not hold, a failed lookup, a process
that is not shown to be created, that ended in failure, that could not be read five times in a row, or that did not end
within --timeout; 2 wrong options, no `sf` CLI, or an org that cannot be read.

Each run starts a new process. After a timeout the process is still in the org and may yet end: look at its Status by
the DGP Id that the run printed before you run again.

Usage:
  python3 "<skill_dir>/scripts/docgen_template_generate.py" --record-id 0Q0XXXXXXXXXXXXAAA --template-id 2dtXXXXXXXXXXXXAAA --target-org dev-scratch
  python3 "<skill_dir>/scripts/docgen_template_generate.py" --record-id 0Q0XXXXXXXXXXXXAAA --template-id 2dtXXXXXXXXXXXXAAA --target-org dev-scratch --title "Test Quote Proposal"
  python3 "<skill_dir>/scripts/docgen_template_generate.py" --record-id 0Q0XXXXXXXXXXXXAAA --template-id 2dtXXXXXXXXXXXXAAA --target-org dev-scratch --json
  python3 "<skill_dir>/scripts/docgen_template_generate.py" --record-id 0Q0XXXXXXXXXXXXAAA --template-id 2dtXXXXXXXXXXXXAAA --target-org dev-scratch --dry-run
"""
import json
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE / "_shared")]
_no_bytecode = sys.dont_write_bytecode
sys.dont_write_bytecode = True  # a run leaves no __pycache__ in the skill's folder
try:
    from _odt_cli import OdtArgumentParser, OneOrg, check_org, run_query, stop  # noqa: E402
    from _soql import soql_escape  # noqa: E402
    from docgen_odt_create import create_record  # noqa: E402
finally:
    sys.dont_write_bytecode = _no_bytecode


ORG_TEXT_LIMIT = 500


def text_rows(fields, source, org, nullable=()):
    """The rows of `SELECT <fields> <source>`, or None after one line on stderr: a field that is not text is a failed
    query, and only a field in `nullable` may be null."""
    rows = run_query(f"SELECT {', '.join(fields)} {source}", org, fields)
    if rows is None:  # run_query printed why
        return None
    if not all(isinstance(row[field], str) or (row[field] is None and field in nullable)
               for row in rows for field in fields):
        print("ERROR: a query to the org failed, or its answer could not be read", file=sys.stderr)
        return None
    return rows


def rows_or_exit(fields, source, org, nullable=()):
    """`text_rows`, or exit 1 when the query failed."""
    rows = text_rows(fields, source, org, nullable)
    if rows is None:
        sys.exit(1)
    return rows


def resolve_template(template_id, org):
    """Look up DocumentTemplate to determine mapping method."""
    records = rows_or_exit(["Id", "Name", "TokenMappingMethodType"],
                           f"FROM DocumentTemplate WHERE Id = '{soql_escape(template_id)}'", org,
                           nullable=["TokenMappingMethodType"])
    if not records:
        print(f"ERROR: DocumentTemplate '{template_id}' not found", file=sys.stderr)
        sys.exit(1)
    return records[0]


def resolve_content_version(template_id, template_name, org):
    """The latest ContentVersion Id of the file this template version is linked to, or None when there is no file.

    Without a link, the newest library file with the template's name. Versions share a name, so a link that cannot be
    read, or several, is an error and not a reason to search by name. A query that failed is exit 1, not "no file".
    """
    links = rows_or_exit(["ContentDocumentId"],
                         f"FROM DocumentTemplateContentDoc WHERE DocumentTemplateId = '{soql_escape(template_id)}'", org)
    linked = {r["ContentDocumentId"] for r in links}
    if len(linked) > 1:
        print(f"ERROR: the template is linked to several files: {', '.join(sorted(linked))}.", file=sys.stderr)
        sys.exit(1)
    if linked:
        return _latest_version(linked.pop(), org)
    libraries = rows_or_exit(["Id"], "FROM ContentWorkspace "
                             "WHERE DeveloperName = 'DocgenDocumentTemplateLibrary' LIMIT 1", org)
    if not libraries:
        return None
    documents = rows_or_exit(["Id"], f"FROM ContentDocument "
                             f"WHERE Title = '{soql_escape(template_name)}' "
                             f"AND Id IN (SELECT ContentDocumentId FROM ContentWorkspaceDoc "
                             f"WHERE ContentWorkspaceId = '{soql_escape(libraries[0]['Id'])}') "
                             f"ORDER BY CreatedDate DESC LIMIT 1", org)
    if not documents:
        return None
    return _latest_version(documents[0]["Id"], org)


def _latest_version(doc_id, org):
    records = rows_or_exit(["Id"], f"FROM ContentVersion "
                           f"WHERE ContentDocumentId = '{soql_escape(doc_id)}' "
                           f"ORDER BY VersionNumber DESC LIMIT 1", org)
    return records[0]["Id"] if records else None


def build_dgp_body(record_id, template_id, title=None, generate_only=False,
                   mapping_method=None, template_name=None,
                   template_content_version_id=None):
    """Build the DGP payload without mutating the target org."""
    dgp_type = "Generate" if generate_only else "GenerateAndConvert"

    body = {
        "Type": dgp_type,
        "ReferenceObject": record_id,
        "DocumentTemplateId": template_id,
        "DocGenApiVersionType": "Advanced",
        "DocumentInputType": "DocumentTemplate",
    }

    request_text = {"keepIntermediate": True}
    request_text["title"] = title or template_name or "GeneratedDocument"

    if template_content_version_id:
        request_text["templateContentVersionId"] = template_content_version_id

    body["RequestText"] = json.dumps(request_text, separators=(",", ":"))

    if mapping_method == "ContextService":
        body["DocGenAdditionalInputType"] = "ContextService"
        # This field is the parent entity Id, not a Context API runtime inputData payload.
        body["DocGenAdditionalInput"] = record_id
    else:
        body["DataRaptorInput"] = json.dumps({"Id": record_id})

    return body


def poll_dgp(dgp_id, org, timeout=120):
    """Poll DGP status until completion or timeout."""
    start = time.time()
    last_status = None
    escaped_id = soql_escape(dgp_id)
    consecutive_errors = 0

    while time.time() - start < timeout:
        records = text_rows(["Id", "Status", "ResponseText", "ReferenceObject"],
                            f"FROM DocumentGenerationProcess WHERE Id = '{escaped_id}'", org,
                            nullable=["Status", "ResponseText", "ReferenceObject"])
        if not records:
            consecutive_errors += 1
            if consecutive_errors >= 5:
                print(f"ERROR: Query failed {consecutive_errors} times in a row",
                      file=sys.stderr)
                return None
            time.sleep(3)
            continue
        consecutive_errors = 0

        dgp = records[0]
        status = dgp.get("Status")

        if status != last_status:
            elapsed = int(time.time() - start)
            print(f"  [{elapsed}s] Status: {status}")
            last_status = status

        if status in ("Completed", "Success"):
            return dgp
        elif status in ("Failure", "Blocked", "Failed", "Error"):  # 264 picklist: Failure, Blocked
            return dgp

        time.sleep(3)

    print(f"ERROR: Timed out after {timeout}s (last status: {last_status})",
          file=sys.stderr)
    return None


def extract_content_ids(response_text):
    """Parse ResponseText to extract ContentVersion IDs.

    ResponseText format is comma-separated ContentVersion IDs (068 prefix):
      "068xx000001ABC,068xx000001DEF"
    First ID is typically the .docx (intermediate), second is the .pdf (final).
    """
    if not response_text:
        return []
    try:
        data = json.loads(response_text)
        if isinstance(data, dict):
            return [data]
        elif isinstance(data, list):
            return data
    except (json.JSONDecodeError, ValueError):
        pass
    return [s.strip() for s in response_text.split(",") if s.strip()]


def org_text(text):
    """What a failure may show of the org's own text: one line of printable characters, at most ORG_TEXT_LIMIT."""
    line = "".join(char for char in " ".join(text.split()) if char.isprintable())
    return line if len(line) <= ORG_TEXT_LIMIT else f"{line[:ORG_TEXT_LIMIT]}..."


def main():
    parser = OdtArgumentParser(description=__doc__)
    parser.add_argument("--record-id", required=True,
                        help="Source record Id (e.g., Quote Id)")
    parser.add_argument("--template-id", required=True,
                        help="DocumentTemplate Id (2dt prefix)")
    parser.add_argument("--target-org", action=OneOrg, required=True,
                        help="sf CLI alias or username of the org")
    parser.add_argument("--title", help="Custom document filename (default: the template's name)")
    parser.add_argument("--json", action="store_true", dest="json_output",
                        help="Output full DGP record as JSON on completion")
    parser.add_argument("--timeout", type=int, default=120,
                        help="Max seconds to poll, 1 or more (default: 120)")
    parser.add_argument("--no-convert", action="store_true",
                        help="Generate .docx only, skip PDF conversion")
    parser.add_argument("--dry-run", action="store_true",
                        help="Print the DGP payload without creating a DocumentGenerationProcess")

    args = parser.parse_args()
    for option, value in (("--record-id", args.record_id), ("--template-id", args.template_id)):
        if not value.strip():
            stop(f"{option} is blank, as an unset shell variable gives; give the record's id")
    if args.timeout < 1:
        stop(f"--timeout must be 1 or more, got: {args.timeout}")
    check_org(args.target_org)

    template = resolve_template(args.template_id, args.target_org)
    mapping_method = template.get("TokenMappingMethodType")

    print(f"Template: {template['Name']} (Method: {mapping_method})")
    print(f"Record: {args.record_id}")
    print(f"Type: {'Generate' if args.no_convert else 'GenerateAndConvert'}")

    body = build_dgp_body(
        args.record_id,
        args.template_id,
        title=args.title,
        generate_only=args.no_convert,
        mapping_method=mapping_method,
        template_name=template["Name"],
        template_content_version_id=resolve_content_version(template["Id"], template["Name"], args.target_org),
    )
    if args.dry_run:
        print("\nDry-run DGP payload:")
        print(json.dumps(body, indent=2, sort_keys=True))
        return

    dgp_id, why = create_record("/services/data/v68.0/sobjects/DocumentGenerationProcess", body, args.target_org)
    if dgp_id is None:
        print(f"ERROR: the generation process is not shown to be created: {why}", file=sys.stderr)
        sys.exit(1)
    print(f"DGP Id: {dgp_id}")
    print(f"Polling (timeout: {args.timeout}s)...")

    dgp = poll_dgp(dgp_id, args.target_org, timeout=args.timeout)

    if not dgp:
        sys.exit(1)

    status = dgp.get("Status")
    if status in ("Completed", "Success"):
        print(f"\nDocument generated successfully.")
        content_ids = extract_content_ids(dgp.get("ResponseText"))
        if content_ids:
            print(f"Output files ({len(content_ids)}):")
            for cid in content_ids:
                if isinstance(cid, dict):
                    cv = cid.get("contentVersionId", "?")
                    cd = cid.get("contentDocumentId", "?")
                    print(f"  ContentVersion: {cv}")
                    print(f"  ContentDocument: {cd}")
                else:
                    print(f"  ContentVersion: {cid}")
        if args.json_output:
            print(json.dumps(dgp, indent=2))
    else:
        print(f"ERROR: the generation failed (status: {status})", file=sys.stderr)
        response = org_text(dgp["ResponseText"] or "")
        if response:
            print(f"The org's text: {response}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
