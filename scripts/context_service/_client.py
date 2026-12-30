#!/usr/bin/env python3
"""Shared transport for the Context Service scripts (read *and* mutate).

Auth is delegated entirely to the ``sf`` CLI — this module never handles access
tokens, matching the standalone-script pattern already used in this repo
(``scripts/erd/validate_erd_against_org.py``,
``scripts/erd/schema_diff/extract_schema.py``, which shell out to ``sf``).

Every request goes through ``sf api request rest '<path>' -X <METHOD> [-b -]
--target-org <alias>``, which makes an authenticated request using the CLI's
stored credentials. No ``access_token`` is ever passed on a command line, and
there is no CCI-vs-SF alias ambiguity: ``--target-org`` is always the *SF CLI*
alias/username (e.g. ``rlm-base__beta``), never the CCI alias (e.g. ``beta``).

Mutation bodies are piped on **stdin** via ``-b -`` (``--body -``) — no temp
files, no shell-quoting. Verified live on 262 / v67.0: the server parses a
stdin-piped JSON body on POST/PATCH/DELETE. On any 4xx/5xx the CLI exits
non-zero and prints the Salesforce error array (``[{errorCode, message}]``) to
stdout; :class:`ContextClientError` captures the parsed ``error_codes`` so
callers can implement DUPLICATE_VALUE / UNKNOWN_EXCEPTION recovery the way
``tasks/rlm_extend_stdctx.py`` does.
"""

import argparse
import json
import subprocess
import sys
from typing import Any, Callable, Dict, List, Optional
from urllib.parse import quote

DEFAULT_API_VERSION = "68.0"
_REQUEST_TIMEOUT = 120  # seconds — reads
# Context-definition create/extend calls can take 5-10 minutes server-side
# (mirrors _READ_TIMEOUT in tasks/rlm_extend_stdctx.py). Used for mutating verbs.
_MUTATION_TIMEOUT = 600  # seconds


class ContextClientError(RuntimeError):
    """Raised when a CLI call fails in a way the caller should surface.

    Carries the parsed Salesforce ``error_codes`` (e.g. ``["DUPLICATE_VALUE"]``)
    and the raw response ``body`` so orchestration code can branch on them
    (recover an existing definition, skip a missing base, etc.) instead of
    re-parsing the message string.
    """

    def __init__(self, message: str, *, error_codes: Optional[List[str]] = None,
                 body: str = "", returncode: Optional[int] = None):
        super().__init__(message)
        self.error_codes = error_codes or []
        self.body = body
        self.returncode = returncode

    def has_error_code(self, code: str) -> bool:
        return code in self.error_codes


def _extract_error_codes(text: str) -> List[str]:
    """Pull Salesforce ``errorCode`` values from a CLI error payload.

    The CLI prints the raw Salesforce error array on stdout for a failed
    request; tolerate a bare object or non-JSON noise (returns []).
    """
    try:
        data = json.loads(text)
    except (ValueError, TypeError):
        return []
    if isinstance(data, list):
        return [d["errorCode"] for d in data if isinstance(d, dict) and d.get("errorCode")]
    if isinstance(data, dict) and data.get("errorCode"):
        return [data["errorCode"]]
    return []


def is_refusal(answer: Any) -> bool:
    """True when the body of an HTTP 2xx answer still reports a failure.

    Connect answers ``isSuccess: false`` (a GET of an unknown definition does, with HTTP 200),
    SObject REST ``success: false``, and an error list has an ``errorCode`` per entry.
    """
    return any(
        isinstance(entry, dict)
        and (entry.get("isSuccess") is False or entry.get("success") is False or bool(entry.get("errorCode")))
        for entry in (answer if isinstance(answer, list) else [answer])
    )


def raise_if_refused(answer: Any, what: str) -> None:
    """ContextClientError when the answer to a write, HTTP 2xx or not, says that it did not succeed."""
    if is_refusal(answer):
        raise ContextClientError(f"the org did not {what}: {json.dumps(answer)[:500]}")


def _parsed(answer: Any) -> Any:
    """The body of an answer, from its text if that is what is given; None for text that is not JSON."""
    try:
        return json.loads(answer) if isinstance(answer, str) else answer
    except ValueError:
        return None


def only_error_code(answer: Any) -> Optional[str]:
    """The ``errorCode`` that every entry of a refusal carries; None when they differ, or one has none."""
    answer = _parsed(answer)
    codes = {entry.get("errorCode") if isinstance(entry, dict) else None
             for entry in (answer if isinstance(answer, list) else [answer])}
    return codes.pop() if len(codes) == 1 else None


def says_no_such_definition(answer: Any, name: str, *, successful: bool) -> bool:
    """True only for an answer that says there is no context definition ``name``.

    That is an error list with NOT_FOUND and nothing else, or the stub of a ``successful`` (HTTP 2xx) response:
    ``isSuccess: false``, no ``errorCode``, and the name asked for as its ``contextDefinitionId``.
    """
    answer = _parsed(answer)
    if isinstance(answer, list):
        return only_error_code(answer) == "NOT_FOUND"
    return (successful and isinstance(answer, dict) and answer.get("isSuccess") is False
            and not answer.get("errorCode") and answer.get("contextDefinitionId") == name)


LEFT_INACTIVE = "Context definition {} is INACTIVE: this run deactivated it and was not asked to activate it."


def active_query(context_id: str) -> str:
    """The query that shows whether a definition is active, for a run that could not confirm it."""
    return f"SELECT IsActive FROM ContextDefinitionVersion WHERE ContextDefinitionId = '{context_id}'"


# What reading a JSON file raises when it cannot be read, a caller's exit 2; content that will not do is another matter.
UNREADABLE = (OSError, UnicodeDecodeError, json.JSONDecodeError)

_AUTH_CODES = {"INVALID_SESSION_ID", "INVALID_AUTH_HEADER"}


def exit_code(exc: Exception, transport: Any = None) -> int:
    """The exit code for a failure: 2 for bad input, no ``sf``, or no connection or sign-in to the org, else 1.

    ``sf`` prints whatever the org answers, so a failure without an answer means that it never got through: it does
    not know the org, could not sign in or could not reach it. Its many messages for that are not read. Always 1 once
    ``transport`` has sent a write: 2 tells the caller that nothing was done.
    """
    if getattr(transport, "wrote", False):
        return 1
    if not isinstance(exc, ContextClientError):
        return 2 if isinstance(exc, ValueError) else 1
    if isinstance(exc.__cause__, FileNotFoundError) or _AUTH_CODES.intersection(exc.error_codes):
        return 2
    return 2 if exc.returncode and not exc.body else 1


def written_text(written: List[str]) -> str:
    """One line on the writes that a failed run had made, ``written`` naming each; "" when there are none."""
    if not written:
        return ""
    counts = {what: written.count(what) for what in written}
    return "Already written by this run: " + ", ".join(
        what + (f" ({n} times)" if n > 1 else "") for what, n in counts.items()) + "."


_answered_orgs = set()  # the orgs that this process had an answer from, whichever function asked


def _run_sf(
    args: List[str], *, input_text: Optional[str] = None, timeout: int = _REQUEST_TIMEOUT
) -> subprocess.CompletedProcess:
    try:
        return subprocess.run(
            ["sf", *args],
            capture_output=True,
            text=True,
            input=input_text,
            timeout=timeout,
        )
    except FileNotFoundError as exc:
        raise ContextClientError(
            "The 'sf' CLI was not found on PATH. Install the Salesforce CLI and "
            "authenticate to your org (`sf org login web --alias <alias>`)."
        ) from exc
    except subprocess.TimeoutExpired as exc:
        raise ContextClientError(
            f"'sf {' '.join(args)}' timed out after {timeout}s."
        ) from exc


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
    ``connect/context-definitions`` or ``sobjects/ContextAttribute/<id>``); the
    fully versioned path is prepended automatically because ``sf api request
    rest`` 404s on a bare ``connect/...`` path.

    ``body`` (a dict/list) is JSON-serialized and piped on stdin via ``-b -``.
    When ``dry_run`` is set, **mutating** verbs (anything other than GET/HEAD)
    are not shelled out — the intended call is logged (``[dry-run] {METHOD}
    {path} {json}``, matching the CCI task's ``_make_request`` dry-run log) and
    ``{}`` is returned. **Reads (GET/HEAD) always execute**, even under dry-run,
    so the orchestrator can still resolve ids and fetch detail and thereby log
    the *real* mutation sequence (mirrors :func:`soql_query`, which never skips).

    Returns parsed JSON (``{}`` for an empty/204 response). Raises
    :class:`ContextClientError` on a non-zero CLI exit, with ``error_codes``
    populated from the Salesforce error payload.
    """
    log = logger or eprint
    method = method.upper()
    full_path = f"/services/data/v{api_version}/{path.lstrip('/')}"

    if dry_run and method not in ("GET", "HEAD"):
        body_repr = json.dumps(body) if body is not None else ""
        log(f"[dry-run] {method} {full_path} {body_repr}")
        return {}

    args = ["api", "request", "rest", full_path, "-X", method, "--target-org", target_org]
    input_text: Optional[str] = None
    if body is not None:
        args += ["-b", "-"]
        input_text = json.dumps(body)
    elif method not in ("GET", "HEAD"):
        # `sf api request rest` rejects a bodiless mutating verb (notably DELETE)
        # with "No 'mode' found in 'body' entry" — it wants a body stanza even
        # when the request has no payload. Piping an empty stdin body via `-b -`
        # satisfies the CLI (live-confirmed on v67.0: a bodiless DELETE fails,
        # the same DELETE with an empty `-b -` reaches the server).
        args += ["-b", "-"]
        input_text = ""

    if timeout is None:
        timeout = _REQUEST_TIMEOUT if method in ("GET", "HEAD") else _MUTATION_TIMEOUT

    result = _run_sf(args, input_text=input_text, timeout=timeout)
    stdout = (result.stdout or "").strip()
    if result.returncode != 0:
        error_codes = _extract_error_codes(stdout)
        detail = stdout or (result.stderr or "").strip()
        code_note = f" [{', '.join(error_codes)}]" if error_codes else ""
        raise ContextClientError(
            f"sf api request {method} '{path}' failed for org '{target_org}'"
            f"{code_note}:\n{detail}\n\n"
            f"Confirm the SF CLI alias is correct (this is the *sf* alias, e.g. "
            f"'rlm-base__beta', not the CCI alias 'beta') and that you are "
            f"authenticated (`sf org login web --alias {target_org}`).",
            error_codes=error_codes,
            body=stdout,
            returncode=result.returncode,
        )
    _answered_orgs.add(target_org)
    if not stdout:
        return {}
    try:
        return json.loads(stdout)
    except json.JSONDecodeError as exc:
        raise ContextClientError(
            f"Could not parse JSON from 'sf api request rest {method} {path}': {exc}\n"
            f"Raw output (truncated): {stdout[:400]}"
        ) from exc


def connect_get(path: str, target_org: str, api_version: str = DEFAULT_API_VERSION) -> Any:
    """GET a Salesforce REST/Connect resource via the sf CLI and return parsed JSON.

    Thin wrapper over :func:`connect_request` so reads and writes share one
    transport code path.
    """
    return connect_request(
        "GET", path, None, target_org=target_org, api_version=api_version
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
    """SObject REST request (``sobjects/{sobject}[/{id}]``).

    Used for three operations. The Connect PATCH cannot set
    ``MappedContextDefinition`` on ContextNodeMapping or ``IsTransient`` on
    ContextAttribute. Relationship-traversal hydration (ContextAttributeMapping +
    ContextAttrHydrationDetail) goes this way too, although the
    context-node-mappings PATCH can carry it (see ``_endpoints.py``).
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

    SOQL string literals escape ``\\``, ``'``, a newline and a carriage return with a
    backslash (scripts/soql_literal.py's rule). Callers still supply the surrounding quotes:
    ``f"WHERE Name='{soql_literal(name)}'"``. This guards plan-authored values
    (e.g. a ``contextAttribute`` name) from producing a malformed query — Context
    Service attribute API names are normally alphanumeric, but plan JSON is
    free-text and reaches these queries unvalidated.
    """
    text = str(value).replace("\\", "\\\\").replace("'", "\\'")
    return text.replace("\n", "\\n").replace("\r", "\\r")


def soql_query(
    soql: str, *, target_org: str, api_version: str = DEFAULT_API_VERSION, tooling: bool = False
) -> List[Dict[str, Any]]:
    """Run a SOQL query and return its records, from every page of the answer (always
    executes — reads are non-mutating, so this ignores dry-run, matching the CCI task's
    traversal-hydration idempotency check)."""
    records: List[Dict[str, Any]] = []
    path = f"{'tooling/' if tooling else ''}query?q={quote(soql)}"
    while path:
        resp = connect_request("GET", path, None, target_org=target_org, api_version=api_version)
        if is_refusal(resp):
            raise ContextClientError(f"GET {path} was refused: {resp}")
        if not isinstance(resp, dict):
            break
        records.extend(resp.get("records") or [])
        # The next page is named by its full path; connect_request adds the versioned prefix.
        path = str(resp.get("nextRecordsUrl") or "").partition(f"/v{api_version}/")[2]
    return records


def normalize_definition_list(response: Any) -> List[Dict[str, Any]]:
    """Return a list of definition dicts from a list-endpoint response.

    The Connect list endpoint may return a bare list or wrap the rows under one
    of several keys, so probe each. Shared by list_contexts.py and
    describe_context.py so both tools resolve the same set of definitions.
    """
    if isinstance(response, list):
        return [d for d in response if isinstance(d, dict)]
    if isinstance(response, dict):
        for key in ("contextDefinitionList", "contextDefinitions", "records"):
            value = response.get(key)
            if isinstance(value, list):
                return [d for d in value if isinstance(d, dict)]
    return []


def definition_developer_name(definition: Dict[str, Any]) -> Optional[str]:
    """Read a definition's developer name, tolerating camelCase or PascalCase."""
    if not isinstance(definition, dict):
        return None
    return definition.get("developerName") or definition.get("DeveloperName")


def listed_definitions(answer: Any) -> List[Dict[str, Any]]:
    """The definitions in an answer to the list request; raises when the org refused it."""
    if is_refusal(answer):
        raise ContextClientError(f"The org did not list its context definitions: {answer}")
    return normalize_definition_list(answer)


def listed_definition_id(answer: Any, name: str) -> Optional[str]:
    """The id that an answer to the list request gives for the definition ``name``.

    None when no row names it, and "" when one does without an id, which is not the same as "there is none".
    """
    ids = [row.get("contextDefinitionId") or row.get("id") or "" for row in listed_definitions(answer)
           if definition_developer_name(row) == name]
    return next((i for i in ids if i), "" if ids else None)


def no_id_text(name: str) -> str:
    return f"The org lists context definition {name} without an id"


def active_version(definition: Dict[str, Any]) -> Dict[str, Any]:
    """Return the *active* version block of a context-definition GET response.

    The platform enforces exactly one ContextDefinitionVersion per definition
    (MAX_LIMIT_EXCEEDED on second insert, live-verified v67.0), so
    ``contextDefinitionVersionList`` is always a 0-or-1-element list and
    ``versions[0]`` is equivalent to an isActive-preferring search. This helper
    exists for forward-compatibility; prefer the version whose ``isActive``
    flag is set, fall back to the first (only) entry when none is flagged.
    """
    if not isinstance(definition, dict):
        return {}
    versions = [
        v for v in (definition.get("contextDefinitionVersionList") or [])
        if isinstance(v, dict)
    ]
    if not versions:
        return {}
    for version in versions:
        if version.get("isActive") in (True, "true"):
            return version
    return versions[0]


def _child_nodes(node: Dict[str, Any]) -> List[Dict[str, Any]]:
    """A node's children, unwrapping the ``{"childNodes": {"contextNodes": [...]}}``
    wrapper (or a bare ``childNodes`` list). Single source of truth for the
    childNodes descent used by both node walkers below.
    """
    child_container = node.get("childNodes", {})
    return (
        child_container.get("contextNodes", [])
        if isinstance(child_container, dict)
        else (child_container or [])
    )


def iter_nodes(node_list: Optional[List[Dict[str, Any]]]):
    """Yield (node, depth) for a nested contextNodes tree (depth starts at 0).

    Handles both the ``{"contextNodes": [...]}`` wrapper shape and a bare list,
    matching the defensive parsing in tasks/rlm_context_service.py.
    """
    def _walk(nodes, depth):
        for node in nodes or []:
            if not isinstance(node, dict):
                continue
            yield node, depth
            yield from _walk(_child_nodes(node), depth + 1)

    yield from _walk(node_list, 0)


def iter_nodes_with_parent(node_list: Optional[List[Dict[str, Any]]]):
    """Yield ``(node, depth, parent_name)`` for a nested contextNodes tree.

    Same traversal as :func:`iter_nodes`, but carries the **enclosing node's
    name** so callers can reconstruct ancestry from the ``childNodes`` nesting.
    The v67 Context Node GET identifies a child's parent by ``childNodes``
    position (and ``parentNodeId``), **not** by a ``parentNodeName`` field on the
    child — so a normalizer that reads ``parentNodeName`` off the child sees
    ``None`` for every real child and would serialize it as a second root. Use
    this walker (parent from position) instead. ``parent_name`` is ``None`` for
    root nodes.
    """
    def _walk(nodes, depth, parent_name):
        for node in nodes or []:
            if not isinstance(node, dict):
                continue
            yield node, depth, parent_name
            yield from _walk(_child_nodes(node), depth + 1, node.get("name"))

    yield from _walk(node_list, 0, None)


def node_attributes(node: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Return a node's attribute list, tolerating list-or-wrapper shapes."""
    container = node.get("attributes", {})
    if isinstance(container, list):
        return container
    if isinstance(container, dict):
        return container.get("contextAttributes", []) or []
    return []


def attr_tag_list(attr: Dict[str, Any]) -> List[Dict[str, Any]]:
    """An attribute's tags, unwrapping the ``{"attributeTags": [...]}`` container.

    A Connect GET returns an attribute's tags either as a bare list or wrapped in
    a container dict; iterating the wrapper directly yields its keys (strings),
    which downstream tag handling silently drops. This is the single source of
    truth for that unwrap — ``_delete``, ``_mutate``, and ``_payload`` all defer
    here so a GET-shape change is fixed in one place. Note the node-vs-attribute
    key asymmetry: attributes unwrap under ``attributeTags`` (see
    :func:`node_tag_list` for nodes).
    """
    tags = attr.get("attributeTags") or attr.get("tags") or []
    if isinstance(tags, dict):
        tags = tags.get("attributeTags") or []
    return tags if isinstance(tags, list) else []


def node_tag_list(node: Dict[str, Any]) -> List[Dict[str, Any]]:
    """A node's tags, unwrapping the ``{"tags": [...]}`` container (rare).

    The node key is ``tags`` (attributes use ``attributeTags``); preserve that
    asymmetry — it is why this is a separate helper from :func:`attr_tag_list`.
    """
    tags = node.get("tags") or []
    if isinstance(tags, dict):
        tags = tags.get("tags") or []
    return tags if isinstance(tags, list) else []


def attr_tag_names(attr: Dict[str, Any]) -> set:
    """Set of tag ``name`` values on an attribute (via :func:`attr_tag_list`)."""
    return {t.get("name") for t in attr_tag_list(attr)
            if isinstance(t, dict) and t.get("name")}


def node_tag_names(node: Dict[str, Any]) -> set:
    """Set of tag ``name`` values on a node (via :func:`node_tag_list`)."""
    return {t.get("name") for t in node_tag_list(node)
            if isinstance(t, dict) and t.get("name")}


def guard_active(
    detail: Dict[str, Any], *, context_id: str, auto_deactivate: bool,
    is_active_fn: Callable[[Dict[str, Any]], bool],
    deactivate_fn: Callable[[str], None],
    fetch_detail_fn: Callable[[str], Dict[str, Any]],
    dry_run: bool, logger: Callable[..., None],
    refuse_message: str, exception_type: type,
    deactivate_message: Optional[str] = None,
) -> Dict[str, Any]:
    """Shared "refuse-or-deactivate on an active version" core.

    The platform blocks many edits and deletes of an existing artifact on an active
    context definition version. ``_delete``, ``_mutate``, and ``_apply`` each guard
    against that but differ in their **trigger** (unconditional / op-gated /
    flag-gated), **exception type** (``DeletePreflightError`` /
    ``MutatePreflightError`` / ``ContextClientError``), and how they reach
    deactivation. Each keeps its own thin wrapper (trigger + message +
    ``exception_type`` + bound callables); this holds only the common body so the
    three cannot drift:

      * already inactive -> return ``detail`` unchanged (no-op);
      * active and not ``auto_deactivate`` -> raise ``exception_type(refuse_message)``;
      * active and ``auto_deactivate`` -> log, ``deactivate_fn(context_id)``, then
        (unless ``dry_run``) refetch via ``fetch_detail_fn`` and return it.

    Under ``dry_run`` the deactivate PATCH was logged, not executed, so the live
    detail is still active — return ``detail`` rather than refetching (which would
    loop the guard). The caller must apply its own trigger gate *before* calling
    this (e.g. ``_mutate`` returns early when the op does not require inactive).
    """
    if not is_active_fn(detail):
        return detail
    if not auto_deactivate:
        raise exception_type(refuse_message)
    logger(deactivate_message
           or f"Definition {context_id} is active; deactivating first.")
    deactivate_fn(context_id)
    if dry_run:
        return detail
    return fetch_detail_fn(context_id)


def eprint(*args, **kwargs):
    """Print to stderr (so --json stdout stays clean)."""
    print(*args, file=sys.stderr, **kwargs)


# --------------------------------------------------------------------------- #
# Transport adapter (injectable)
# --------------------------------------------------------------------------- #

class CommandArgumentParser(argparse.ArgumentParser):
    """The parser of every command here: ``--help`` prints the whole description, and an option counts only when it is
    spelled out, so that ``--conf`` is not taken for ``--confirm``."""

    def __init__(self, **options):
        super().__init__(formatter_class=argparse.RawDescriptionHelpFormatter, allow_abbrev=False, **options)


class OneOrg(argparse.Action):
    """Refuse an org option given twice, of which argparse would keep the last without a word, and a blank one."""

    def __call__(self, parser, namespace, value, option_string=None):
        mark = f"_{self.dest}_given"
        if hasattr(namespace, mark):
            parser.error(f"{option_string} is given more than once; give it once")
        if not value.strip():
            parser.error(f"{option_string} is blank, as an unset shell variable gives; name an org")
        setattr(namespace, mark, True)
        setattr(namespace, self.dest, value)


INACTIVE_EFFECT = "deactivating the context makes them inactive, and activating it again does not bring them back"


def linked_transformations(answer: Any) -> List[Dict[str, Any]]:
    """The rows of a ``context-transformations`` answer; ContextClientError for an answer without the list.

    ``isSuccess`` does not tell: a definition without links answers false, with an empty list (measured, 264).
    """
    rows = answer.get("contextDefinitionTransformations") if isinstance(answer, dict) else None
    if not isinstance(rows, list):
        raise ContextClientError(f"the answer holds no list of links: {json.dumps(answer)[:500]}")
    return rows


def warn_linked_transformations(transport: Any, context_id: str, effect: str = INACTIVE_EFFECT) -> List[str]:
    """Name the DPE definitions linked to a context definition and what is about to happen to them.

    Call it before the write. When the org does not list them it raises, so that the caller stops: they would be lost
    without a word.
    """
    try:
        rows = linked_transformations(transport.request(
            "GET", f"/connect/context-definitions/{context_id}/context-transformations", dry_run=False))
    except ContextClientError as exc:
        raise ContextClientError(
            f"could not list the DPE definitions linked to {context_id}, so it was neither deactivated nor deleted: {exc}",
            error_codes=exc.error_codes, body=exc.body, returncode=exc.returncode) from exc
    names = [t.get("name") for t in rows]
    if names:
        eprint(f"WARNING: linked DPE definitions: {', '.join(names)}. {effect[0].upper()}{effect[1:]}.")
    return names


class Transport:
    """Binds the CLI transport to one org / api-version / dry-run setting.

    A thin OO wrapper over the ``connect_request`` / ``sobjects_request`` /
    ``soql_query`` module functions above — it exists as the injectable seam so
    the design-time orchestrator (``_apply.ContextApplier``) and the runtime
    lifecycle (``_runtime``) can be unit-tested with a fake (no org). Any object
    exposing ``request`` / ``sobject`` / ``soql`` with these signatures works.
    """

    def __init__(self, target_org: str, api_version: str = DEFAULT_API_VERSION,
                 dry_run: bool = False, logger: Callable[..., None] = None):
        self.target_org = target_org
        self.api_version = api_version
        self.dry_run = dry_run
        self.logger = logger or eprint
        self.wrote = False  # a write was sent, whatever came of it

    def _before(self, method: str, dry_run: Optional[bool]) -> bool:
        """Whether this call is a dry run; notes a write before it is sent.

        A run whose first call is a write reads first. A failure of that read that ``exit_code`` classes as 2 (a
        missing sign-in, or a failure with no body) stops the run there, where it is certain that nothing was written.
        Any other failure of that read does not stop the write. A ``dry_run`` given with the call marks a read, also
        when it is a POST.
        """
        dry = self.dry_run if dry_run is None else dry_run
        if dry_run is None and not dry and method.upper() not in ("GET", "HEAD"):
            if self.target_org not in _answered_orgs:
                try:
                    connect_get("", self.target_org, self.api_version)
                except ContextClientError as exc:
                    if exit_code(exc) == 2:
                        raise
            self.wrote = True
        return dry

    def request(self, method: str, path: str, body: Any = None,
                *, dry_run: Optional[bool] = None) -> Any:
        # ``dry_run`` overrides the transport's bound flag for this one call — the
        # runtime path uses it to force read-shaped POSTs (query-record,
        # query-tags) to execute even under a dry-run session (see _runtime.py /
        # the dry-run contract). ``None`` (the design-time default) inherits.
        dry = self._before(method, dry_run)
        return connect_request(
            method, path, body,
            target_org=self.target_org, api_version=self.api_version,
            dry_run=dry, logger=self.logger,
        )

    def sobject(self, method: str, sobject: str, record_id: Optional[str] = None,
                body: Any = None, *, dry_run: Optional[bool] = None) -> Any:
        dry = self._before(method, dry_run)
        return sobjects_request(
            method, sobject, record_id, body,
            target_org=self.target_org, api_version=self.api_version,
            dry_run=dry, logger=self.logger,
        )

    def soql(self, query: str, tooling: bool = False) -> List[Dict[str, Any]]:
        # Reads always execute (non-mutating), even under dry_run.
        return soql_query(
            query, target_org=self.target_org, api_version=self.api_version, tooling=tooling
        )
