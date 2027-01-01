"""
Manage DocumentTemplate lifecycle programmatically via Salesforce REST/CLI.

Supports the full template lifecycle: list, inspect, activate/deactivate,
upload/replace binary, create new templates, and download source or output files.

Usage:
  python3 "<skill_dir>/scripts/docgen_template_manage.py" list --org dev-scratch
  python3 "<skill_dir>/scripts/docgen_template_manage.py" status RLM_QuoteProposal --org dev-scratch
  python3 "<skill_dir>/scripts/docgen_template_manage.py" deactivate RLM_QuoteProposal --org dev-scratch
  python3 "<skill_dir>/scripts/docgen_template_manage.py" activate RLM_QuoteProposal --org dev-scratch
  python3 "<skill_dir>/scripts/docgen_template_manage.py" upload RLM_QuoteProposal template.docx --org dev-scratch
  python3 "<skill_dir>/scripts/docgen_template_manage.py" replace RLM_QuoteProposal template.docx --org dev-scratch
  python3 "<skill_dir>/scripts/docgen_template_manage.py" create RLM_NewTemplate template.docx --org dev-scratch --extract-odt RLMQuoteProposalExtract --transform-odt RLMQuoteProposalTransform --activate
  python3 "<skill_dir>/scripts/docgen_template_manage.py" update RLM_QuoteProposal --org dev-scratch --extract-odt RLMQuoteProposalExtractV2
  python3 "<skill_dir>/scripts/docgen_template_manage.py" update RLM_QuoteProposal --org dev-scratch --context-transformation <DpeName> --reactivate
  python3 "<skill_dir>/scripts/docgen_template_manage.py" download --template RLM_QuoteProposal --org dev-scratch --output template.docx
  python3 "<skill_dir>/scripts/docgen_template_manage.py" download --version-id 068XXXXXXXXXXXXAAA --org dev-scratch --output output.pdf

The platform refuses field edits on an active template, so `update` refuses one too, unless --reactivate is given: it
then deactivates the template, edits it and activates it again. `replace` does the same around its upload. Both activate
it again also after a failure, a lost connection or Ctrl-C; if that fails too, they say what state the template is in and
which command puts it back.
"""
import argparse
import base64
import contextlib
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

# sf redacts the token in `sf org display` unless SF_TEMP_SHOW_SECRETS is set;
# the shared helper falls back to `sf org auth show-access-token`.
HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE / "_shared")]
_no_bytecode = sys.dont_write_bytecode
sys.dont_write_bytecode = True  # a run leaves no __pycache__ in the skill's folder
try:
    from _soql import soql_escape, soql_like_prefix  # noqa: E402
    from sf_token import SfTokenError, org_auth  # noqa: E402
    from sf_errors import sf_error_or_shape  # noqa: E402
finally:
    sys.dont_write_bytecode = _no_bytecode

try:
    import requests
except ImportError:
    print("ERROR: requests library required. Install with: pip install requests",
          file=sys.stderr)
    sys.exit(1)


LIBRARY_DEV_NAME = "DocgenDocumentTemplateLibrary"

TEMPLATE_FIELDS = (
    "Id, Name, VersionNumber, IsActive, Status, Type, UsageType, "
    "ExtractOmniDataTransformName, MapperOmniDataTransformName, "
    "TokenMappingMethodType, DocumentGenerationMechanism, TokenList, "
    "ContextDefinitionName, ContextMappingName, ContextFilterName, "
    "ContextTransformationName, CustomClassName"
)


def _sf_query(query, org):
    """Run SOQL query via sf CLI, return records list or None on error."""
    result = subprocess.run(
        ["sf", "data", "query", "-q", query, "--target-org", org, "--json"],
        capture_output=True, text=True,
    )
    try:
        data = json.loads(result.stdout)
        if data.get("status") != 0:
            msg = data.get("message", data.get("name", "unknown error"))
            print(f"QUERY ERROR: {msg}", file=sys.stderr)
            return None
        return data["result"]["records"]
    except (json.JSONDecodeError, KeyError):
        print(f"ERROR: Failed to parse query result: {sf_error_or_shape(result)}",
              file=sys.stderr)
        return None


def _sf_update(sobject, record_id, values_str, org):
    """Update a record via sf data update record. Returns True on success."""
    result = subprocess.run(
        ["sf", "data", "update", "record", "--sobject", sobject,
         "--record-id", record_id, "--values", values_str,
         "--target-org", org, "--json"],
        capture_output=True, text=True,
    )
    try:
        data = json.loads(result.stdout)
        if data.get("status") == 0 and data.get("result", {}).get("success"):
            return True
        msg = data.get("message", "")
        if not msg and "data" in data:
            msg = data["data"].get("message", "")
        print(f"UPDATE ERROR: {msg}", file=sys.stderr)
        return False
    except (json.JSONDecodeError, KeyError):
        print(f"ERROR: {sf_error_or_shape(result)}", file=sys.stderr)
        return False


@contextlib.contextmanager
def _deactivated(template, org):
    """Inside the block an active template is inactive; however the block ends, it is then activated again."""
    if not template["IsActive"]:
        yield
        return

    def state():
        rows = _sf_query(f"SELECT IsActive, Status FROM DocumentTemplate WHERE Id = '{soql_escape(template['Id'])}'", org)
        return rows[0] if rows else None

    down = True  # from the moment the request goes out: an answer that is lost says nothing
    try:
        if not _sf_update("DocumentTemplate", template["Id"], "IsActive=false Status=Draft", org):
            print("ERROR: Deactivation failed, aborting.", file=sys.stderr)
            down = not (state() or {}).get("IsActive")
            sys.exit(1)
        yield
    finally:
        if down:
            up, stopped = False, None
            for _ in range(2):  # Ctrl-C can hit the reactivation too
                try:
                    up = _sf_update("DocumentTemplate", template["Id"], "IsActive=true Status=Active", org)
                    break
                except KeyboardInterrupt as exc:
                    stopped = exc
            try:
                now = None if up else state()
            except KeyboardInterrupt:
                now = None
            if not up and not (now and now["IsActive"]):
                held = f"IsActive={now['IsActive']}, Status={now['Status']}" if now else "its state could not be read"
                print(f"ERROR: reactivation failed; {template['Name']} ({template['Id']}): {held}. To put it back:\n"
                      f"  python skills/document-generation/scripts/docgen_template_manage.py activate {template['Id']} --org {org}",
                      file=sys.stderr)
                sys.exit(1)
            if stopped:
                raise stopped


def _field(name, value):
    """``name="value"`` for ``sf data ... --values``, which splits on spaces outside quotes."""
    text = str(value)
    quote = "'" if "'" not in text else '"'
    if quote in text or "\\" in text:
        print(f"ERROR: {name} cannot hold a backslash or both kinds of quotes: {text}", file=sys.stderr)
        sys.exit(1)
    return f"{name}={quote}{text}{quote}"


def _get_rest_auth(org):
    """Get instance_url and access_token via the shared sf_token helper."""
    try:
        return org_auth(org)
    except SfTokenError as exc:
        print(f"ERROR: {exc} Ensure the org is authenticated and the alias is correct.",
              file=sys.stderr)
        sys.exit(1)


def _find_library(org):
    """Find the DocGen ContentWorkspace library Id."""
    records = _sf_query(
        f"SELECT Id FROM ContentWorkspace "
        f"WHERE DeveloperName = '{LIBRARY_DEV_NAME}' LIMIT 1", org
    )
    if not records:
        print(f"ERROR: ContentWorkspace '{LIBRARY_DEV_NAME}' not found. "
              f"Run create_docgen_library first.", file=sys.stderr)
        sys.exit(1)
    return records[0]["Id"]


def _resolve_template(name_or_id, org, require_unique=True):
    """Resolve a template by Name or Id. Returns record dict or exits."""
    if name_or_id.startswith("2dt"):
        if not re.match(r'^[a-zA-Z0-9]{15,18}$', name_or_id):
            print(f"ERROR: Invalid Salesforce Id format: '{name_or_id}'", file=sys.stderr)
            sys.exit(1)
        safe_id = soql_escape(name_or_id)
        records = _sf_query(
            f"SELECT {TEMPLATE_FIELDS} FROM DocumentTemplate "
            f"WHERE Id = '{safe_id}' LIMIT 1", org
        )
    else:
        safe_name = soql_escape(name_or_id)
        records = _sf_query(
            f"SELECT {TEMPLATE_FIELDS} FROM DocumentTemplate "
            f"WHERE Name = '{safe_name}' ORDER BY VersionNumber DESC", org
        )

    if not records:
        print(f"ERROR: DocumentTemplate '{name_or_id}' not found.", file=sys.stderr)
        available = _sf_query(
            "SELECT Name, VersionNumber, Status FROM DocumentTemplate "
            "ORDER BY Name", org
        )
        if available:
            print("\nAvailable templates:", file=sys.stderr)
            for r in available:
                print(f"  {r['Name']} (v{r['VersionNumber']}, {r['Status']})",
                      file=sys.stderr)
        sys.exit(1)

    if len(records) > 1 and require_unique:
        print(f"ERROR: Multiple DocumentTemplate records match '{name_or_id}':",
              file=sys.stderr)
        for r in records:
            print(f"  {r['Id']}  {r['Name']} v{r['VersionNumber']} ({r['Status']})",
                  file=sys.stderr)
        print(f"\nUse --template-id <2dt...> to specify exactly which one.",
              file=sys.stderr)
        sys.exit(1)

    return records[0]


def _find_content_doc(template_name, library_id, org, content_doc_id_override=None):
    """Find the ContentDocumentId for a template in the DocGen library."""
    if content_doc_id_override:
        return content_doc_id_override

    safe_name = soql_escape(template_name)
    records = _sf_query(
        f"SELECT Id FROM ContentDocument "
        f"WHERE Title = '{safe_name}' "
        f"AND Id IN (SELECT ContentDocumentId FROM ContentWorkspaceDoc "
        f"WHERE ContentWorkspaceId = '{soql_escape(library_id)}') "
        f"ORDER BY CreatedDate DESC LIMIT 1", org
    )
    if records:
        return records[0]["Id"]

    records = _sf_query(
        f"SELECT Id, Title FROM ContentDocument "
        f"WHERE Title LIKE {soql_like_prefix(template_name)} "
        f"AND Id IN (SELECT ContentDocumentId FROM ContentWorkspaceDoc "
        f"WHERE ContentWorkspaceId = '{soql_escape(library_id)}') "
        f"ORDER BY CreatedDate DESC LIMIT 3", org
    )
    if records:
        if len(records) == 1:
            print(f"  WARNING: Exact title match failed, using partial: "
                  f"'{records[0]['Title']}'", file=sys.stderr)
            return records[0]["Id"]
        print(f"ERROR: No exact title match for '{template_name}' in library. "
              f"Partial matches:", file=sys.stderr)
        for r in records:
            print(f"  {r['Id']}  {r['Title']}", file=sys.stderr)
        print(f"\nUse --content-doc-id <069...> to specify explicitly.",
              file=sys.stderr)
        sys.exit(1)

    print(f"ERROR: No ContentDocument found for '{template_name}' in the DocGen library.",
          file=sys.stderr)
    sys.exit(1)


def _template_doc_id(template, library_id, org, content_doc_id_override=None):
    """The file of this template version: the one it is linked to, else the library file with its name.

    Versions of a template share a Name, so a name search alone can return another version's file.
    """
    if content_doc_id_override:
        return content_doc_id_override
    rows = _sf_query(
        "SELECT ContentDocumentId FROM DocumentTemplateContentDoc "
        f"WHERE DocumentTemplateId = '{soql_escape(template['Id'])}'", org)
    if rows is None:
        print("ERROR: could not read the template's file link.", file=sys.stderr)
        sys.exit(1)
    linked = sorted({r["ContentDocumentId"] for r in rows})
    if len(linked) > 1:
        print(f"ERROR: the template is linked to several files: {', '.join(linked)}. "
              "For upload or replace, name one with --content-doc-id <069...>; "
              "for download, use --version-id <068...>.", file=sys.stderr)
        sys.exit(1)
    return linked[0] if linked else _find_content_doc(template["Name"], library_id, org)


def _ensure_content_link(template_id, template_name, doc_id, org):
    """Make sure the DocumentTemplateContentDoc row linking template to file exists.

    An API-created template is not generatable until this link exists, and it is
    not created by the ContentVersion upload. Idempotent; reads the row back.
    Returns True when a link to ``doc_id`` exists afterwards.
    """
    rows = _sf_query(
        "SELECT Id, ContentDocumentId FROM DocumentTemplateContentDoc "
        f"WHERE DocumentTemplateId = '{soql_escape(template_id)}'", org)
    if rows is None:
        return False
    if any(r["ContentDocumentId"] == doc_id for r in rows):
        return True
    if rows:
        print(f"ERROR: the template is linked to another file ({rows[0]['ContentDocumentId']}), not {doc_id}.",
              file=sys.stderr)
        return False
    result = subprocess.run(
        ["sf", "data", "create", "record", "--sobject", "DocumentTemplateContentDoc",
         "--values", f"{_field('Name', template_name)} DocumentTemplateId={template_id} "
                     f"ContentDocumentId={doc_id}",
         "--target-org", org, "--json"],
        capture_output=True, text=True)
    try:
        ok = json.loads(result.stdout).get("result", {}).get("success")
    except json.JSONDecodeError:
        ok = False
    if not ok:
        print(f"ERROR: could not link file to template: {sf_error_or_shape(result)}",
              file=sys.stderr)
        return False
    rows = _sf_query(
        "SELECT Id FROM DocumentTemplateContentDoc "
        f"WHERE DocumentTemplateId = '{soql_escape(template_id)}' "
        f"AND ContentDocumentId = '{soql_escape(doc_id)}'", org)
    print(f"  Linked file to template (DocumentTemplateContentDoc): "
          f"{'verified' if rows else 'NOT verified'}")
    return bool(rows)


def _validate_file(file_path):
    """Validate that the file exists and is a valid ZIP (DOCX)."""
    if not os.path.exists(file_path):
        print(f"ERROR: File not found: {file_path}", file=sys.stderr)
        sys.exit(1)
    with open(file_path, "rb") as f:
        magic = f.read(4)
    if magic != b"PK\x03\x04":
        print(f"ERROR: File is not a valid ZIP/DOCX: {file_path}", file=sys.stderr)
        sys.exit(1)
    return os.path.getsize(file_path)


# --- Commands ---

def cmd_list(args):
    """List all DocumentTemplates in the org."""
    records = _sf_query(
        f"SELECT {TEMPLATE_FIELDS} FROM DocumentTemplate ORDER BY Name, VersionNumber DESC",
        args.org
    )
    if not records:
        print("No DocumentTemplates found.")
        return

    if args.json_output:
        for r in records:
            r.pop("attributes", None)
        print(json.dumps(records, indent=2))
        return

    print(f"{'Name':<40} {'Ver':>3} {'Status':<8} {'Type':<15} {'Usage':<30} {'Extract ODT'}")
    print("-" * 130)
    for r in records:
        r.pop("attributes", None)
        print(f"{r['Name']:<40} {r['VersionNumber']:>3} {r['Status']:<8} "
              f"{r['Type']:<15} {r.get('UsageType') or '':<30} "
              f"{r.get('ExtractOmniDataTransformName') or ''}")


def cmd_status(args):
    """Show detailed status for a single template."""
    template = _resolve_template(args.name, args.org, require_unique=False)
    template.pop("attributes", None)

    if args.json_output:
        print(json.dumps(template, indent=2))
        return

    print(f"Template: {template['Name']}")
    print(f"  Id:                {template['Id']}")
    print(f"  Version:           {template['VersionNumber']}")
    print(f"  Status:            {template['Status']} (IsActive={template['IsActive']})")
    print(f"  Type:              {template['Type']}")
    print(f"  Usage:             {template.get('UsageType') or 'N/A'}")
    print(f"  Mechanism:         {template.get('DocumentGenerationMechanism') or 'N/A'}")
    print(f"  Mapping Method:    {template.get('TokenMappingMethodType') or 'N/A'}")
    if template.get("TokenMappingMethodType") == "ContextService":
        print(f"  Context def:       {template.get('ContextDefinitionName') or 'N/A'}")
        print(f"  Context mapping:   {template.get('ContextMappingName') or 'N/A'}")
        print(f"  Context filter:    {template.get('ContextFilterName') or 'N/A'}")
        print(f"  Transformation:    {template.get('ContextTransformationName') or 'N/A'}")
        print(f"  Plug-in class:     {template.get('CustomClassName') or 'N/A'}")
    print(f"  Extract ODT:       {template.get('ExtractOmniDataTransformName') or 'N/A'}")
    print(f"  Transform ODT:     {template.get('MapperOmniDataTransformName') or 'N/A'}")
    token_list = template.get("TokenList") or ""
    token_count = len(token_list.split(",")) if token_list else 0
    print(f"  Tokens:            {token_count} mapped")

    library_id = _find_library(args.org)
    try:
        doc_id = _template_doc_id(template, library_id, args.org)
        cv_records = _sf_query(
            f"SELECT Id, VersionNumber, ContentSize, CreatedDate FROM ContentVersion "
            f"WHERE ContentDocumentId = '{soql_escape(doc_id)}' ORDER BY VersionNumber DESC LIMIT 3",
            args.org
        )
        if cv_records:
            print(f"\n  ContentDocument:   {doc_id}")
            print(f"  Latest versions:")
            for cv in cv_records:
                size_kb = cv["ContentSize"] // 1024
                print(f"    v{cv['VersionNumber']}: {cv['Id']} ({size_kb}KB, {cv['CreatedDate']})")
    except SystemExit:
        print(f"\n  ContentDocument:   not resolved (see the error above)")


def cmd_deactivate(args):
    """Deactivate a template (IsActive=false, Status=Draft)."""
    template = _resolve_template(args.template_id or args.name, args.org, require_unique=True)
    if not template["IsActive"]:
        print(f"Template '{template['Name']}' is already inactive (Status={template['Status']}).")
        return

    print(f"Deactivating: {template['Name']} (v{template['VersionNumber']})")
    success = _sf_update("DocumentTemplate", template["Id"],
                         "IsActive=false Status=Draft", args.org)
    if success:
        print(f"  Done. Status: Draft")
    else:
        sys.exit(1)


def cmd_activate(args):
    """Activate a template (IsActive=true, Status=Active)."""
    template = _resolve_template(args.template_id or args.name, args.org, require_unique=True)
    if template["IsActive"]:
        print(f"Template '{template['Name']}' is already active.")
        return

    print(f"Activating: {template['Name']} (v{template['VersionNumber']})")
    success = _sf_update("DocumentTemplate", template["Id"],
                         "IsActive=true Status=Active", args.org)
    if success:
        print(f"  Done. Status: Active")
    else:
        sys.exit(1)


def cmd_upload(args):
    """Upload a new binary to an existing template's ContentDocument."""
    file_size = _validate_file(args.file)
    template = _resolve_template(args.template_id or args.name, args.org, require_unique=True)
    library_id = _find_library(args.org)
    doc_id = _template_doc_id(template, library_id, args.org, args.content_doc_id)

    if not _ensure_content_link(template["Id"], template["Name"], doc_id, args.org):
        print("ERROR: the template's file link is not verified; nothing was uploaded.",
              file=sys.stderr)
        sys.exit(1)
    print(f"Uploading to: {template['Name']} (ContentDocument: {doc_id})")
    print(f"  File: {args.file} ({file_size // 1024}KB)")

    instance_url, token = _get_rest_auth(args.org)
    with open(args.file, "rb") as f:
        version_data = base64.b64encode(f.read()).decode("utf-8")

    resp = requests.post(
        f"{instance_url}/services/data/v68.0/sobjects/ContentVersion",
        headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
        json={
            "ContentDocumentId": doc_id,
            "Title": template["Name"],
            "PathOnClient": f"{template['Name']}.docx",
            "VersionData": version_data,
        },
    )

    if resp.status_code == 201:
        cv_id = resp.json()["id"]
        print(f"  Created ContentVersion: {cv_id}")
    else:
        print(f"ERROR: Upload failed ({resp.status_code}): {resp.text}", file=sys.stderr)
        sys.exit(1)


def cmd_create(args):
    """Create a new DocumentTemplate and upload the .docx to the library."""
    file_size = _validate_file(args.file)
    library_id = _find_library(args.org)

    # Validate before uploading, so a rejected create leaves no orphan file.
    if args.mapping_method == "ContextService" and not (
            args.context_definition and args.context_mapping):
        print("ERROR: --mapping-method ContextService needs --context-definition and "
              "--context-mapping.", file=sys.stderr)
        sys.exit(1)

    existing = _sf_query(
        f"SELECT Id, Name FROM DocumentTemplate WHERE Name = '{soql_escape(args.name)}'",
        args.org
    )
    if existing:
        print(f"ERROR: DocumentTemplate '{args.name}' already exists (Id: {existing[0]['Id']}). "
              f"Use 'upload' to replace its binary.", file=sys.stderr)
        sys.exit(1)

    print(f"Creating template: {args.name}")
    print(f"  File: {args.file} ({file_size // 1024}KB)")

    instance_url, token = _get_rest_auth(args.org)
    headers = {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}

    with open(args.file, "rb") as f:
        version_data = base64.b64encode(f.read()).decode("utf-8")

    cv_resp = requests.post(
        f"{instance_url}/services/data/v68.0/sobjects/ContentVersion",
        headers=headers,
        json={
            "Title": args.name,
            "PathOnClient": f"{args.name}.docx",
            "VersionData": version_data,
            "FirstPublishLocationId": library_id,
        },
    )
    if cv_resp.status_code != 201:
        print(f"ERROR: File upload failed ({cv_resp.status_code}): {cv_resp.text}",
              file=sys.stderr)
        sys.exit(1)
    cv_id = cv_resp.json()["id"]
    print(f"  Uploaded to library: ContentVersion {cv_id}")

    dt_body = {
        "Name": args.name,
        "Type": "MicrosoftWord",
        "TokenMappingType": "JSON",
        "Status": "Draft",
        "IsActive": False,
        "DocumentGenerationMechanism": args.mechanism or "ServerSide",
        "TokenMappingMethodType": args.mapping_method or "OmniDataTransform",
    }
    if args.extract_odt:
        dt_body["ExtractOmniDataTransformName"] = args.extract_odt
    if args.transform_odt:
        dt_body["MapperOmniDataTransformName"] = args.transform_odt
    if args.usage_type:
        dt_body["UsageType"] = args.usage_type
    for attr, field in CONTEXT_OPTIONS:
        if getattr(args, attr, None):
            dt_body[field] = getattr(args, attr)

    dt_resp = requests.post(
        f"{instance_url}/services/data/v68.0/sobjects/DocumentTemplate",
        headers=headers,
        json=dt_body,
    )
    if dt_resp.status_code != 201:
        print(f"ERROR: DocumentTemplate creation failed ({dt_resp.status_code}): {dt_resp.text}",
              file=sys.stderr)
        sys.exit(1)
    dt_id = dt_resp.json()["id"]
    print(f"  Created DocumentTemplate: {dt_id}")
    cd_rows = _sf_query(
        f"SELECT ContentDocumentId FROM ContentVersion WHERE Id = '{soql_escape(cv_id)}'",
        args.org)
    if not cd_rows or not _ensure_content_link(dt_id, args.name,
                                               cd_rows[0]["ContentDocumentId"], args.org):
        print("ERROR: template created but its file link is not verified; "
              "do not activate.", file=sys.stderr)
        sys.exit(1)

    if args.activate:
        print(f"  Activating...")
        activate_resp = requests.patch(
            f"{instance_url}/services/data/v68.0/sobjects/DocumentTemplate/{dt_id}",
            headers=headers,
            json={"IsActive": True, "Status": "Active"},
        )
        if activate_resp.status_code == 204:
            print(f"  Status: Active")
        else:
            print(f"ERROR: the template was created as a Draft, but activation failed "
                  f"({activate_resp.status_code}): {activate_resp.text}", file=sys.stderr)
            sys.exit(1)
    else:
        print(f"  Status: Draft (use 'activate' to make it live)")


# CLI option -> DocumentTemplate field, for the Context Service token mapping.
CONTEXT_OPTIONS = (
    ("context_definition", "ContextDefinitionName"),
    ("context_mapping", "ContextMappingName"),
    ("context_filter", "ContextFilterName"),
    ("context_transformation", "ContextTransformationName"),
    ("custom_class", "CustomClassName"),
)


def cmd_update(args):
    """Update template metadata fields. An active template needs --reactivate."""
    template = _resolve_template(args.template_id or args.name, args.org, require_unique=True)

    updates = []
    if args.extract_odt is not None:
        updates.append(_field("ExtractOmniDataTransformName", args.extract_odt))
    if args.transform_odt is not None:
        updates.append(_field("MapperOmniDataTransformName", args.transform_odt))
    if args.usage_type is not None:
        updates.append(_field("UsageType", args.usage_type))
    if args.mechanism is not None:
        updates.append(_field("DocumentGenerationMechanism", args.mechanism))
    if args.mapping_method is not None:
        updates.append(_field("TokenMappingMethodType", args.mapping_method))
    for attr, field in CONTEXT_OPTIONS:
        if getattr(args, attr, None) is not None:
            updates.append(_field(field, getattr(args, attr)))

    if not updates:
        print("ERROR: No fields to update. Use --extract-odt, --transform-odt, "
              "--usage-type, --mechanism, --mapping-method, or a --context-*/--custom-class option.",
              file=sys.stderr)
        sys.exit(1)

    values_str = " ".join(updates)
    print(f"Updating: {template['Name']} ({template['Id']})")
    print(f"  Fields: {values_str}")

    # An active template rejects field edits ("You cannot update fields when the
    # active field is selected"), so --reactivate wraps the edit.
    if template["IsActive"] and not args.reactivate:
        print("ERROR: template is active; pass --reactivate to deactivate, edit and "
              "reactivate it.", file=sys.stderr)
        sys.exit(1)
    with _deactivated(template, args.org):
        success = _sf_update("DocumentTemplate", template["Id"], values_str, args.org)
    if success:
        print(f"  Done.")
    else:
        sys.exit(1)


def cmd_replace(args):
    """Full lifecycle: deactivate -> upload -> reactivate."""
    file_size = _validate_file(args.file)
    template = _resolve_template(args.template_id or args.name, args.org, require_unique=True)
    library_id = _find_library(args.org)
    doc_id = _template_doc_id(template, library_id, args.org, args.content_doc_id)

    if not _ensure_content_link(template["Id"], template["Name"], doc_id, args.org):
        print("ERROR: the template's file link is not verified; nothing was uploaded.",
              file=sys.stderr)
        sys.exit(1)
    print(f"Replace lifecycle for: {template['Name']}")
    print(f"  File: {args.file} ({file_size // 1024}KB)")

    was_active = template["IsActive"]
    print("  Deactivating, uploading, reactivating..." if was_active else "  Already inactive; uploading...")
    instance_url, token = _get_rest_auth(args.org)
    with open(args.file, "rb") as f:
        version_data = base64.b64encode(f.read()).decode("utf-8")

    with _deactivated(template, args.org):
        try:
            resp = requests.post(
                f"{instance_url}/services/data/v68.0/sobjects/ContentVersion",
                headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
                json={
                    "ContentDocumentId": doc_id,
                    "Title": template["Name"],
                    "PathOnClient": f"{template['Name']}.docx",
                    "VersionData": version_data,
                },
            )
        except requests.RequestException as exc:
            print(f"ERROR: the upload got no answer, so the new file may or may not be stored; "
                  f"compare it with 'status': {exc}", file=sys.stderr)
            sys.exit(1)
        if resp.status_code != 201:
            print(f"ERROR: Upload failed ({resp.status_code}): {resp.text}", file=sys.stderr)
            sys.exit(1)
        print(f"    ContentVersion: {resp.json()['id']}")
    print(f"  Done. Template binary replaced ({'active again' if was_active else 'remains inactive'}).")


def cmd_download(args):
    """Download a template .docx or any ContentVersion by ID."""
    instance_url, token = _get_rest_auth(args.org)
    headers = {"Authorization": f"Bearer {token}"}

    if args.version_id:
        cv_id = args.version_id
        # An Id shape check: the value goes into the SOQL below and the VersionData URL path.
        if not re.fullmatch(r"068[a-zA-Z0-9]{12}(?:[a-zA-Z0-9]{3})?", cv_id):
            print(f"ERROR: --version-id must be a ContentVersion ID (068 prefix), "
                  f"got: {cv_id}", file=sys.stderr)
            sys.exit(1)
        cv_records = _sf_query(
            f"SELECT Title, FileExtension FROM ContentVersion WHERE Id = '{cv_id}'",
            args.org
        )
        title = cv_records[0]["Title"] if cv_records else "download"
        ext = cv_records[0].get("FileExtension", "bin") if cv_records else "bin"
        default_filename = f"{title}.{ext}"
    elif args.template:
        template = _resolve_template(args.template, args.org, require_unique=False)
        library_id = _find_library(args.org)
        doc_id = _template_doc_id(template, library_id, args.org)
        cv_records = _sf_query(
            f"SELECT Id FROM ContentVersion "
            f"WHERE ContentDocumentId = '{soql_escape(doc_id)}' "
            f"ORDER BY VersionNumber DESC LIMIT 1", args.org
        )
        if not cv_records:
            print(f"ERROR: No ContentVersion found for ContentDocument {doc_id}",
                  file=sys.stderr)
            sys.exit(1)
        cv_id = cv_records[0]["Id"]
        default_filename = f"{template['Name']}.docx"
    else:
        print("ERROR: Specify --template <name> or --version-id <068XXXXXXXXXXXXAAA>",
              file=sys.stderr)
        sys.exit(1)

    output_path = args.output or default_filename
    print(f"Downloading ContentVersion {cv_id} -> {output_path}")

    resp = requests.get(
        f"{instance_url}/services/data/v68.0/sobjects/ContentVersion/{cv_id}/VersionData",
        headers=headers,
    )
    if resp.status_code != 200:
        print(f"ERROR: Download failed ({resp.status_code}): {resp.text}", file=sys.stderr)
        sys.exit(1)

    if os.path.exists(output_path) and not os.environ.get("DOCGEN_FORCE_OVERWRITE"):
        print(f"ERROR: '{output_path}' already exists. Set DOCGEN_FORCE_OVERWRITE=1 or choose a different --output path.",
              file=sys.stderr)
        sys.exit(1)

    with open(output_path, "wb") as f:
        f.write(resp.content)
    print(f"  Saved: {output_path} ({len(resp.content) // 1024}KB)")


def main():
    parser = argparse.ArgumentParser(
        description="Manage DocumentTemplate lifecycle (list, activate, upload, download)"
    )
    subparsers = parser.add_subparsers(dest="command")

    # list
    list_p = subparsers.add_parser("list", help="List all DocumentTemplates")
    list_p.add_argument("--org", required=True, help="SF CLI target org alias")
    list_p.add_argument("--json", action="store_true", dest="json_output")

    # status
    status_p = subparsers.add_parser("status", help="Show template detail")
    status_p.add_argument("name", help="Template name or Id (2dt...)")
    status_p.add_argument("--org", required=True, help="SF CLI target org alias")
    status_p.add_argument("--json", action="store_true", dest="json_output")

    # deactivate
    deact_p = subparsers.add_parser("deactivate", help="Deactivate a template")
    deact_p.add_argument("name", help="Template name or Id")
    deact_p.add_argument("--org", required=True, help="SF CLI target org alias")
    deact_p.add_argument("--template-id", help="Explicit template Id for disambiguation")

    # activate
    act_p = subparsers.add_parser("activate", help="Activate a template")
    act_p.add_argument("name", help="Template name or Id")
    act_p.add_argument("--org", required=True, help="SF CLI target org alias")
    act_p.add_argument("--template-id", help="Explicit template Id for disambiguation")

    # upload
    up_p = subparsers.add_parser("upload", help="Upload new binary to existing template")
    up_p.add_argument("name", help="Template name or Id")
    up_p.add_argument("file", help="Path to .docx or .dt file")
    up_p.add_argument("--org", required=True, help="SF CLI target org alias")
    up_p.add_argument("--template-id", help="Explicit template Id for disambiguation")
    up_p.add_argument("--content-doc-id", help="Explicit ContentDocument Id (069...)")

    # create
    cr_p = subparsers.add_parser("create", help="Create new template + upload file")
    cr_p.add_argument("name", help="Template name")
    cr_p.add_argument("file", help="Path to .docx or .dt file")
    cr_p.add_argument("--org", required=True, help="SF CLI target org alias")
    cr_p.add_argument("--extract-odt", help="Extract ODT name")
    cr_p.add_argument("--transform-odt", help="Transform ODT name")
    cr_p.add_argument("--usage-type", help="Usage type (Revenue_Lifecycle_Management, Invoice, etc.)")
    cr_p.add_argument("--mechanism", help="ServerSide or ClientSide (default: ServerSide)")
    cr_p.add_argument("--mapping-method", help="OmniDataTransform or ContextService")
    cr_p.add_argument("--context-definition", help="Context Definition DeveloperName (ContextService)")
    cr_p.add_argument("--context-mapping", help="Context mapping DeveloperName (ContextService)")
    cr_p.add_argument("--context-filter", help="Context filter name")
    cr_p.add_argument("--context-transformation", help="Context transformation (DPE) name")
    cr_p.add_argument("--custom-class", help="Apex transform plug-in class (ind_docgen_api.OpenInterface)")
    cr_p.add_argument("--activate", action="store_true", help="Activate immediately after creation")

    # update
    upd_p = subparsers.add_parser("update", help="Update template metadata fields")
    upd_p.add_argument("name", help="Template name or Id")
    upd_p.add_argument("--org", required=True, help="SF CLI target org alias")
    upd_p.add_argument("--template-id", help="Explicit template Id for disambiguation")
    upd_p.add_argument("--extract-odt", help="Extract ODT name")
    upd_p.add_argument("--transform-odt", help="Transform ODT name")
    upd_p.add_argument("--usage-type", help="Usage type")
    upd_p.add_argument("--mechanism", help="ServerSide or ClientSide")
    upd_p.add_argument("--mapping-method", help="OmniDataTransform or ContextService")
    upd_p.add_argument("--reactivate", action="store_true",
                       help="If the template is active: deactivate, apply the edit, reactivate")

    upd_p.add_argument("--context-definition", help="Context Definition DeveloperName (ContextService)")
    upd_p.add_argument("--context-mapping", help="Context mapping DeveloperName (ContextService)")
    upd_p.add_argument("--context-filter", help="Context filter name")
    upd_p.add_argument("--context-transformation", help="Context transformation (DPE) name")
    upd_p.add_argument("--custom-class", help="Apex transform plug-in class (ind_docgen_api.OpenInterface)")
    # replace
    rep_p = subparsers.add_parser("replace", help="Full lifecycle: deactivate -> upload -> reactivate")
    rep_p.add_argument("name", help="Template name or Id")
    rep_p.add_argument("file", help="Path to .docx or .dt file")
    rep_p.add_argument("--org", required=True, help="SF CLI target org alias")
    rep_p.add_argument("--template-id", help="Explicit template Id for disambiguation")
    rep_p.add_argument("--content-doc-id", help="Explicit ContentDocument Id (069...)")

    # download
    dl_p = subparsers.add_parser("download", help="Download template .docx or ContentVersion")
    dl_p.add_argument("--template", help="Template name to download source .docx")
    dl_p.add_argument("--version-id", help="ContentVersion Id (068XXXXXXXXXXXXAAA) to download directly")
    dl_p.add_argument("--org", required=True, help="SF CLI target org alias")
    dl_p.add_argument("--output", "-o", help="Output file path")

    args = parser.parse_args()

    if not args.command:
        parser.print_help()
        return

    commands = {
        "list": cmd_list,
        "status": cmd_status,
        "deactivate": cmd_deactivate,
        "activate": cmd_activate,
        "upload": cmd_upload,
        "create": cmd_create,
        "update": cmd_update,
        "replace": cmd_replace,
        "download": cmd_download,
    }
    try:
        commands[args.command](args)
    except KeyboardInterrupt:
        print("Interrupted.", file=sys.stderr)
        sys.exit(130)


if __name__ == "__main__":
    main()
