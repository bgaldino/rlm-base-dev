"""What the DPE commands share: the calls to the org, the definition's XML, and the org option.

The ``sf`` CLI holds the credentials; no token passes through here. ``sf_rest`` is the repository's REST helper,
of which this skill holds a generated copy in ``_shared/``.
"""

import argparse
import json
import re
import time
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any, Dict, List, Optional

import sf_rest

SUFFIX = ".batchCalcJobDefinition"
META_NS = "{http://soap.sforce.com/2006/04/metadata}"
# BatchJob and BatchJobPart Status values that end a run (dev guide: sforce-api-objects-batchjob).
TERMINAL_STATUSES = {"Completed", "CompletedWithFailures", "Failed", "Canceled"}
ACTION = "actions/custom/dataProcessingEngineAction"
_NAME_RE = re.compile(r"[A-Za-z][A-Za-z0-9_]*")
_JOB_ID_RE = re.compile(r"[A-Za-z0-9]{15}(?:[A-Za-z0-9]{3})?")


class DpeError(sf_rest.SfRestError):
    """A failed call or an unusable answer."""


class OneOrg(argparse.Action):
    """Refuse a second org, of which argparse would keep the last without a word, and a blank one."""

    def __call__(self, parser, namespace, value, option_string=None):
        mark = f"_{self.dest}_given"
        if hasattr(namespace, mark):
            parser.error("--target-org is given more than once; give it once")
        if not value.strip():
            parser.error("--target-org is blank, as an unset shell variable gives; name an org")
        setattr(namespace, mark, True)
        setattr(namespace, self.dest, value)


def exit_code(exc: Exception) -> int:
    """2 when there is no ``sf``, or no connection or sign-in to the org, else 1.

    Every command calls the org over REST first. ``sf`` prints whatever the org answers, so a REST call that failed
    without an answer never got through.
    """
    if not isinstance(exc, DpeError):
        return 1
    if isinstance(exc.__cause__, FileNotFoundError) or sf_rest._AUTH_CODES.intersection(exc.error_codes):
        return 2
    return 2 if exc.returncode and not exc.body else 1


def check_name(name: str) -> str:
    """Definition names go into SOQL and paths, so only an API name passes."""
    if not _NAME_RE.fullmatch(name or ""):
        raise DpeError(f"'{name}' is not a definition API name (letters, digits, underscores).")
    return name


def rest(method: str, path: str, target_org: str, body: Any = None) -> Any:
    return sf_rest.request(method, path, body, target_org=target_org, error=DpeError)


def soql(query: str, target_org: str) -> List[Dict[str, Any]]:
    return sf_rest.Transport(target_org, error=DpeError).soql(query)


def run_sf(args: List[str], *, timeout: int = 900) -> Dict[str, Any]:
    """Run ``sf <args> --json``; its ``result``. A failed deploy is reported by component and cause."""
    proc = sf_rest.run_sf([*args, "--json"], timeout=timeout, error=DpeError)
    try:
        envelope = json.loads(proc.stdout or "{}")
    except ValueError:
        envelope = {}
    if proc.returncode != 0:
        detail = failure_summary(envelope) or envelope.get("message") or (proc.stderr or proc.stdout or "no detail").strip()
        # The body is set so that exit_code reads this as an answer, not as an org that was not reached.
        raise DpeError(f"sf {' '.join(args[:3])} failed: {detail[:800]}", body=detail, returncode=proc.returncode)
    return envelope.get("result", envelope)


def failure_summary(envelope: Any) -> str:
    """``Name: problem`` for every component that a deploy refused."""
    result = envelope.get("result") if isinstance(envelope, dict) else None
    details = (result.get("details") or {}) if isinstance(result, dict) else {}
    failures = details.get("componentFailures") or []
    if isinstance(failures, dict):
        failures = [failures]
    return "; ".join(f"{f.get('fullName', '?')}: {f.get('problem', '?')}" for f in failures)


def live_state(name: str, target_org: str) -> Optional[bool]:
    """None when the org has no such definition, else whether it is active."""
    rows = soql(f"SELECT Name, IsActive FROM BatchCalcJobDefinitionView WHERE Name = '{check_name(name)}'", target_org)
    return bool(rows[0].get("IsActive")) if rows else None


def retrieve_definition(name: str, target_org: str, out_dir: Path) -> Optional[str]:
    """The definition's XML, or None. For a missing one ``sf`` exits 0 and writes only ``package.xml``."""
    run_sf(["project", "retrieve", "start", "--metadata", f"BatchCalcJobDefinition:{check_name(name)}",
            "--target-metadata-dir", str(out_dir), "--unzip", "--wait", "10", "--target-org", target_org])
    found = sorted(Path(out_dir).rglob(f"{name}{SUFFIX}"))
    return found[0].read_text(encoding="utf-8") if found else None


def _texts(el: ET.Element, *tags: str) -> List[str]:
    return [(c.text or "").strip() for tag in tags for c in el.findall(META_NS + tag)]


def _text(el: ET.Element, tag: str) -> str:
    return next(iter(_texts(el, tag)), "")


def _functions(el: ET.Element, tag: str = "fields") -> str:
    return ", ".join(f"{_text(f, 'aggregateFunction')}({_text(f, 'sourceFieldName') or _text(f, 'fieldName')})"
                     f"->{_text(f, 'alias') or _text(f, 'aggregationResultLabel')}" for f in el.findall(META_NS + tag))


def _detail(kind: str, el: ET.Element) -> str:
    if kind == "datasource":
        return " ".join(filter(None, (_text(el, "type"), _text(el, "subtype"), _text(el, "sourceName"))))
    if kind == "filter":
        rows = [f"{_text(c, 'sequence')}: {_text(c, 'sourceFieldName')} {_text(c, 'operator')} "
                f"{_text(c, 'inputVariable') or _text(c, 'value')}".rstrip() for c in el.findall(META_NS + "criteria")]
        return "; ".join(filter(None, (_text(el, "filterCondition"), *rows, _text(el, "filterParameterName"))))
    if kind == "join":
        keys = [f"{_text(k, 'primarySourceFieldName')}={_text(k, 'secondarySourceFieldName')}"
                for k in el.findall(META_NS + "joinKeys")]
        return f"{_text(el, 'type')} on {', '.join(keys)}"
    if kind == "aggregate":
        return f"group by {', '.join(_texts(el, 'groupBy')) or 'nothing'}; {_functions(el)}"
    if kind == "transform":
        formulas = [f"{_text(f, 'alias')} = {_text(f, 'expression')}" for f in el.findall(META_NS + "expressionFields")]
        dropped = [f"drops {_text(f, 'sourceFieldName')}" for f in el.findall(META_NS + "droppedFields")]
        return "; ".join([_text(el, "transformationType") or _text(el, "transformType"), *formulas, *dropped])
    if kind == "hierarchyPath":
        return f"{_text(el, 'hierarchyFieldName')} from {_text(el, 'selfFieldName')} up {_text(el, 'parentFieldName')}"
    if kind == "forecast":
        return f"{_text(el, 'forecastPeriodCount')} {_text(el, 'forecastPeriodType')} on {_text(el, 'dateFieldName')}; " \
               f"{_functions(el, 'aggregationFields')}"
    if kind == "customNode":
        return f"{_text(el, 'extensionNamespace')}.{_text(el, 'extensionName')}"
    if kind == "writeback":
        shape = " ".join(filter(None, (_text(el, "jsonStructureType"), *(f"group by {g}" for g in _texts(el, "groupBy")))))
        storage = _text(el, "storageType")
        storage = "Json" if storage.lower() == "json" else storage  # the org takes JSON and gives back Json
        fields = ", ".join(f"{_text(f, 'sourceFieldName')} -> {_text(f, 'targetFieldName')}" for f in el.findall(META_NS + "fields"))
        key = _text(el, "externalIdFieldName")
        return " ".join(filter(None, (storage, _text(el, "operationType"), _text(el, "targetObjectName"), shape,
                                      key and f"by {key}", fields and f"({fields})")))
    if kind == "compositeWriteback":
        return "; ".join(f"{_text(r, 'parentWritebackObjectName')}.{_text(r, 'parentWritebackObjectField')} -> "
                         f"{_text(r, 'childWritebackObjectName')}.{_text(r, 'childWritebackObjectField')}"
                         for r in el.findall(META_NS + "writebackObjectRelationships"))
    return ""


# The element of each node kind, in the order in which data flows through a definition.
NODE_ELEMENTS = {"datasources": "datasource", "filters": "filter", "joins": "join", "appends": "append",
                 "transforms": "transform", "aggregates": "aggregate", "hierarchyPaths": "hierarchyPath",
                 "forecasts": "forecast", "customNodes": "customNode", "writebacks": "writeback",
                 "atomicWritebacks": "compositeWriteback"}


def summarize_definition(xml_text: str) -> Dict[str, Any]:
    """Every node with the nodes it reads: ``{status, processType, runMode, platform, nodes: [...]}``."""
    root = ET.fromstring(xml_text)
    if root.tag != META_NS + "BatchCalcJobDefinition":
        raise DpeError("Not a BatchCalcJobDefinition document.")
    nodes = []
    for element, kind in NODE_ELEMENTS.items():
        for el in root.findall(META_NS + element):
            if kind == "datasource":
                sources = _texts(el, "parentDataSource")
            elif kind == "compositeWriteback":
                pairs = el.findall(META_NS + "writebackObjectRelationships")
                sources = list(dict.fromkeys(n for p in pairs for n in _texts(p, "parentWritebackObjectName",
                                                                             "childWritebackObjectName")))
            else:
                sources = _texts(el, "sourceName", "primarySourceName", "secondarySourceName", "sources")
            nodes.append({"kind": kind, "name": _text(el, "name"), "label": _text(el, "label"),
                          "sources": sources, "detail": _detail(kind, el)})
    return {"status": _text(root, "status"), "processType": _text(root, "processType"),
            "runMode": _text(root, "definitionRunMode"), "platform": _text(root, "executionPlatformType"), "nodes": nodes}


def _same_text(a: ET.Element, b: ET.Element) -> bool:
    x, y = (" ".join((e.text or "").split()) for e in (a, b))
    return x == y or (a.tag == META_NS + "storageType" and x.lower() == y.lower())


def _covers(stored: ET.Element, wanted: ET.Element) -> bool:
    """True when ``stored`` has all that ``wanted`` says; the org may add its defaults."""
    if not len(wanted):
        return not len(stored) and _same_text(stored, wanted)
    left = list(stored)
    for child in wanted:
        hit = next((s for s in left if s.tag == child.tag and _covers(s, child)), None)
        if hit is None:
            return False
        left.remove(hit)
    return True


def differences(wanted_xml: str, stored_xml: str) -> List[str]:
    """What the file says and the org does not: node names, or header elements. Also nodes only the org has."""
    wanted, stored = ET.fromstring(wanted_xml), ET.fromstring(stored_xml)
    out, left = [], list(stored)
    for child in wanted:
        hit = next((s for s in left if s.tag == child.tag and _covers(s, child)), None)
        if hit is None:
            out.append(_text(child, "name") or child.tag.replace(META_NS, ""))
        else:
            left.remove(hit)
    nodes = {META_NS + e for e in NODE_ELEMENTS}
    return list(dict.fromkeys(out + [_text(s, "name") for s in left if s.tag in nodes]))


def poll_batch_job(job_id: str, target_org: str, *, timeout_s: int = 300, interval_s: float = 5.0,
                   sleep=time.sleep, now=time.monotonic) -> Dict[str, Any]:
    """The BatchJob row once its Status is terminal; DpeError after ``timeout_s``."""
    if not _JOB_ID_RE.fullmatch(job_id or ""):
        raise DpeError(f"'{job_id}' is not a BatchJob Id.")
    deadline = now() + timeout_s
    while True:
        rows = soql("SELECT Id, Status, ErrorDescription, TotalInputRecordCount, TotalProcessedRecordCount "
                    f"FROM BatchJob WHERE Id = '{job_id}'", target_org)
        status = rows[0].get("Status") if rows else "no row"
        if status in TERMINAL_STATUSES:
            return rows[0]
        if now() >= deadline:
            raise DpeError(f"BatchJob {job_id} did not end within {timeout_s}s (last Status: {status}). It may still run.")
        sleep(interval_s)


def failed_parts(job_id: str, target_org: str) -> List[Dict[str, Any]]:
    return soql("SELECT Id, Status, ErrorDescription FROM BatchJobPart "
                f"WHERE BatchJobId = '{job_id}' AND Status IN ('Failed', 'CompletedWithFailures')", target_org)
