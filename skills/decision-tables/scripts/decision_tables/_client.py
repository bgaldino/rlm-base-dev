#!/usr/bin/env python3
"""Authenticated ``sf``-CLI transport for the Decision Table toolkit.

Tooling handles setup objects, Connect handles CSV data/version resources, and
normal REST handles source rows and recipe mappings. Request bodies travel on
stdin; this module never handles access tokens.
"""

import base64
import json
import subprocess
import sys
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional
from urllib.parse import quote

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "_shared"))
import sf_rest  # noqa: E402
from sf_rest import eprint  # noqa: E402,F401

DEFAULT_API_VERSION = "68.0"
CONNECT_BASE = "connect/business-rules/decision-table"
DEFINITIONS_PATH = f"{CONNECT_BASE}/definitions"


class DecisionTableClientError(sf_rest.SfRestError):
    """Raised when a CLI call fails in a way the caller should surface."""


def exit_code(exc: Exception, transport: Any = None) -> int:
    """The exit code for a failure: 2 when there is no ``sf``, or no connection or sign-in to the org, else 1.

    ``sf`` prints whatever the org answers, so a failure without an answer means that it never got through: it does
    not know the org, could not sign in or could not reach it. Its many messages for that are not read. Always 1 once
    ``transport`` has sent a write: 2 tells the caller that nothing was done.
    """
    if not isinstance(exc, DecisionTableClientError) or getattr(transport, "wrote", False):
        return 1
    if isinstance(exc.__cause__, FileNotFoundError) or sf_rest._AUTH_CODES.intersection(exc.error_codes):
        return 2
    return 2 if exc.returncode and not exc.body else 1


def _run_sf(args: List[str], *, input_text: Optional[str] = None,
            timeout: int = sf_rest.READ_TIMEOUT) -> subprocess.CompletedProcess:
    return sf_rest.run_sf(args, input_text=input_text, timeout=timeout, error=DecisionTableClientError,
                          terse=True, log_file=True)


def _body_details(body: Dict[str, Any]) -> List[str]:
    """How many rows each collection of a definition has, for the dry-run line."""
    return [f"{name}={len(body[name])}" for name in ("parameters", "decisionTableParameters", "sourceCriteria",
                                                     "decisionTableSourceCriterias") if isinstance(body.get(name), list)]


def _summarize_body(body: Any) -> str:
    return sf_rest.body_shape(body, _body_details)


def connect_request(
    method: str,
    path: str,
    body: Any = None,
    *,
    target_org: str,
    api_version: str = DEFAULT_API_VERSION,
    dry_run: bool = False,
    logger: Callable[..., None] = None,
    timeout: Optional[int] = None,
) -> Any:
    """Make an authenticated Salesforce REST/Connect/Tooling request via the sf CLI.

    ``path`` is relative to ``/services/data/vXX.0/`` (e.g.
    ``connect/business-rules/decision-table/definitions/<id>``,
    ``tooling/query?q=...``, or ``query?q=...``); the versioned prefix is
    prepended automatically because ``sf api request rest`` 404s on a bare path.

    ``body`` (a dict/list) is JSON-serialized and piped on stdin via ``-b -``.
    When ``dry_run`` is set, **mutating** verbs (anything other than GET/HEAD)
    are logged and skipped (returning ``{}``); **reads always execute** so the
    orchestrator can still resolve ids and log the real mutation sequence.

    Returns parsed JSON (``{}`` for an empty/204 response). Raises
    :class:`DecisionTableClientError` on a non-zero CLI exit.
    """
    return sf_rest.request(
        method, path, body, target_org=target_org, api_version=api_version, dry_run=dry_run, logger=logger,
        timeout=timeout, run=_run_sf, shape=_summarize_body, error=DecisionTableClientError, terse=True,
    )


# --------------------------------------------------------------------------- #
# Tooling API — the 5 Decision Table setup objects live here, NOT on /sobjects.
# --------------------------------------------------------------------------- #

def tooling_query(
    soql: str, *, target_org: str, api_version: str = DEFAULT_API_VERSION
) -> List[Dict[str, Any]]:
    """Run a **Tooling** SOQL query (``/tooling/query``) and return its records.

    Follows ``nextRecordsUrl`` pagination. The setup objects (``DecisionTable``
    et al.) are only queryable through the Tooling surface, so DeveloperName →
    id resolution and the child-object reads go through here, not ``soql_query``.
    """
    return _paginated_query(
        f"tooling/query?q={quote(soql)}", target_org=target_org, api_version=api_version
    )


def tooling_sobject_request(
    method: str,
    sobject: str,
    record_id: Optional[str] = None,
    suffix: Optional[str] = None,
    body: Any = None,
    *,
    target_org: str,
    api_version: str = DEFAULT_API_VERSION,
    dry_run: bool = False,
    logger: Callable[..., None] = None,
) -> Any:
    """Tooling SObject request (``tooling/sobjects/{sobject}[/{id}][/{suffix}]``).

    ``suffix`` supports ``describe`` (``tooling/sobjects/DecisionTable/describe``).
    A Tooling GET of ``DecisionTable/{id}`` returns the ``Metadata`` complexvalue
    with the definition's children (parameters/criteria) inlined. Definition
    mutations use the same path.
    """
    path = f"tooling/sobjects/{sobject}"
    if record_id:
        path = f"{path}/{record_id}"
    if suffix:
        path = f"{path}/{suffix}"
    return connect_request(
        method, path, body,
        target_org=target_org, api_version=api_version, dry_run=dry_run, logger=logger,
    )


def sobjects_request(
    method: str,
    sobject: str,
    record_id: Optional[str] = None,
    body: Any = None,
    *,
    target_org: str,
    api_version: str = DEFAULT_API_VERSION,
    dry_run: bool = False,
    logger: Callable[..., None] = None,
) -> Any:
    """Normal-REST SObject request (``sobjects/{sobject}[/{id}]``).

    Used only for non-Tooling reads — ``PricingRecipeTableMapping`` (trace) and
    source-object describes for the data dump. The setup objects use
    :func:`tooling_sobject_request` instead.
    """
    path = f"sobjects/{sobject}"
    if record_id:
        path = f"{path}/{record_id}"
    return connect_request(
        method, path, body,
        target_org=target_org, api_version=api_version, dry_run=dry_run, logger=logger,
    )


# --------------------------------------------------------------------------- #
# CSV Based Decision Table — data upload + read (dataSourceType == CsvUpload).
#
# A CsvUpload table's rows do NOT live on a queryable SObject; they are loaded by
# a two-request upload flow and read back through a Connect data sub-resource:
#
#   1. Insert a ``ContentVersion`` holding the CSV (first row = column headers
#      matching the INPUT/OUTPUT ``fieldName``s) → a ``068…`` ContentVersion id.
#   2. POST that id to the table's ``/file`` sub-resource:
#      ``connect/business-rules/decision-table/{0lD…}/file?versionNumber=N`` with
#      ``{"fileId":"068…"}`` — the rows are **appended** to file-import version N.
#      ⚠ Without ``versionNumber`` the POST still succeeds and the unscoped data
#      GET lists the rows, but they belong to no version (``?versionNumber=N``
#      returns none) and the lookup answers No Match. Setup's Add Data sends the
#      version number too. The import is **async**
#      (``Metadata.uploadStatus``: UploadInProgress → Completed/…), but rows are
#      queryable via the data GET within seconds.
#
# The ``/data`` **GET** (v62+) reads rows back:
#   ``.../{0lD…}/data[?versionNumber=N][&filter=Field:Value][&limit=N]``
#   (unscoped, it also lists rows that belong to no version; scope it to check a load)
#   → ``{"rows":[{"id":"1FI…","rowData":{…}}],"totalRows":<count returned>}``.
# ⚠ ``totalRows`` is the count of rows IN THE RESPONSE (not a grand total) and
# ``offset`` is unreliable — read once with an optional ``limit``, never page by
# offset. The authoritative write path is ``/file``.
# --------------------------------------------------------------------------- #

def content_version_insert(
    title: str,
    csv_text: str,
    *,
    path_on_client: str = "decision_table_rows.csv",
    target_org: str,
    api_version: str = DEFAULT_API_VERSION,
    dry_run: bool = False,
    logger: Callable[..., None] = None,
) -> Any:
    """Insert a ``ContentVersion`` holding ``csv_text`` (base64) → the ``068…`` id.

    The CSV body is UTF-8 encoded and base64-wrapped into ``VersionData``.
    Returns the parsed POST response; the returned id is passed to
    :func:`upload_decision_table_csv`.
    """
    version_data = base64.b64encode(csv_text.encode("utf-8")).decode("ascii")
    body = {"Title": title, "PathOnClient": path_on_client, "VersionData": version_data}
    return sobjects_request(
        "POST", "ContentVersion", body=body,
        target_org=target_org, api_version=api_version, dry_run=dry_run, logger=logger,
    )


def upload_decision_table_csv(
    record_id: str,
    file_id: str,
    version_number: int,
    *,
    target_org: str,
    api_version: str = DEFAULT_API_VERSION,
    dry_run: bool = False,
    logger: Callable[..., None] = None,
) -> Any:
    """POST a ContentVersion ``file_id`` to a table's ``/file`` sub-resource (async).

    Rows are appended to file-import version ``version_number``; rows posted
    without it belong to no version and never reach the lookup. The import is
    asynchronous; callers must poll ``Metadata.uploadStatus`` rather than
    treating this response as completion.
    """
    path = f"{CONNECT_BASE}/{record_id}/file?versionNumber={int(version_number)}"
    body = {"fileId": file_id}
    return connect_request(
        "POST", path, body,
        target_org=target_org, api_version=api_version, dry_run=dry_run, logger=logger,
    )


def get_decision_table_data(
    record_id: str,
    *,
    row_filter: Optional[str] = None,
    limit: Optional[int] = None,
    version_number: Optional[int] = None,
    target_org: str,
    api_version: str = DEFAULT_API_VERSION,
) -> Any:
    """GET the uploaded rows of a CsvUpload table (``.../{id}/data``, v62+).

    Without ``version_number`` the GET also lists rows that belong to no
    file-import version, which the lookup never sees; pass it to read one version.

    Accepts an optional ``row_filter`` (``"Field:Value"``) and ``limit``. Returns
    the parsed envelope ``{"rows":[{"id","rowData":{…}}],"totalRows":<count>}``.
    A read — always executes, even under a dry-run transport. Reads the response
    in ONE call (``totalRows`` counts returned rows, not a grand total; ``offset``
    is unreliable — see the module note), so callers cap with ``limit`` rather than
    paging.
    """
    query: List[str] = []
    if version_number is not None:
        query.append(f"versionNumber={int(version_number)}")
    if row_filter:
        query.append(f"filter={quote(row_filter)}")
    if limit is not None:
        query.append(f"limit={int(limit)}")
    path = f"{CONNECT_BASE}/{record_id}/data"
    if query:
        path += "?" + "&".join(query)
    return connect_request(
        "GET", path, None, target_org=target_org, api_version=api_version
    )


def soql_literal(value: Any) -> str:
    """Escape a value for safe interpolation inside a single-quoted SOQL literal.

    Backslash, quote, newline and carriage return, the rule of scripts/soql_literal.py.
    """
    text = str(value).replace("\\", "\\\\").replace("'", "\\'")
    return text.replace("\n", "\\n").replace("\r", "\\r")


def _paginated_query(
    initial_path: str, *, target_org: str, api_version: str
) -> List[Dict[str, Any]]:
    """Shared pagination for normal-REST and Tooling query endpoints.

    ``nextRecordsUrl`` from the Tooling endpoint is a versioned absolute path
    (``/services/data/vXX.0/tooling/query/01g…``); strip the versioned prefix so
    ``connect_request`` rebuilds it, preserving the ``tooling/`` segment.
    """
    return sf_rest.records(initial_path, lambda path: connect_request(
        "GET", path, None, target_org=target_org, api_version=api_version))


def soql_query(
    soql: str, *, target_org: str, api_version: str = DEFAULT_API_VERSION
) -> List[Dict[str, Any]]:
    """Run a **normal-REST** SOQL query and return its ``records`` list.

    Follows ``nextRecordsUrl``. Used for ``PricingRecipeTableMapping`` and
    source-object row dumps — NOT the setup objects (use :func:`tooling_query`).
    """
    return _paginated_query(
        f"query?q={quote(soql)}", target_org=target_org, api_version=api_version
    )


def fail_json(as_json, message, summary=None, code=1):
    """Report a controlled CLI failure and return the exit `code` (default 1).

    Always logs `message` to stderr. When `as_json` is set, also writes a JSON
    object to stdout carrying `message` under ``"error"`` (merged over any partial
    `summary` already accumulated). This makes the post-argument-parsing
    ``--json`` contract uniform: a structured caller gets JSON on stdout for every
    controlled non-zero exit — input, validation, resolve, or mutation phase —
    instead of switching to stderr parsing based on where the run failed.
    """
    eprint(message)
    if as_json:
        payload = dict(summary or {})
        payload["error"] = message
        print(json.dumps(payload, indent=2, default=str))
    return code


class Transport:
    """Binds the CLI transport to one org / api-version / dry-run setting.

    A thin OO wrapper over the module functions above and the injectable seam
    used by the CLIs and offline tests.

    ``dry_run`` on the bound transport short-circuits *mutating* verbs
    (everything but GET/HEAD) — they are logged and skipped; reads always execute
    so a dry-run can still resolve ids and log the real mutation sequence.
    """

    def __init__(self, target_org: str, api_version: str = DEFAULT_API_VERSION,
                 dry_run: bool = False, logger: Callable[..., None] = None):
        self.target_org = target_org
        self.api_version = api_version
        self.dry_run = dry_run
        self.logger = logger or eprint
        self.wrote = False  # a write was sent, whatever came of it

    def _dry(self, method: str, dry_run: Optional[bool]) -> bool:
        dry_run = self.dry_run if dry_run is None else dry_run
        self.wrote = self.wrote or not (dry_run or method.upper() in sf_rest.READS)
        return dry_run

    def connect(self, method: str, path: str, body: Any = None,
                *, dry_run: Optional[bool] = None, timeout: Optional[int] = None) -> Any:
        return connect_request(
            method, path, body,
            target_org=self.target_org, api_version=self.api_version,
            dry_run=self._dry(method, dry_run),
            logger=self.logger, timeout=timeout,
        )

    def tooling_query(self, query: str) -> List[Dict[str, Any]]:
        # Reads always execute (non-mutating), even under dry_run.
        return tooling_query(
            query, target_org=self.target_org, api_version=self.api_version
        )

    def tooling_sobject(self, method: str, sobject: str, record_id: Optional[str] = None,
                        suffix: Optional[str] = None, body: Any = None,
                        *, dry_run: Optional[bool] = None) -> Any:
        return tooling_sobject_request(
            method, sobject, record_id, suffix, body,
            target_org=self.target_org, api_version=self.api_version,
            dry_run=self._dry(method, dry_run),
            logger=self.logger,
        )

    def soql(self, query: str) -> List[Dict[str, Any]]:
        # Reads always execute (non-mutating), even under dry_run.
        return soql_query(
            query, target_org=self.target_org, api_version=self.api_version
        )

    # -- CSV Based Decision Table data layer (dataSourceType == CsvUpload) --

    def content_version_insert(self, title: str, csv_text: str,
                               *, path_on_client: str = "decision_table_rows.csv",
                               dry_run: Optional[bool] = None) -> Any:
        return content_version_insert(
            title, csv_text, path_on_client=path_on_client,
            target_org=self.target_org, api_version=self.api_version,
            dry_run=self._dry("POST", dry_run),
            logger=self.logger,
        )

    def upload_decision_table_csv(self, record_id: str, file_id: str,
                                  version_number: int,
                                  *, dry_run: Optional[bool] = None) -> Any:
        return upload_decision_table_csv(
            record_id, file_id, version_number,
            target_org=self.target_org, api_version=self.api_version,
            dry_run=self._dry("POST", dry_run),
            logger=self.logger,
        )

    def get_decision_table_data(self, record_id: str, *,
                                row_filter: Optional[str] = None,
                                limit: Optional[int] = None,
                                version_number: Optional[int] = None) -> Any:
        # Reads always execute (non-mutating), even under dry_run.
        return get_decision_table_data(
            record_id, row_filter=row_filter, limit=limit, version_number=version_number,
            target_org=self.target_org, api_version=self.api_version,
        )
