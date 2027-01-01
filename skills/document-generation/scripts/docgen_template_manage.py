"""
Manage DocumentTemplate lifecycle programmatically via Salesforce REST/CLI.

Supports the full template lifecycle: list, inspect, activate/deactivate,
upload/replace binary, create new templates, and download source or output files.

Org access: writes.

Exit codes: 0 done (or --dry-run, or nothing to change); 1 the work failed: a failed query, a template or a file that
the org does not hold, a write that the org refused or that is not proven, a download into a folder whose file system
takes no hard link; 2 wrong options, a local file that is missing, not a .docx, not writable or already there, no `sf`
CLI, no requests package, an org that cannot be read, or `upload` or `replace` with a library file whose title only
starts with the template's name; 130 stopped with Ctrl-C.

Requires: the requests package, listed in requirements.txt beside this script, for create, upload, replace and download.

`--dry-run` of a writing command reads the org, prints the change it would make and writes nothing. After a write, read
the template back with `status`. No write is sent a second time, with one exception: an activation that Ctrl-C interrupts
in `update --reactivate` or `replace` is sent again when the template reads inactive. Where a line says that a record may
exist, look first.
A line says that nothing was written only when the REST API refused a create, an upload or the activation in `create`;
after a write that the `sf` CLI reports as failed, the line says to check the org.

Usage:
  python3 "<skill_dir>/scripts/docgen_template_manage.py" list --target-org dev-scratch
  python3 "<skill_dir>/scripts/docgen_template_manage.py" status RLM_QuoteProposal --target-org dev-scratch
  python3 "<skill_dir>/scripts/docgen_template_manage.py" deactivate RLM_QuoteProposal --target-org dev-scratch
  python3 "<skill_dir>/scripts/docgen_template_manage.py" activate RLM_QuoteProposal --target-org dev-scratch
  python3 "<skill_dir>/scripts/docgen_template_manage.py" upload RLM_QuoteProposal template.docx --target-org dev-scratch
  python3 "<skill_dir>/scripts/docgen_template_manage.py" replace RLM_QuoteProposal template.docx --target-org dev-scratch
  python3 "<skill_dir>/scripts/docgen_template_manage.py" create RLM_NewTemplate template.docx --target-org dev-scratch --extract-odt RLMQuoteProposalExtract --transform-odt RLMQuoteProposalTransform --activate
  python3 "<skill_dir>/scripts/docgen_template_manage.py" update RLM_QuoteProposal --target-org dev-scratch --extract-odt RLMQuoteProposalExtractV2
  python3 "<skill_dir>/scripts/docgen_template_manage.py" update RLM_QuoteProposal --target-org dev-scratch --context-transformation <DpeName> --reactivate
  python3 "<skill_dir>/scripts/docgen_template_manage.py" download --template RLM_QuoteProposal --target-org dev-scratch --output template.docx
  python3 "<skill_dir>/scripts/docgen_template_manage.py" download --version-id 068XXXXXXXXXXXXAAA --target-org dev-scratch --output output.pdf

The platform refuses field edits on an active template, so `update` refuses one too, unless --reactivate is given: it
then deactivates the template, edits it and activates it again. `replace` does the same around its upload. Both activate
it again also after a failure, a lost connection or Ctrl-C; if that fails too, they say what state the template is in,
which command puts it back and, where it is so, that the edit is saved.
"""
import base64
import contextlib
import io
import json
import os
import re
import shlex
import subprocess
import sys
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE / "_shared")]
_no_bytecode = sys.dont_write_bytecode
sys.dont_write_bytecode = True  # a run leaves no __pycache__ in the skill's folder
try:
    from _odt_cli import OdtArgumentParser, OneOrg, check_org, is_plain_name, refusal_detail, run_query, stop  # noqa: E402
    from docgen_odt_create import RECORD_ID  # noqa: E402
    from _soql import soql_escape, soql_like_prefix  # noqa: E402
    from sf_token import SfTokenError, org_auth  # noqa: E402
finally:
    sys.dont_write_bytecode = _no_bytecode

LIBRARY_DEV_NAME = "DocgenDocumentTemplateLibrary"

# The JSON types that a field of an answer may have. To Python a bool is an int, so types are compared and not tested.
TEXT, TEXT_OR_NULL, FLAG, NUMBER = (str,), (str, type(None)), (bool,), (int, float)
TEMPLATE_FIELDS = {
    "Id": TEXT, "Name": TEXT, "VersionNumber": NUMBER, "IsActive": FLAG,
    **dict.fromkeys(("Status", "Type", "UsageType", "ExtractOmniDataTransformName", "MapperOmniDataTransformName",
                     "TokenMappingMethodType", "DocumentGenerationMechanism", "TokenList", "ContextDefinitionName",
                     "ContextMappingName", "ContextFilterName", "ContextTransformationName", "CustomClassName"),
                    TEXT_OR_NULL),
}


class FileNotResolved(SystemExit):
    """Exit 1: the queries worked, and they do not lead to one file."""


def load_requests():
    """The requests package, imported only when a command needs it; without it, one line and exit 2."""
    try:
        import requests
    except ImportError:
        requirements = Path(__file__).resolve().parent / "requirements.txt"
        stop(f'the requests package is missing; install it with: pip install -r "{requirements}"')
    return requests


def _rows(types, source, org):
    """The rows of `SELECT <fields> <source>`, or None after one line on stderr. `types` gives the types that each field
    may have; a value of any other type is a failed query."""
    rows = run_query(f"SELECT {', '.join(types)} {source}", org, tuple(types))
    if rows is None:  # run_query printed why
        return None
    if not all(type(row[field]) in allowed for row in rows for field, allowed in types.items()):
        print("ERROR: a query to the org failed, or its answer could not be read", file=sys.stderr)
        return None
    return rows


def _rows_or_exit(types, source, org):
    """`_rows`, or exit 1 when the query failed: that is never taken for "not found"."""
    rows = _rows(types, source, org)
    if rows is None:
        sys.exit(1)
    return rows


def _is_id(value):
    return isinstance(value, str) and bool(RECORD_ID.fullmatch(value))


def _not_proven(what, answer, http=None):
    """Print the one line for a write that was sent and is not proven; `http` is None for a write with the CLI.

    Only a REST status of 4xx with a list of error codes is a refusal, which says that nothing was written. After any
    other answer, or none, the record may exist or be changed; an id in the answer is then shown. The CLI's failures are
    all of that kind: their `name` can come from the network as well as from the org.
    """
    body = answer if isinstance(answer, dict) else {}
    if http is None:
        result = body.get("result") if isinstance(body.get("result"), dict) else {}
        detail = f" ({body['name']})" if is_plain_name(body.get("name")) else ""
    else:
        result = body
        detail = f", HTTP {http}{refusal_detail(answer)}" if http else ""
    if (http is not None and 400 <= http < 500 and isinstance(answer, list) and answer
            and all(isinstance(error, dict) and isinstance(error.get("errorCode"), str)
                    and error["errorCode"].strip() for error in answer)):
        why = f"was refused, and nothing was written{detail}"
    else:
        named = f"; the answer names the id {result['id']}" if _is_id(result.get("id")) else ""
        why = (f"is not proven{detail}: the record may exist or be changed, so check the org before running again{named}")
    print(f"ERROR: {what} {why}", file=sys.stderr)


def _sf_write(words, what, org, changes=None):
    """Whether `sf data <words>` is proven to have written; if not, one line on stderr that names it as `what`.

    Proof is exit 0, `status` 0, `success` as true and the record's id: for an update, the id of the record that it
    `changes`. Nothing is sent again, and the CLI's own message is not printed.
    """
    try:
        done = subprocess.run(["sf", "data", *words, "--target-org", org, "--json"], capture_output=True, text=True)
        answer, exit_code = json.loads(done.stdout), done.returncode
    except FileNotFoundError:
        print(f"ERROR: {what} was not sent: the Salesforce CLI could not be started", file=sys.stderr)
        return False
    except (OSError, ValueError):  # such an OSError can come after the start
        answer, exit_code = None, None
    body = answer if isinstance(answer, dict) else {}
    result = body.get("result") if isinstance(body.get("result"), dict) else {}
    status, success = body.get("status"), result.get("success") is True
    # 15 characters name the record; an id of 18 adds only a checksum
    id_shown = _is_id(result.get("id")) and (changes is None or result["id"][:15] == changes[:15])
    if exit_code == 0 and type(status) is int and status == 0 and success and id_shown:
        return True
    _not_proven(what, answer)
    return False


def _sf_update(sobject, record_id, values_str, org):
    """Update a record via sf data update record. Returns True on success."""
    return _sf_write(["update", "record", "--sobject", sobject, "--record-id", record_id, "--values", values_str],
                     f"the update of the {sobject}", org, changes=record_id)


def _rest_call(method, path, auth, what, body=None):
    """(status, answer, response) of a REST call, with None for an answer that is not JSON. All three are None
    after one line on stderr when the call got no answer. No exception's text is printed, since it names the host.
    A redirect is not followed: following one can send a write twice, and its body to another host."""
    requests = load_requests()
    instance_url, token = auth
    options = {"headers": {"Authorization": f"Bearer {token}"}, "allow_redirects": False}
    if body is not None:
        options["json"] = body
    try:
        response = getattr(requests, method)(f"{instance_url}/services/data/v68.0/sobjects/{path}", **options)
    except requests.RequestException:
        if method == "get":
            print(f"ERROR: {what}: the request got no answer", file=sys.stderr)
        else:
            _not_proven(what, None, http=0)
        return None, None, None
    try:
        answer = None if method == "get" and response.status_code == 200 else response.json()  # that one is a file
    except ValueError:
        answer = None
    return response.status_code, answer, response


def _rest_create(sobject, body, auth, what):
    """The id of the record that a POST created, or None after one line on stderr that names it as `what`.

    Proof is status 201, `success` as true and an id in the form of a record's id.
    """
    status, answer, _ = _rest_call("post", sobject, auth, what, body)
    if status is None:
        return None
    if status == 201 and isinstance(answer, dict) and answer.get("success") is True and _is_id(answer.get("id")):
        return answer["id"]
    _not_proven(what, answer, http=status)
    return None


@contextlib.contextmanager
def _deactivated(template, org):
    """Inside the block an active template is inactive; however the block ends, it is then activated again.

    A block that ends without an exception has saved its edit. An activation that Ctrl-C hits is sent once more, and
    only when the template reads inactive.
    """
    if not template["IsActive"]:
        yield
        return

    def state():
        rows = _rows({"IsActive": FLAG, "Status": TEXT_OR_NULL},
                     f"FROM DocumentTemplate WHERE Id = '{soql_escape(template['Id'])}'", org)
        return rows[0] if rows else None

    def put_back():
        """(whether the activation is proven, whether Ctrl-C hit it, the template's state where it is read)."""
        proven = hit = False
        try:
            proven = _sf_update("DocumentTemplate", template["Id"], "IsActive=true Status=Active", org)
        except KeyboardInterrupt:
            hit = True
        try:
            return proven, hit, None if proven else state()
        except KeyboardInterrupt:
            return proven, True, None

    saved = False
    down = True  # from the moment the request goes out: an answer that is lost says nothing
    try:
        if not _sf_update("DocumentTemplate", template["Id"], "IsActive=false Status=Draft", org):
            print("ERROR: the deactivation is not proven, so nothing more is changed.", file=sys.stderr)
            down = not (state() or {}).get("IsActive")
            sys.exit(1)
        yield
        saved = True
    finally:
        if down:
            up, stopped, now = put_back()
            if stopped and now and not now["IsActive"]:
                up, _, now = put_back()
            if now and now["IsActive"]:
                print(f"{template['Name']} ({template['Id']}) reads back active.", file=sys.stderr)
            elif not up:
                held = f"IsActive={now['IsActive']}, Status={now['Status']}" if now else "its state could not be read"
                print(f"ERROR: {'the edit is saved, but ' if saved else ''}reactivation failed; {template['Name']} ({template['Id']}): {held}. To put it back:\n"
                      f"  python3 {shlex.quote(str(Path(__file__).resolve()))} activate {template['Id']} "
                      f"--target-org {shlex.quote(org)}",
                      file=sys.stderr)
                sys.exit(1)
            if stopped:
                raise KeyboardInterrupt


def _field(name, value):
    """``name="value"`` for ``sf data ... --values``, which splits on spaces outside quotes."""
    text = str(value)
    quote = "'" if "'" not in text else '"'
    if quote in text or "\\" in text:
        stop(f"{name} cannot hold a backslash or both kinds of quotes: {text}")
    return f"{name}={quote}{text}{quote}"


def _get_rest_auth(org):
    """(instance_url, access_token) via the shared sf_token helper, which copes with the token that sf redacts."""
    try:
        return org_auth(org)
    except (SfTokenError, OSError, AttributeError, UnicodeDecodeError):  # the error's text can hold the CLI's own message
        stop(f"the Salesforce CLI gave no address and access token for the org; sign in to it again: {org}")


def _find_library(org):
    """Find the DocGen ContentWorkspace library Id."""
    records = _rows_or_exit({"Id": TEXT}, f"FROM ContentWorkspace WHERE DeveloperName = '{LIBRARY_DEV_NAME}' LIMIT 1", org)
    if not records:
        print(f"ERROR: ContentWorkspace '{LIBRARY_DEV_NAME}' not found. "
              f"Run create_docgen_library first.", file=sys.stderr)
        sys.exit(1)
    return records[0]["Id"]


def _resolve_template(name_or_id, org, require_unique=True):
    """Resolve a template by Name or Id. Returns record dict or exits."""
    if name_or_id.startswith("2dt"):
        if not _is_id(name_or_id):
            stop(f"Invalid Salesforce Id format: '{name_or_id}'")
        safe_id = soql_escape(name_or_id)
        records = _rows_or_exit(TEMPLATE_FIELDS, f"FROM DocumentTemplate WHERE Id = '{safe_id}' LIMIT 1", org)
    else:
        safe_name = soql_escape(name_or_id)
        records = _rows_or_exit(TEMPLATE_FIELDS, f"FROM DocumentTemplate "
                                f"WHERE Name = '{safe_name}' ORDER BY VersionNumber DESC", org)

    if not records:
        print(f"ERROR: DocumentTemplate '{name_or_id}' not found.", file=sys.stderr)
        available = _rows({"Name": TEXT, "VersionNumber": NUMBER, "Status": TEXT_OR_NULL},
                          "FROM DocumentTemplate ORDER BY Name", org)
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


def _find_content_doc(template_name, library_id, org, writes=False):
    """Find the ContentDocumentId for a template in the DocGen library.

    With `writes`, only an exact title counts: a partial match is exit 2, because the command would write to that file.
    """
    safe_name = soql_escape(template_name)
    in_library = (f"AND Id IN (SELECT ContentDocumentId FROM ContentWorkspaceDoc "
                  f"WHERE ContentWorkspaceId = '{soql_escape(library_id)}') ORDER BY CreatedDate DESC")
    records = _rows_or_exit({"Id": TEXT}, f"FROM ContentDocument WHERE Title = '{safe_name}' {in_library} LIMIT 1", org)
    if records:
        return records[0]["Id"]

    records = _rows_or_exit({"Id": TEXT, "Title": TEXT}, f"FROM ContentDocument "
                            f"WHERE Title LIKE {soql_like_prefix(template_name)} {in_library} LIMIT 3", org)
    if records and writes:
        stop(f"no library file has the title '{template_name}', only one that starts with it "
             f"({', '.join(r['Id'] for r in records)}); name the file to write to with --content-doc-id <069...>")
    if records:
        if len(records) == 1:
            print(f"  WARNING: Exact title match failed, using partial: "
                  f"'{records[0]['Title']}'", file=sys.stderr)
            return records[0]["Id"]
        print(f"ERROR: No exact title match for '{template_name}' in library. "
              f"Partial matches:", file=sys.stderr)
        for r in records:
            print(f"  {r['Id']}  {r['Title']}", file=sys.stderr)
        print("\nFor download, use --version-id <068...>.", file=sys.stderr)
        raise FileNotResolved(1)

    print(f"ERROR: No ContentDocument found for '{template_name}' in the DocGen library.",
          file=sys.stderr)
    raise FileNotResolved(1)


def _template_doc_id(template, library_id, org, content_doc_id_override=None, writes=False):
    """The file of this template version: the one it is linked to, else the library file with its name.

    Versions of a template share a Name, so a name search alone can return another version's file.
    """
    if content_doc_id_override:
        return content_doc_id_override
    rows = _rows_or_exit({"ContentDocumentId": TEXT}, "FROM DocumentTemplateContentDoc "
                         f"WHERE DocumentTemplateId = '{soql_escape(template['Id'])}'", org)
    linked = sorted({r["ContentDocumentId"] for r in rows})
    if len(linked) > 1:
        print(f"ERROR: the template is linked to several files: {', '.join(linked)}. "
              "For upload or replace, name one with --content-doc-id <069...>; "
              "for download, use --version-id <068...>.", file=sys.stderr)
        raise FileNotResolved(1)
    return linked[0] if linked else _find_content_doc(template["Name"], library_id, org, writes)


def _ensure_content_link(template_id, template_name, doc_id, org):
    """Make sure the DocumentTemplateContentDoc row linking template to file exists.

    An API-created template is not generatable until this link exists, and it is
    not created by the ContentVersion upload. Idempotent; reads the row back.
    Returns True when a link to ``doc_id`` exists afterwards.
    """
    rows = _rows({"ContentDocumentId": TEXT}, "FROM DocumentTemplateContentDoc "
                 f"WHERE DocumentTemplateId = '{soql_escape(template_id)}'", org)
    if rows is None:
        return False
    if any(r["ContentDocumentId"] == doc_id for r in rows):
        return True
    if rows:
        print(f"ERROR: the template is linked to another file ({rows[0]['ContentDocumentId']}), not {doc_id}.",
              file=sys.stderr)
        return False
    if not _sf_write(["create", "record", "--sobject", "DocumentTemplateContentDoc",
                      "--values", f"{_field('Name', template_name)} DocumentTemplateId={template_id} "
                                  f"ContentDocumentId={doc_id}"], "the link of the file to the template", org):
        return False
    rows = _rows({"Id": TEXT}, "FROM DocumentTemplateContentDoc "
                 f"WHERE DocumentTemplateId = '{soql_escape(template_id)}' "
                 f"AND ContentDocumentId = '{soql_escape(doc_id)}'", org)
    print(f"  Linked file to template (DocumentTemplateContentDoc): "
          f"{'verified' if rows else 'NOT verified'}")
    return bool(rows)


def _docx_bytes(file_path):
    """The file's content, or exit 2 when it cannot be read or is not a ZIP, which a .docx is."""
    try:
        content = Path(file_path).read_bytes()
    except OSError as exc:
        stop(f"cannot read the file ({exc.strerror}): {file_path}")
    if not (content.startswith(b"PK\x03\x04") and zipfile.is_zipfile(io.BytesIO(content))):
        stop(f"the file is not a valid ZIP/DOCX: {file_path}")
    return content


def _version_body(name, content, **place):
    """The body of a POST that stores `content` as a ContentVersion."""
    return {**place, "Title": name, "PathOnClient": f"{name}.docx", "VersionData": base64.b64encode(content).decode("ascii")}


# --- Commands ---

def cmd_list(args):
    """List all DocumentTemplates in the org."""
    check_org(args.target_org)
    records = _rows_or_exit(TEMPLATE_FIELDS, "FROM DocumentTemplate ORDER BY Name, VersionNumber DESC", args.target_org)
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
        print(f"{r['Name']:<40} {r['VersionNumber']:>3} {r['Status'] or '':<8} "
              f"{r['Type'] or '':<15} {r.get('UsageType') or '':<30} "
              f"{r.get('ExtractOmniDataTransformName') or ''}")


def cmd_status(args):
    """Show detailed status for a single template."""
    check_org(args.target_org)
    template = _resolve_template(args.name, args.target_org, require_unique=False)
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

    library_id = _find_library(args.target_org)
    try:
        doc_id = _template_doc_id(template, library_id, args.target_org)
        cv_records = _rows_or_exit(
            {"Id": TEXT, "VersionNumber": TEXT_OR_NULL, "ContentSize": NUMBER, "CreatedDate": TEXT}, f"FROM ContentVersion "
            f"WHERE ContentDocumentId = '{soql_escape(doc_id)}' ORDER BY VersionNumber DESC LIMIT 3", args.target_org)
        if cv_records:
            print(f"\n  ContentDocument:   {doc_id}")
            print(f"  Latest versions:")
            for cv in cv_records:
                size_kb = cv["ContentSize"] // 1024
                print(f"    v{cv['VersionNumber']}: {cv['Id']} ({size_kb}KB, {cv['CreatedDate']})")
    except FileNotResolved:
        print(f"\n  ContentDocument:   not resolved (see the error above)")


def cmd_deactivate(args):
    """Deactivate a template (IsActive=false, Status=Draft)."""
    check_org(args.target_org)
    template = _resolve_template(args.template_id or args.name, args.target_org, require_unique=True)
    if not template["IsActive"]:
        print(f"Template '{template['Name']}' is already inactive (Status={template['Status']}).")
        return

    if args.dry_run:
        print(f"[DRY RUN] Would deactivate: {template['Name']} (v{template['VersionNumber']}, {template['Id']}) -> inactive, Status=Draft")
        return
    print(f"Deactivating: {template['Name']} (v{template['VersionNumber']})")
    success = _sf_update("DocumentTemplate", template["Id"],
                         "IsActive=false Status=Draft", args.target_org)
    if success:
        print(f"  Done. Status: Draft")
    else:
        sys.exit(1)


def cmd_activate(args):
    """Activate a template (IsActive=true, Status=Active)."""
    check_org(args.target_org)
    template = _resolve_template(args.template_id or args.name, args.target_org, require_unique=True)
    if template["IsActive"]:
        print(f"Template '{template['Name']}' is already active.")
        return

    if args.dry_run:
        print(f"[DRY RUN] Would activate: {template['Name']} (v{template['VersionNumber']}, {template['Id']}) -> active, Status=Active")
        return
    print(f"Activating: {template['Name']} (v{template['VersionNumber']})")
    success = _sf_update("DocumentTemplate", template["Id"],
                         "IsActive=true Status=Active", args.target_org)
    if success:
        print(f"  Done. Status: Active")
    else:
        sys.exit(1)


def cmd_upload(args):
    """Upload a new binary to an existing template's ContentDocument."""
    content = _docx_bytes(args.file)
    load_requests()
    check_org(args.target_org)
    template = _resolve_template(args.template_id or args.name, args.target_org, require_unique=True)
    library_id = _find_library(args.target_org)
    doc_id = _template_doc_id(template, library_id, args.target_org, args.content_doc_id, writes=True)
    if args.dry_run:
        print(f"[DRY RUN] {template['Name']} ({template['Id']}): would upload {args.file} ({len(content) // 1024}KB) "
              f"as a new version of ContentDocument {doc_id}, linked to the template first if it has no link")
        return

    auth = _get_rest_auth(args.target_org)  # asked for first: without it, no link is made either
    if not _ensure_content_link(template["Id"], template["Name"], doc_id, args.target_org):
        print("ERROR: the template's file link is not verified; nothing was uploaded.",
              file=sys.stderr)
        sys.exit(1)
    print(f"Uploading to: {template['Name']} (ContentDocument: {doc_id})")
    print(f"  File: {args.file} ({len(content) // 1024}KB)")

    cv_id = _rest_create("ContentVersion", _version_body(template["Name"], content, ContentDocumentId=doc_id), auth,
                         "the upload of the file")
    if cv_id is None:
        sys.exit(1)
    print(f"  Created ContentVersion: {cv_id}")


def cmd_create(args):
    """Create a new DocumentTemplate and upload the .docx to the library."""
    # Validate before uploading, so a rejected create leaves no orphan file.
    if args.mapping_method == "ContextService" and not (
            args.context_definition and args.context_mapping):
        stop("--mapping-method ContextService needs --context-definition and --context-mapping")
    if not args.name.strip():
        stop("the template's name is blank, as an unset shell variable gives; give a name")
    _field("Name", args.name)  # the link's Name; a name it cannot hold would fail after the two uploads
    content = _docx_bytes(args.file)
    load_requests()
    check_org(args.target_org)
    library_id = _find_library(args.target_org)

    existing = _rows_or_exit({"Id": TEXT}, f"FROM DocumentTemplate WHERE Name = '{soql_escape(args.name)}'", args.target_org)
    if existing:
        print(f"ERROR: DocumentTemplate '{args.name}' already exists (Id: {existing[0]['Id']}). "
              f"Use 'upload' to replace its binary.", file=sys.stderr)
        sys.exit(1)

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

    if args.dry_run:
        print(f"[DRY RUN] Would create this DocumentTemplate{', then activate it' if args.activate else ''}, with "
              f"{args.file} ({len(content) // 1024}KB) as a new file in the library, linked to it:")
        print(json.dumps(dt_body, indent=2))
        return
    print(f"Creating template: {args.name}")
    print(f"  File: {args.file} ({len(content) // 1024}KB)")

    auth = _get_rest_auth(args.target_org)
    cv_id = _rest_create("ContentVersion", _version_body(args.name, content, FirstPublishLocationId=library_id), auth,
                         "the upload of the file")
    if cv_id is None:
        sys.exit(1)
    print(f"  Uploaded to library: ContentVersion {cv_id}")
    dt_id = _rest_create("DocumentTemplate", dt_body, auth, "the creation of the DocumentTemplate")
    if dt_id is None:
        sys.exit(1)
    print(f"  Created DocumentTemplate: {dt_id}")
    cd_rows = _rows({"ContentDocumentId": TEXT}, f"FROM ContentVersion WHERE Id = '{soql_escape(cv_id)}'", args.target_org)
    if not cd_rows or not _ensure_content_link(dt_id, args.name,
                                               cd_rows[0]["ContentDocumentId"], args.target_org):
        print("ERROR: template created but its file link is not verified; "
              "do not activate.", file=sys.stderr)
        sys.exit(1)

    if args.activate:
        print(f"  Activating...")
        what = "the template was created as a Draft; its activation"
        status, answer, _ = _rest_call("patch", f"DocumentTemplate/{dt_id}", auth, what, {"IsActive": True, "Status": "Active"})
        if status != 204:  # 204 and no body is what the API documents for a changed record
            if status is not None:
                _not_proven(what, answer, http=status)
            sys.exit(1)
        print("  Status: Active")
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
        stop("No fields to update. Use --extract-odt, --transform-odt, --usage-type, --mechanism, --mapping-method, or a "
             "--context-*/--custom-class option.")

    check_org(args.target_org)
    template = _resolve_template(args.template_id or args.name, args.target_org, require_unique=True)
    values_str = " ".join(updates)
    print(f"Updating: {template['Name']} ({template['Id']})")
    print(f"  Fields: {values_str}")

    # An active template rejects field edits ("You cannot update fields when the
    # active field is selected"), so --reactivate wraps the edit.
    if template["IsActive"] and not args.reactivate:
        print("ERROR: template is active; pass --reactivate to deactivate, edit and "
              "reactivate it.", file=sys.stderr)
        sys.exit(1)
    if args.dry_run:
        print("[DRY RUN] Would write these fields"
              f"{', with the template inactive during the edit' if template['IsActive'] else ''}")
        return
    with _deactivated(template, args.target_org):
        if not _sf_update("DocumentTemplate", template["Id"], values_str, args.target_org):
            sys.exit(1)
    print("  Done.")


def cmd_replace(args):
    """Full lifecycle: deactivate -> upload -> reactivate."""
    content = _docx_bytes(args.file)
    load_requests()
    check_org(args.target_org)
    template = _resolve_template(args.template_id or args.name, args.target_org, require_unique=True)
    library_id = _find_library(args.target_org)
    doc_id = _template_doc_id(template, library_id, args.target_org, args.content_doc_id, writes=True)
    if args.dry_run:
        print(f"[DRY RUN] {template['Name']} ({template['Id']}): would upload {args.file} ({len(content) // 1024}KB) "
              f"as a new version of ContentDocument {doc_id}, linked to the template first if it has no link{', and the template is inactive during the upload' if template['IsActive'] else ''}")
        return

    auth = _get_rest_auth(args.target_org)  # asked for first: without it, no link is made either
    if not _ensure_content_link(template["Id"], template["Name"], doc_id, args.target_org):
        print("ERROR: the template's file link is not verified; nothing was uploaded.",
              file=sys.stderr)
        sys.exit(1)
    print(f"Replace lifecycle for: {template['Name']}")
    print(f"  File: {args.file} ({len(content) // 1024}KB)")

    was_active = template["IsActive"]
    print("  Deactivating, uploading, reactivating..." if was_active else "  Already inactive; uploading...")
    with _deactivated(template, args.target_org):
        cv_id = _rest_create("ContentVersion", _version_body(template["Name"], content, ContentDocumentId=doc_id), auth,
                             "the upload of the file")
        if cv_id is None:
            sys.exit(1)
        print(f"    ContentVersion: {cv_id}")
    print(f"  Done. Template binary replaced ({'active again' if was_active else 'remains inactive'}).")


def cmd_download(args):
    """Download a template .docx or any ContentVersion by ID."""
    if not (args.version_id or args.template):
        stop("Specify --template <name> or --version-id <068XXXXXXXXXXXXAAA>")
    # An Id shape check: the value goes into the SOQL below and the VersionData URL path.
    if args.version_id and not re.fullmatch(r"068[a-zA-Z0-9]{12}(?:[a-zA-Z0-9]{3})?", args.version_id):
        stop(f"--version-id must be a ContentVersion ID (068 prefix), got: {args.version_id}")
    load_requests()
    check_org(args.target_org)

    if args.version_id:
        cv_id = args.version_id
        cv_records = _rows_or_exit({"Title": TEXT, "FileExtension": TEXT_OR_NULL},
                                   f"FROM ContentVersion WHERE Id = '{cv_id}'", args.target_org)
        title = cv_records[0]["Title"] if cv_records else "download"
        ext = cv_records[0]["FileExtension"] or "bin" if cv_records else "bin"
        default_filename = f"{title}.{ext}"
    else:
        template = _resolve_template(args.template, args.target_org, require_unique=False)
        library_id = _find_library(args.target_org)
        doc_id = _template_doc_id(template, library_id, args.target_org)
        cv_records = _rows_or_exit({"Id": TEXT}, f"FROM ContentVersion WHERE ContentDocumentId = '{soql_escape(doc_id)}' "
                                   f"ORDER BY VersionNumber DESC LIMIT 1", args.target_org)
        if not cv_records:
            print(f"ERROR: No ContentVersion found for ContentDocument {doc_id}",
                  file=sys.stderr)
            sys.exit(1)
        cv_id = cv_records[0]["Id"]
        default_filename = f"{template['Name']}.docx"

    # The org's text gives a file name and never a folder.
    output_path = args.output or os.path.basename(default_filename)
    overwrite = os.environ.get("DOCGEN_FORCE_OVERWRITE") == "1"
    exists = f"'{output_path}' already exists. Set DOCGEN_FORCE_OVERWRITE=1 or choose a different --output path."
    try:
        os.lstat(output_path)
        if not overwrite:  # an early answer only; the link below is what protects a file
            stop(exists)
    except FileNotFoundError:
        pass
    except OSError as exc:
        stop(f"cannot write the file ({exc.strerror}): {output_path}")
    print(f"Downloading ContentVersion {cv_id} -> {output_path}")
    status, answer, resp = _rest_call("get", f"ContentVersion/{cv_id}/VersionData", _get_rest_auth(args.target_org),
                                      "the file was not downloaded")
    if status != 200:
        if status is not None:
            print(f"ERROR: the file was not downloaded: HTTP {status}{refusal_detail(answer)}", file=sys.stderr)
        sys.exit(1)
    temporary = None
    try:
        try:
            name = f"{os.path.dirname(output_path) or '.'}/.docgen-{os.urandom(8).hex()}"
            handle = os.open(name, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o666)
            temporary = name  # only now: a name that was there already is not this run's to remove
            with os.fdopen(handle, "wb") as output:
                output.write(resp.content)
            if overwrite:
                os.replace(temporary, output_path)
                temporary = None  # it has moved: nothing is left to remove
        except OSError as exc:
            stop(f"cannot write the file ({exc.strerror}): {output_path}")
        if not overwrite:
            try:
                os.link(temporary, output_path)  # fails where anything has that name, and touches nothing of it
            except FileExistsError:
                stop(exists)
            except OSError as exc:
                print(f"ERROR: the file was not saved: the file system refused the link that gives it its name "
                      f"({exc.strerror}): {' '.join(output_path.splitlines())}", file=sys.stderr)
                sys.exit(1)
    finally:
        if temporary:
            with contextlib.suppress(OSError):  # a refused cleanup hides no line that is already printed
                os.unlink(temporary)
    print(f"  Saved: {output_path} ({len(resp.content) // 1024}KB)")


def main():
    parser = OdtArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="command", required=True)

    # list
    list_p = subparsers.add_parser("list", help="List all DocumentTemplates")
    list_p.add_argument("--target-org", action=OneOrg, required=True, help="sf CLI alias or username of the org")
    list_p.add_argument("--json", action="store_true", dest="json_output")

    # status
    status_p = subparsers.add_parser("status", help="Show template detail")
    status_p.add_argument("name", help="Template name or Id (2dt...)")
    status_p.add_argument("--target-org", action=OneOrg, required=True, help="sf CLI alias or username of the org")
    status_p.add_argument("--json", action="store_true", dest="json_output")

    # deactivate
    deact_p = subparsers.add_parser("deactivate", help="Deactivate a template")
    deact_p.add_argument("name", help="Template name or Id")
    deact_p.add_argument("--target-org", action=OneOrg, required=True, help="sf CLI alias or username of the org")
    deact_p.add_argument("--template-id", help="Explicit template Id for disambiguation")

    # activate
    act_p = subparsers.add_parser("activate", help="Activate a template")
    act_p.add_argument("name", help="Template name or Id")
    act_p.add_argument("--target-org", action=OneOrg, required=True, help="sf CLI alias or username of the org")
    act_p.add_argument("--template-id", help="Explicit template Id for disambiguation")

    # upload
    up_p = subparsers.add_parser("upload", help="Upload new binary to existing template")
    up_p.add_argument("name", help="Template name or Id")
    up_p.add_argument("file", help="Path to .docx or .dt file")
    up_p.add_argument("--target-org", action=OneOrg, required=True, help="sf CLI alias or username of the org")
    up_p.add_argument("--template-id", help="Explicit template Id for disambiguation")
    up_p.add_argument("--content-doc-id", help="Explicit ContentDocument Id (069...)")

    # create
    cr_p = subparsers.add_parser("create", help="Create new template + upload file")
    cr_p.add_argument("name", help="Template name")
    cr_p.add_argument("file", help="Path to .docx or .dt file")
    cr_p.add_argument("--target-org", action=OneOrg, required=True, help="sf CLI alias or username of the org")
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
    upd_p.add_argument("--target-org", action=OneOrg, required=True, help="sf CLI alias or username of the org")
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
    rep_p.add_argument("--target-org", action=OneOrg, required=True, help="sf CLI alias or username of the org")
    rep_p.add_argument("--template-id", help="Explicit template Id for disambiguation")
    rep_p.add_argument("--content-doc-id", help="Explicit ContentDocument Id (069...)")

    # download
    dl_p = subparsers.add_parser("download", help="Download template .docx or ContentVersion")
    source = dl_p.add_mutually_exclusive_group()
    source.add_argument("--template", help="Template name to download source .docx")
    source.add_argument("--version-id", help="ContentVersion Id (068XXXXXXXXXXXXAAA) to download directly")
    dl_p.add_argument("--target-org", action=OneOrg, required=True, help="sf CLI alias or username of the org")
    dl_p.add_argument("--output", "-o", help="Output file path (default: the file's name in the org, in the current folder)")

    for writer in (deact_p, act_p, up_p, cr_p, upd_p, rep_p):
        writer.add_argument("--dry-run", action="store_true", help="Read the org, print the change and write nothing")

    args = parser.parse_args()

    for option in ("template_id", "content_doc_id"):
        value = getattr(args, option, None)
        if value is not None and not _is_id(value):
            stop(f"--{option.replace('_', '-')} must be a record id, 15 or 18 letters and digits, got: '{value}'")
    if getattr(args, "template_id", None) and not args.template_id.startswith("2dt"):
        stop(f"--template-id must be a template's id, which starts with 2dt, got: '{args.template_id}'")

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
