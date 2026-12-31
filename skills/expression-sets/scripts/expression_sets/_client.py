#!/usr/bin/env python3
"""Shared ``sf``-CLI transport for the Expression Set scripts (read *and* mutate).

Auth is delegated entirely to the ``sf`` CLI — this module never handles access
tokens, matching the standalone-script pattern already used in this repo
(``skills/context-service/scripts/context_service/_client.py``, ``scripts/erd/*``). Every request goes
through ``sf api request rest '<path>' -X <METHOD> [-b -] --target-org <alias>``,
which authenticates with the CLI's stored credentials.

``--target-org`` is always the *SF CLI* alias/username (e.g.
``rlm-base__beta``), NEVER the CCI alias — there is no token on any
command line and no CCI-vs-SF alias ambiguity.

The BRE Expression Set Connect resource is ``connect/business-rules/
expression-set/{9QL}`` where ``{9QL}`` is the runtime ``ExpressionSet`` record
Id. Mutation bodies are piped on **stdin** via ``-b -`` — no temp files, no
shell-quoting.

The pure payload/graph/overlay logic lives in ``_payload`` / ``_graph`` /
``_overlay``; this module is transport only.
"""

import subprocess
import sys
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional
from urllib.parse import quote

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "_shared"))
import sf_rest  # noqa: E402
from sf_rest import eprint  # noqa: E402,F401

DEFAULT_API_VERSION = "68.0"
CONNECT_BASE = "connect/business-rules/expression-set"


class ExpressionSetClientError(sf_rest.SfRestError):
    """Raised when a CLI call fails in a way the caller should surface."""


def exit_code(exc: Exception, transport: Any = None) -> int:
    """The exit code for a failure: 2 when there is no ``sf``, or no connection or sign-in to the org, else 1.

    ``sf`` prints whatever the org answers, so a failure without an answer means that it never got through: it does
    not know the org, could not sign in or could not reach it. Its many messages for that are not read. Always 1 once
    ``transport`` has sent a write: 2 tells the caller that nothing was done. An error that wraps a failed call, as
    the lifecycle's does when its recovery fails too, counts as that call.
    """
    while exc.__cause__ and not isinstance(exc, ExpressionSetClientError):
        exc = exc.__cause__
    if not isinstance(exc, ExpressionSetClientError) or getattr(transport, "wrote", False):
        return 1
    if isinstance(exc.__cause__, FileNotFoundError) or sf_rest._AUTH_CODES.intersection(exc.error_codes):
        return 2
    return 2 if exc.returncode and not exc.body else 1


def _run_sf(args: List[str], *, input_text: Optional[str] = None,
            timeout: int = sf_rest.READ_TIMEOUT) -> subprocess.CompletedProcess:
    return sf_rest.run_sf(args, input_text=input_text, timeout=timeout, error=ExpressionSetClientError)


def _body_details(body: Dict[str, Any]) -> List[str]:
    """Steps and variables per version, for the dry-run line of a definition PATCH of 100 KB and more."""
    versions = body.get("versions")
    return [f"versions[{i}]: {len(v.get('steps') or [])} step(s), {len(v.get('variables') or [])} variable(s)"
            for i, v in enumerate(versions if isinstance(versions, list) else []) if isinstance(v, dict)]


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
    """Make an authenticated Salesforce REST/Connect request via the sf CLI.

    ``path`` is relative to ``/services/data/vXX.0/`` (e.g.
    ``connect/business-rules/expression-set/<9QL>`` or ``query?q=...``); the
    versioned prefix is prepended automatically because ``sf api request rest``
    404s on a bare ``connect/...`` path.

    ``body`` (a dict/list) is JSON-serialized and piped on stdin via ``-b -``.
    When ``dry_run`` is set, **mutating** verbs (anything other than GET/HEAD)
    are logged and skipped (returning ``{}``); **reads always execute** so the
    orchestrator can still resolve ids and log the real mutation sequence.

    Returns parsed JSON (``{}`` for an empty/204 response). Raises
    :class:`ExpressionSetClientError` on a non-zero CLI exit.
    """
    return sf_rest.request(
        method, path, body, target_org=target_org, api_version=api_version, dry_run=dry_run, logger=logger,
        timeout=timeout, run=_run_sf, shape=_summarize_body, error=ExpressionSetClientError,
    )


def connect_get(path: str, target_org: str, api_version: str = DEFAULT_API_VERSION) -> Any:
    """GET a Salesforce REST/Connect resource via the sf CLI and return parsed JSON."""
    return connect_request("GET", path, None, target_org=target_org, api_version=api_version)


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
    """SObject REST request (``sobjects/{sobject}[/{id}]``).

    Used for the version-state PATCHes (``ExpressionSetVersion.IsActive``,
    ``ProcedurePlanDefinitionVersion.IsActive``,
    ``ExpressionSet.ResourceInitializationType``) the Connect resource cannot do.
    """
    path = f"sobjects/{sobject}"
    if record_id:
        path = f"{path}/{record_id}"
    return connect_request(
        method, path, body,
        target_org=target_org, api_version=api_version, dry_run=dry_run, logger=logger,
    )


def soql_literal(value: Any) -> str:
    """Escape a value for safe interpolation inside a single-quoted SOQL literal.

    Backslash, quote, newline and carriage return, the rule of scripts/soql_literal.py.
    """
    text = str(value).replace("\\", "\\\\").replace("'", "\\'")
    return text.replace("\n", "\\n").replace("\r", "\\r")


def soql_query(
    soql: str, *, target_org: str, api_version: str = DEFAULT_API_VERSION
) -> List[Dict[str, Any]]:
    """Run a SOQL query and return its ``records`` list, following ``nextRecordsUrl``.

    Reads always execute (non-mutating), even under dry-run. Pagination mirrors
    the CCI task's ``_soql_query`` so a >2000-row procedure export is complete.
    """
    return sf_rest.records(f"query?q={quote(soql)}", lambda path: connect_request(
        "GET", path, None, target_org=target_org, api_version=api_version))


class Transport:
    """Binds the CLI transport to one org / api-version / dry-run setting.

    A thin OO wrapper over the ``connect_request`` / ``sobjects_request`` /
    ``soql_query`` / ``connect_get`` module functions above. It is the injectable
    seam the lifecycle engine (``_lifecycle.LifecycleEngine``) and the mutator
    CLIs take, so both can be unit-tested with a fake transport (no org): any
    object exposing ``connect`` / ``sobject`` / ``soql`` / ``get`` with these
    signatures works.

    ``dry_run`` on the bound transport short-circuits *mutating* verbs
    (everything but GET/HEAD) in ``connect_request`` — they are logged and
    skipped; reads always execute so a dry-run can still resolve ids and log the
    real mutation sequence.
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

    def get(self, path: str) -> Any:
        """GET a resource (reads always execute, even under dry_run)."""
        return connect_get(path, self.target_org, self.api_version)

    def sobject(self, method: str, sobject: str, record_id: Optional[str] = None,
                body: Any = None, *, dry_run: Optional[bool] = None) -> Any:
        return sobjects_request(
            method, sobject, record_id, body,
            target_org=self.target_org, api_version=self.api_version,
            dry_run=self._dry(method, dry_run),
            logger=self.logger,
        )

    def soql(self, query: str) -> List[Dict[str, Any]]:
        # Reads always execute (non-mutating), even under dry_run.
        return soql_query(
            query, target_org=self.target_org, api_version=self.api_version
        )
