#!/usr/bin/env python3
"""Append CSV rows to a version of a ``CsvUpload`` Decision Table (mutating, preview by default).

The command validates headers, resolves the file-import version, creates a
``ContentVersion``, submits its id to the Connect file resource for that version,
and waits for a terminal import status. It succeeds only on ``Completed``. The
command previews by default and requires ``--confirm`` to write.

The version matters: rows posted without ``versionNumber`` are accepted and
listed by the unscoped data GET, but belong to no version, so the lookup answers
No Match. Setup's Upload CSV → Add Data sends the version number.

Afterward, refresh an Active version (``refresh_decision_table.py --version-number
N``); activate a Draft version with ``activate_decision_table.py`` when it is the
table's only version, otherwise in Setup on the version page. Read the rows back
with ``dump_decision_table_data.py --version-number N``.

Org access: writes.

Exit codes: 0 loaded or previewed; 1 refused, such as a missing column or an unclear version, a call failed, the
import did not end as ``Completed`` in time, or the org has no such table; 2 wrong options, a CSV file that cannot be
read or is empty, no ``sf`` CLI, or no connection or sign-in to the org. A connection or sign-in lost after a write was
sent gives 1.
"""

import argparse
import csv
import io
import json
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE / "_shared")]
_no_bytecode = sys.dont_write_bytecode
sys.dont_write_bytecode = True  # a run leaves no __pycache__ in the skill's folder
try:
    from decision_tables._client import (  # noqa: E402
        DEFAULT_API_VERSION,
        DecisionTableClientError,
        Transport,
        eprint,
        exit_code,
        fail_json,
    )
    from decision_tables._options import OneOrg  # noqa: E402
    from decision_tables._resolve import ResolveError, load_definition  # noqa: E402
finally:
    sys.dont_write_bytecode = _no_bytecode


def _read_csv(path):
    """Read the CSV (or stdin for '-') and return (text, header_list).

    Open files as ``utf-8-sig`` so a UTF-8 BOM (Excel writes one by default) is
    consumed rather than left on the first header as U+FEFF. For stdin the bytes
    are already decoded, so strip a leading BOM from the text. Without this the
    first header parses as ``\ufeffFieldName`` and header validation reports the
    real column missing plus a phantom extra one, refusing a valid file."""
    if path == "-":
        text = sys.stdin.read().lstrip("\ufeff")
    else:
        with open(path, encoding="utf-8-sig") as fh:
            text = fh.read()
    if not text.strip():
        raise ValueError("the CSV file is empty.")
    reader = csv.reader(io.StringIO(text))
    header = next(reader, [])
    return text, [h.strip() for h in header]


# The CsvUpload file contract is INPUT/OUTPUT ``fieldName`` headers only.
# ROWCRITERIA columns are row-filter criteria on the definition, NOT columns in
# the uploaded CSV — requiring their headers would reject a valid file before
# Salesforce sees it.
_CSV_HEADER_USAGES = {"INPUT", "OUTPUT"}
_UPLOAD_TERMINAL_STATUSES = {"Completed", "CompletedWithErrors", "Failed"}
_UPLOAD_TIMEOUT_SECONDS = 120
_UPLOAD_POLL_SECONDS = 3


def _check_headers(header, defn):
    """Compare CSV headers to the definition's INPUT/OUTPUT column fieldNames.

    Returns ``(missing, extra)``. Only INPUT/OUTPUT columns belong in the uploaded
    CSV (ROWCRITERIA are definition-level row filters, not file columns), so only
    those are required. Missing INPUT/OUTPUT columns are fatal because the platform
    rejects that CSV asynchronously; extra columns remain a warning because a valid
    superset and reordered headers are accepted."""
    columns = {p.get("FieldName") for p in defn.get("parameters", [])
               if p.get("FieldName") and p.get("Usage") in _CSV_HEADER_USAGES}
    if not columns:
        return [], []
    header_set = {h for h in header if h}
    missing = sorted(columns - header_set)
    extra = sorted(header_set - columns)
    return missing, extra


def _resolve_version(defn, requested):
    """Return the file-import version number to load, or raise ValueError.

    An explicit ``--version-number`` must name an existing version. Otherwise a
    table with exactly one version uses it; any other shape needs the flag."""
    versions = (defn.get("metadata") or {}).get("decisionTableFileImportVersions") or []
    numbers = sorted(v["versionNumber"] for v in versions
                     if isinstance(v, dict) and isinstance(v.get("versionNumber"), int))
    if requested is not None:
        if requested not in numbers:
            raise ValueError(f"version {requested} does not exist; versions: {numbers}.")
        return requested
    if len(numbers) == 1:
        return numbers[0]
    if not numbers:
        raise ValueError("the table has no file-import version to load rows into.")
    detail = [(v.get("versionNumber"), v.get("versionStatus"))
              for v in versions if isinstance(v, dict)]
    raise ValueError(f"the table has several versions {detail}; pass --version-number.")


def _next_step(defn, version_number):
    """Say how the loaded rows reach the lookup, from the version's status.

    activate_decision_table.py only activates a table's sole version (on a table that is
    already Active it does nothing), so a Draft version in a table with several is
    activated in Setup instead."""
    versions = [v for v in (defn.get("metadata") or {}).get("decisionTableFileImportVersions") or []
                if isinstance(v, dict) and isinstance(v.get("versionNumber"), int)]
    status = next((v.get("versionStatus") for v in versions
                   if v["versionNumber"] == version_number), None)
    if status == "Active":
        return (f"Version {version_number} is Active: refresh it with "
                f"refresh_decision_table.py --version-number {version_number}.")
    if len(versions) == 1:
        return f"Activate version {version_number} with activate_decision_table.py."
    return (f"Activate version {version_number} in Setup on its version page: "
            "activate_decision_table.py only activates a table's sole version "
            "(on a table that is already Active it does nothing).")


def _wait_for_upload_status(transport, record_id, previous_status):
    """Wait for this submission's platform uploadStatus to become terminal.

    A table can retain the preceding upload's terminal value briefly after the
    new POST. Do not accept that stale value until the status changes. On a first
    upload, any non-null status establishes the new submission.
    """
    waited = 0
    transitioned = False
    last = previous_status
    while waited <= _UPLOAD_TIMEOUT_SECONDS:
        record = transport.tooling_sobject("GET", "DecisionTable", record_id)
        metadata = record.get("Metadata") if isinstance(record, dict) else None
        if not isinstance(metadata, dict):
            raise DecisionTableClientError(
                f"Tooling GET of DecisionTable/{record_id} returned no Metadata "
                "while checking uploadStatus."
            )
        last = metadata.get("uploadStatus")
        if last != previous_status and last is not None:
            transitioned = True
        if transitioned and last in _UPLOAD_TERMINAL_STATUSES:
            return last
        time.sleep(_UPLOAD_POLL_SECONDS)
        waited += _UPLOAD_POLL_SECONDS
    raise DecisionTableClientError(
        f"DecisionTable/{record_id} upload did not reach a new terminal "
        f"uploadStatus within {_UPLOAD_TIMEOUT_SECONDS}s (last seen: {last!r})."
    )


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument(
        "--target-org", action=OneOrg, required=True,
        help="SF CLI alias or username; not a CCI org alias.",
    )
    parser.add_argument("--developer-name", required=True,
                        help="DecisionTable DeveloperName (case-sensitive).")
    parser.add_argument("--csv", required=True,
                        help="Path to the CSV file ('-' for stdin). First row = column headers.")
    parser.add_argument("--version-number", type=int, default=None,
                        help="File-import version to append to. Required only when "
                             "the table has more than one version.")
    parser.add_argument("--confirm", action="store_true",
                        help="Actually upload. Without it, only PREVIEWS.")
    parser.add_argument("--api-version", default=DEFAULT_API_VERSION,
                        help=f"API version (default {DEFAULT_API_VERSION}).")
    parser.add_argument("--json", action="store_true", help="Emit a result summary as JSON.")
    args = parser.parse_args(argv)

    try:
        csv_text, header = _read_csv(args.csv)
    except (OSError, ValueError, csv.Error) as exc:
        return fail_json(args.json, f"Error: could not read CSV '{args.csv}': {exc}",
                         {"action": "upload", "developerName": args.developer_name}, code=2)

    preview = not args.confirm
    transport = Transport(args.target_org, api_version=args.api_version,
                          dry_run=preview, logger=eprint)
    eprint(f"Org: {args.target_org}")

    try:
        defn = load_definition(transport, args.developer_name)
    except (DecisionTableClientError, ResolveError) as exc:
        return fail_json(args.json, f"Error: {exc}",
                         {"action": "upload", "developerName": args.developer_name}, code=exit_code(exc, transport))

    table_row = defn["table"]
    record_id = table_row["Id"]
    source_type = (defn.get("metadata") or {}).get("dataSourceType") or table_row.get("SourceObject")
    if source_type not in ("CsvUpload", "CSV"):
        return fail_json(
            args.json,
            f"Error: '{args.developer_name}' dataSourceType is {source_type!r}, not "
            f"'CsvUpload'. The /file upload only applies to CSV Based Decision Tables.",
            {"action": "upload", "developerName": args.developer_name, "id": record_id})

    try:
        version_number = _resolve_version(defn, args.version_number)
    except ValueError as exc:
        return fail_json(
            args.json, f"Error: '{args.developer_name}': {exc}",
            {"action": "upload", "developerName": args.developer_name, "id": record_id})

    eprint(f"\nUpload CSV into DecisionTable '{args.developer_name}' ({record_id}) "
           f"version {version_number}, mode=append, {'PREVIEW' if preview else 'CONFIRM'}")
    missing_headers, extra_headers = _check_headers(header, defn)
    if missing_headers:
        return fail_json(
            args.json,
            "Error: CSV is missing a header for these definition columns: "
            f"{missing_headers}. The platform rejects this file; no upload submitted.",
            {"action": "upload", "developerName": args.developer_name, "id": record_id})
    if extra_headers:
        eprint(f"  note: CSV has headers with no matching column: {extra_headers}.")

    summary = {"action": "upload", "developerName": args.developer_name,
               "id": record_id, "versionNumber": version_number, "mode": "append",
               "dryRun": preview}
    previous_upload_status = (defn.get("metadata") or {}).get("uploadStatus")

    if preview:
        eprint("\n[preview] Would (1) insert a ContentVersion with the CSV, then "
               f"(2) POST its id to the /file sub-resource for version {version_number}. "
               "No mutation performed. "
               "Re-run with --confirm to upload.")
        if args.json:
            print(json.dumps(summary, indent=2, default=str))
        return 0

    try:
        # Store the CSV and obtain its ContentVersion id.
        title = f"DecisionTable {args.developer_name} rows"
        path_on_client = Path(args.csv).name if args.csv != "-" else "decision_table_rows.csv"
        cv = transport.content_version_insert(title, csv_text, path_on_client=path_on_client)
        file_id = cv.get("id") if isinstance(cv, dict) else None
        if not file_id:
            summary["phase"] = "content-version"
            return fail_json(
                args.json,
                f"FAILED: ContentVersion insert returned no id (response: {cv!r}).",
                summary,
            )
        summary["fileId"] = file_id

        # Submit the file id for asynchronous import.
        upload = transport.upload_decision_table_csv(record_id, file_id, version_number)
        summary["upload"] = upload
        summary["phase"] = "processing"
        upload_status = _wait_for_upload_status(
            transport, record_id, previous_upload_status
        )
        summary["uploadStatus"] = upload_status
    except DecisionTableClientError as exc:
        summary.setdefault(
            "phase", "file-upload" if summary.get("fileId") else "content-version"
        )
        return fail_json(args.json, f"FAILED: {exc}", summary, code=exit_code(exc, transport))

    if upload_status != "Completed":
        return fail_json(
            args.json,
            f"FAILED: Salesforce finished the CSV import with "
            f"uploadStatus={upload_status}. The platform does not report which "
            "rows were rejected.",
            summary,
        )

    summary["phase"] = "completed"
    summary["nextStep"] = _next_step(defn, version_number)
    eprint(f"\nUpload completed successfully (uploadStatus=Completed). {summary['nextStep']}")

    if args.json:
        print(json.dumps(summary, indent=2, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
