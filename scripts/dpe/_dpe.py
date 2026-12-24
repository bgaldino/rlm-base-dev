#!/usr/bin/env python3
"""Shared helpers for the Data Processing Engine (DPE) scripts.

Auth is delegated to the ``sf`` CLI: ``--target-org`` is always an SF CLI alias or
username, never a CCI alias, and no access token is ever passed or printed.
"""

import json
import re
import subprocess
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any, Dict, List, Optional

DEFAULT_API_VERSION = "68.0"
META_NS = "{http://soap.sforce.com/2006/04/metadata}"
# BatchJob / BatchJobPart Status values that end a run (sforce-api-objects-batchjob).
TERMINAL_STATUSES = {"Completed", "CompletedWithFailures", "Failed", "Canceled"}
_NAME_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_]*$")


class DpeError(RuntimeError):
    """A failed ``sf`` call or an unusable response."""


def check_name(name: str) -> str:
    """Definition names are interpolated into SOQL and paths, so allow identifiers only."""
    if not _NAME_RE.match(name or ""):
        raise DpeError(f"'{name}' is not a valid definition API name (letters, digits, underscores).")
    return name


def _failure_summary(envelope) -> str:
    """One line per failed deploy component ("Name: problem"), so the cause is not cut off."""
    result = envelope.get("result") if isinstance(envelope, dict) else None
    details = result.get("details") or {} if isinstance(result, dict) else {}
    fails = details.get("componentFailures") or []
    if isinstance(fails, dict):
        fails = [fails]
    return "; ".join(f"{f.get('fullName', '?')}: {f.get('problem', '?')}" for f in fails)


def run_sf(args: List[str], *, input_text: Optional[str] = None, timeout: int = 180) -> Dict[str, Any]:
    """Run ``sf <args> --json`` and return the parsed envelope's ``result``."""
    try:
        proc = subprocess.run(["sf", *args, "--json"], capture_output=True, text=True,
                              input=input_text, timeout=timeout)
    except FileNotFoundError as exc:
        raise DpeError("The 'sf' CLI was not found on PATH.") from exc
    except subprocess.TimeoutExpired as exc:
        raise DpeError(f"'sf {' '.join(args[:3])}' timed out after {timeout}s.") from exc
    try:
        envelope = json.loads(proc.stdout or "{}")
    except ValueError:
        envelope = {}
    if proc.returncode != 0:
        detail = _failure_summary(envelope) or envelope.get("message") or _error_text(None, proc)
        raise DpeError(f"sf {' '.join(args[:3])} failed: {detail[:600]}")
    return envelope.get("result", envelope)


def soql(query: str, target_org: str, *, tooling: bool = False) -> List[Dict[str, Any]]:
    args = ["data", "query", "-q", query, "--target-org", target_org]
    if tooling:
        args.append("--use-tooling-api")
    return run_sf(args).get("records", [])


def rest(method: str, path: str, target_org: str, body: Any = None,
         api_version: str = DEFAULT_API_VERSION, timeout: int = 180) -> Any:
    """REST call through ``sf api request rest`` without ``--json``.

    With ``--json`` the CLI wraps the reply in ``{statusCode, headers, body}``; without it, stdout
    is the response body, and on a 4xx/5xx the exit is non-zero with the Salesforce error array
    ``[{errorCode, message}]`` on stdout. [Measured: 2026-12-17, sf 2.160, API 68]
    """
    full = f"/services/data/v{api_version}/{path.lstrip('/')}"
    args = ["api", "request", "rest", full, "-X", method, "--target-org", target_org]
    text = None
    if body is not None:
        args += ["-b", "-"]
        text = json.dumps(body)
    try:
        proc = subprocess.run(["sf", *args], capture_output=True, text=True, input=text, timeout=timeout)
    except FileNotFoundError as exc:
        raise DpeError("The 'sf' CLI was not found on PATH.") from exc
    except subprocess.TimeoutExpired as exc:
        raise DpeError(f"{method} {path} timed out after {timeout}s.") from exc
    try:
        data = json.loads(proc.stdout) if proc.stdout.strip() else {}
    except ValueError:
        data = None
    if proc.returncode != 0:
        raise DpeError(f"{method} {path} failed: {_error_text(data, proc)}")
    if data is None:
        raise DpeError(f"{method} {path}: response was not JSON: {proc.stdout[:300]}")
    return data


def _error_text(data: Any, proc: "subprocess.CompletedProcess") -> str:
    """The Salesforce error message(s), else stderr without the CLI's update-nag lines."""
    msgs = []
    for d in data if isinstance(data, list) else []:
        if not isinstance(d, dict):
            continue
        if d.get("errorCode"):  # REST error array
            msgs.append(f"{d['errorCode']}: {d.get('message')}")
        for e in d.get("errors") or []:  # invocable-action result
            msgs.append(f"{e.get('statusCode')}: {e.get('message')}")
    if msgs:
        return "; ".join(msgs)[:600]
    lines = [ln for ln in (proc.stderr or "").splitlines() if "update available" not in ln and ln.strip()]
    return (" ".join(lines) or proc.stdout.strip() or "no detail")[:600]


def retrieve_definition(name: str, target_org: str, out_dir: Path) -> Optional[Path]:
    """Retrieve one definition; the path of its ``.batchCalcJobDefinition`` file, or None.

    A missing component is not a failure: sf exits 0 and writes only package.xml.
    """
    check_name(name)
    run_sf(["project", "retrieve", "start", "--metadata", f"BatchCalcJobDefinition:{name}",
            "--target-metadata-dir", str(out_dir), "--unzip", "--wait", "10",
            "--target-org", target_org], timeout=600)
    found = list(Path(out_dir).rglob(f"{name}.batchCalcJobDefinition"))
    return found[0] if found else None


def _text(el: ET.Element, tag: str) -> str:
    child = el.find(META_NS + tag)
    return (child.text or "").strip() if child is not None else ""


def summarize_definition(xml_text: str) -> Dict[str, Any]:
    """Nodes and wiring of a definition, from its Metadata API XML.

    Returns ``{status, processType, nodes: [{kind, name, label, sources, detail}]}``.
    ``sources`` is every node name a node reads, so the list is the dataflow graph.
    """
    root = ET.fromstring(xml_text)
    out: Dict[str, Any] = {"status": _text(root, "status"), "processType": _text(root, "processType"),
                           "nodes": []}
    kinds = ("datasources", "filters", "joins", "appends", "aggregates", "transforms", "writebacks")
    for kind in kinds:
        for el in root.findall(META_NS + kind):
            sources = [t.text.strip() for tag in ("sourceName", "primarySourceName", "secondarySourceName",
                                                  "sources") for t in el.findall(META_NS + tag) if t.text]
            detail = ""
            if kind == "datasources":
                detail = f"{_text(el, 'type')} {_text(el, 'sourceName')}"
                sources = []
            elif kind == "aggregates":
                detail = "group by " + ", ".join(g.text for g in el.findall(META_NS + "groupBy")) \
                    if el.findall(META_NS + "groupBy") else "no group by"
                funcs = [f"{_text(f, 'aggregateFunction')}({_text(f, 'sourceFieldName')})->{_text(f, 'alias')}"
                         for f in el.findall(META_NS + "fields")]
                detail += "; " + ", ".join(funcs)
            elif kind == "writebacks":
                detail = f"{_text(el, 'storageType')} {_text(el, 'operationType')} {_text(el, 'targetObjectName')}"
            elif kind == "joins":
                detail = _text(el, "joinType")
            out["nodes"].append({"kind": kind[:-1] if kind.endswith("s") else kind, "name": _text(el, "name"),
                                 "label": _text(el, "label"), "sources": sources, "detail": detail.strip()})
    return out


def poll_batch_job(job_id: str, target_org: str, *, timeout_s: int = 300, interval_s: float = 5.0,
                   sleep=None, now=None) -> Dict[str, Any]:
    """Poll BatchJob until a terminal Status; raises DpeError on timeout."""
    import time
    sleep = sleep or time.sleep
    now = now or time.monotonic
    if not re.match(r"^[A-Za-z0-9]{15,18}$", job_id or ""):
        raise DpeError(f"'{job_id}' is not a BatchJob Id.")
    deadline = now() + timeout_s
    while True:
        rows = soql("SELECT Id, Status, ErrorDescription, TotalInputRecordCount, TotalProcessedRecordCount, "
                    f"StartTime, EndTime FROM BatchJob WHERE Id = '{job_id}'", target_org)
        if rows and rows[0].get("Status") in TERMINAL_STATUSES:
            return rows[0]
        if now() >= deadline:
            raise DpeError(f"BatchJob {job_id} not terminal after {timeout_s}s "
                           f"(last Status: {rows[0].get('Status') if rows else 'no row'}).")
        sleep(interval_s)


def failed_parts(job_id: str, target_org: str) -> List[Dict[str, Any]]:
    return soql("SELECT Id, Status, ErrorDescription, FailedRecordCount FROM BatchJobPart "
                f"WHERE BatchJobId = '{job_id}' AND Status IN ('Failed','CompletedWithFailures')", target_org)


def scratch_dir() -> Path:
    return Path(tempfile.mkdtemp(prefix="dpe_"))


def action_inputs(name: str, target_org: str) -> List[Dict[str, Any]]:
    """The run-time input variables of an active definition (GET on its invocable action)."""
    resp = rest("GET", f"actions/custom/dataProcessingEngineAction/{check_name(name)}", target_org)
    return [{"name": i.get("name"), "type": i.get("type"), "required": i.get("required")}
            for i in resp.get("inputs") or []]
