"""Org I/O: deploy a stamp, query the records, read back, compare. ``sf`` CLI only.

Every call names the org with ``--target-org <username>``; no access token is ever used.
"""
import json
import shlex
import shutil
import tempfile
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple, Union

from . import record
from .collect import run_cmd, sf_json
from .model import (BuildStamp, BuildStampError, V1_FIELDS, V2_FIELDS)

DEPLOY_TIMEOUT_SECONDS = 300
# Slightly below the subprocess timeout so sf can return its JSON before being killed.
DEPLOY_WAIT_MINUTES = max(1, (DEPLOY_TIMEOUT_SECONDS - 30) // 60)  # 4
TYPE_API_NAME = "RLM_Build_Info__mdt"

MATCH, MISMATCH, UNVERIFIED = "match", "mismatch", "unverified"


def extract_deploy_error(output: Dict[str, Any]) -> str:
    """A meaningful message from sf deploy JSON (top-level message, component failures, ...)."""
    top_msg = output.get("message")
    if top_msg:
        return top_msg
    result = output.get("result") or {}
    failures = (result.get("details") or {}).get("componentFailures")
    if failures:
        if isinstance(failures, dict):
            failures = [failures]
        lines = []
        for f in failures[:5]:
            problem = f.get("problem", "unknown")
            comp = f.get("fullName") or f.get("fileName") or "unknown"
            lines.append(f"  {comp}: {problem}")
        return "Component failures:\n" + "\n".join(lines)
    for key in ("errorMessage", "message"):
        if result.get(key):
            return result[key]
    return f"Unknown error. Full response:\n{json.dumps(output, indent=2)[:1000]}"


def deploy(temp_dir: str, target_org: str, runner=None) -> None:
    """``sf project deploy start`` from inside ``temp_dir`` (a relative --source-dir avoids the CLI's path checks)."""
    command = ["sf", "project", "deploy", "start", "--source-dir", "force-app",
               "--target-org", target_org, "--ignore-conflicts",
               "--wait", str(DEPLOY_WAIT_MINUTES), "--json"]
    result = run_cmd(command, runner, timeout=DEPLOY_TIMEOUT_SECONDS, cwd=temp_dir)
    try:
        output = json.loads(result.stdout)
    except (ValueError, TypeError):
        raise BuildStampError(
            f"Deploy returned invalid JSON.\nExit code: {result.returncode}\n"
            f"Stdout: {(result.stdout or '')[:500]}\nStderr: {(result.stderr or '')[:500]}"
        )
    if not isinstance(output, dict):
        raise BuildStampError(f"Deploy returned an unexpected JSON value ({type(output).__name__})")
    result_obj = output.get("result")
    succeeded = result_obj.get("success") if isinstance(result_obj, dict) else None
    if succeeded is False:
        raise BuildStampError(f"Deploy failed: {extract_deploy_error(output)}")
    if succeeded is None and output.get("status", result.returncode) != 0:
        raise BuildStampError(f"Deploy failed: {extract_deploy_error(output)}")


def _existing_fields(target_org: str, runner) -> List[str]:
    described = sf_json(["sobject", "describe", "--sobject", TYPE_API_NAME, "--target-org", target_org],
                        runner).get("result")
    fields = described.get("fields") if isinstance(described, dict) else None
    if not isinstance(fields, list):
        raise BuildStampError("the describe response has no fields list")
    return [f.get("name") for f in fields if isinstance(f, dict)]


def query_rows(target_org: str, runner=None) -> List[Dict[str, Any]]:
    """Every ``RLM_Build_Info__mdt`` row, selecting only the fields this org has (v1, v2 or both)."""
    have = set(_existing_fields(target_org, runner))
    wanted = ["DeveloperName", "MasterLabel"]
    for f in list(V2_FIELDS) + list(V1_FIELDS):
        if f in have and f not in wanted:
            wanted.append(f)
    soql = f"SELECT {', '.join(wanted)} FROM {TYPE_API_NAME}"
    out = sf_json(["data", "query", "--query", soql, "--target-org", target_org], runner)
    result = out.get("result")
    rows = result.get("records") if isinstance(result, dict) else None
    if not isinstance(rows, list):
        raise BuildStampError("the query response has no records list")
    return [{k: v for k, v in r.items() if k != "attributes"} for r in rows if isinstance(r, dict)]


def current_org_id(target_org: str, runner=None) -> Optional[str]:
    try:
        rows = (sf_json(["data", "query", "--query", "SELECT Id FROM Organization",
                         "--target-org", target_org], runner).get("result") or {}).get("records") or []
        return rows[0].get("Id") if rows else None
    except BuildStampError:
        return None


def read_stamps(target_org: str, record_name: str = record.LATEST, runner=None,
                check_org: bool = True) -> List[BuildStamp]:
    """Stamps from the org, newest first. ``record_name``: ``Latest`` (default), ``all`` or a record name.

    Raises ``BuildStampError`` if the query fails or the named record does not exist.
    """
    rows = query_rows(target_org, runner)
    try:
        stamps = [BuildStamp.from_record(r) for r in rows]
    except BuildStampError:
        raise
    except Exception as exc:  # noqa: BLE001 - a malformed record is an error to report, not a traceback
        raise BuildStampError(f"a stored record could not be parsed: {type(exc).__name__}: {exc}")
    if record_name != "all":
        stamps = [s for s in stamps if s.record_name == record_name]
        if not stamps:
            raise BuildStampError(f"no RLM_Build_Info__mdt record named {record_name!r} in the org")
    stamps.sort(key=lambda s: (s.stamped_at or "", s.record_name), reverse=True)
    if check_org:
        here = current_org_id(target_org, runner)
        for s in stamps:
            if here and s.original_org_id and s.original_org_id != here:
                s.notes.append(f"snapshot/copy of build {s.original_org_id}")
    return stamps


def _coerce(value: Union[BuildStamp, Dict[str, Any], None]) -> Optional[BuildStamp]:
    if value is None or isinstance(value, BuildStamp):
        return value
    stamp = BuildStamp.from_payload(value)
    notes = value.get("notes")
    if isinstance(notes, list):
        stamp.notes = [str(n) for n in notes]
    return stamp


def compare_detail(intended: Union[BuildStamp, Dict[str, Any], None],
                   stored: Union[BuildStamp, Dict[str, Any], None]) -> Tuple[str, List[str]]:
    """Deterministic read-back verdict and the differences behind it.

    Both sides may be a ``BuildStamp`` or a payload dict. Compared: schema version, commit,
    stamped_at, started_at, flow, branch, org shape, org release, original and dev hub org Ids,
    dirty, and that the stored payload parsed as JSON. This compares two stamps; ``compare_row`` is the
    read-back of a stored row, checking its scalar fields and its payload separately. ``unverified`` when either side is missing or the intended side has
    no commit/stamped_at to compare; a stored record with an empty commit is a ``mismatch``.
    """
    want, got = _coerce(intended), _coerce(stored)
    if want is None or got is None or not want.commit or not want.stamped_at:
        return UNVERIFIED, ["nothing to compare"]
    pairs = [
        ("schema_version", want.schema_version, got.schema_version),
        ("commit", want.commit, got.commit),
        ("stamped_at", want.stamped_at, got.stamped_at),
        ("flow", want.flow, got.flow),
        ("branch", want.branch, got.branch),
        ("dirty", want.dirty, got.dirty),
        ("started_at", want.started_at or None, got.started_at or None),
        ("org_shape", want.org_shape or None, got.org_shape or None),
        ("org_release", want.org_release or None, got.org_release or None),
        ("original_org_id", want.original_org_id or None, got.original_org_id or None),
        ("dev_hub_org_id", want.dev_hub_org_id or None, got.dev_hub_org_id or None),
        ("payload_is_json", True, not any("not valid JSON" in n for n in got.notes)),
    ]
    diffs = [f"{n}: intended {a!r}, stored {b!r}" for n, a, b in pairs if a != b]
    return (MISMATCH if diffs else MATCH), diffs


def compare(intended, stored) -> str:
    """``match`` | ``mismatch`` | ``unverified`` (see ``compare_detail``)."""
    return compare_detail(intended, stored)[0]


def _scalar_diffs(want: BuildStamp, row: Dict[str, Any]) -> List[str]:
    """Differences between what was sent and the stored scalar fields (Text values cut to 255)."""
    from .model import TEXT_MAX, as_bool, cut_text, normalize_datetime

    def cut(v):
        return None if v in (None, "") else cut_text(v, TEXT_MAX)

    def txt(v):
        return None if v in (None, "") else str(v)

    pairs = [
        ("RLM_Commit__c", cut(want.commit), txt(row.get("RLM_Commit__c"))),
        ("RLM_Branch__c", cut(want.branch), txt(row.get("RLM_Branch__c"))),
        ("RLM_CCIFlow__c", cut(want.flow), txt(row.get("RLM_CCIFlow__c"))),
        ("RLM_OrgShape__c", cut(want.org_shape), txt(row.get("RLM_OrgShape__c"))),
        ("RLM_OrgRelease__c", cut(want.org_release), txt(row.get("RLM_OrgRelease__c"))),
        ("RLM_OriginalOrgId__c", cut(want.original_org_id), txt(row.get("RLM_OriginalOrgId__c"))),
        ("RLM_DevHubOrgId__c", cut(want.dev_hub_org_id), txt(row.get("RLM_DevHubOrgId__c"))),
        ("RLM_DirtyTree__c", bool(want.dirty), as_bool(row.get("RLM_DirtyTree__c"))),
        ("RLM_StartedAt__c", want.started_at or None, normalize_datetime(row.get("RLM_StartedAt__c")) or None),
        ("RLM_StampedAt__c", want.stamped_at or None, normalize_datetime(row.get("RLM_StampedAt__c")) or None),
        ("RLM_SchemaVersion__c", want.schema_version, _int_or_none(row.get("RLM_SchemaVersion__c"))),
    ]
    return [f"{n}: intended {a!r}, stored {b!r}" for n, a, b in pairs if a != b]


def _int_or_none(value: Any) -> Optional[int]:
    try:
        return int(float(value))
    except (TypeError, ValueError):
        return None


def compare_row(want: BuildStamp, row: Dict[str, Any]) -> Tuple[str, List[str]]:
    """Verdict for one stored row: the scalars and the payload are each compared with ``want``.

    Neither may fill in for the other, so a scalar field that was not stored, or a payload that
    is missing or unparseable, is a mismatch.
    """
    if not want.commit or not want.stamped_at:
        return UNVERIFIED, ["nothing to compare"]
    diffs = _scalar_diffs(want, row)
    raw = row.get("RLM_Payload__c")
    try:
        parsed = json.loads(raw) if raw else None
    except ValueError:
        parsed = None
    if not isinstance(parsed, dict):
        diffs.append("payload: missing or not a JSON object")
    else:
        _verdict_p, payload_diffs = compare_detail(want, parsed)
        diffs.extend(f"payload {d}" for d in payload_diffs)
    return (MISMATCH if diffs else MATCH), diffs


def read_back(stamp: BuildStamp, record_names: List[str], target_org: str,
              runner=None) -> Tuple[str, List[str]]:
    """Query the org and compare each written record with ``stamp``. Query failure is ``unverified``."""
    try:
        rows = {r.get("DeveloperName"): r for r in query_rows(target_org, runner)}
    except Exception as exc:  # noqa: BLE001 - an unreadable org leaves the write unverified, never a traceback
        return UNVERIFIED, [f"read-back query failed: {exc}"]
    verdicts, diffs = [], []
    for name in record_names:
        if name not in rows:
            verdicts.append(MISMATCH)
            diffs.append(f"{name}: record not found after deploy")
            continue
        try:
            verdict, d = compare_row(stamp, rows[name])
        except Exception as exc:  # noqa: BLE001
            verdict, d = UNVERIFIED, [f"could not compare: {type(exc).__name__}: {exc}"]
        verdicts.append(verdict)
        diffs.extend(f"{name}: {x}" for x in d)
    if MISMATCH in verdicts:
        return MISMATCH, diffs
    if UNVERIFIED in verdicts:
        return UNVERIFIED, diffs
    return MATCH, diffs


@dataclass
class WriteResult:
    stamp: BuildStamp
    payload: Dict[str, Any]
    records: Dict[str, str]            # record name -> XML as deployed
    record_names: List[str]
    verdict: str = UNVERIFIED          # match | mismatch | unverified
    diffs: List[str] = field(default_factory=list)
    deployed: bool = False


def plan_write(stamp: BuildStamp, latest: bool = True, record_name: Optional[str] = None) -> WriteResult:
    """Build the records without touching an org (``write --dry-run``)."""
    if record_name is not None:
        record.check_record_name(record_name)
    names = [record_name or record.history_name(stamp)]
    if latest and record.LATEST not in names:
        names.append(record.LATEST)
    records, payload = record.build_records(stamp, names)
    return WriteResult(stamp=stamp, payload=payload, records=records, record_names=names)


def write_stamp(stamp: BuildStamp, target_org: str, api_version: str, *, latest: bool = True,
                record_name: Optional[str] = None, do_read_back: bool = True,
                runner=None) -> WriteResult:
    """Deploy the history record (and ``Latest`` unless ``latest`` is False), then read back.

    One deploy carries both records. Raises ``BuildStampError`` when the deploy fails; a
    read-back that can't run returns verdict ``unverified`` instead.
    """
    result = plan_write(stamp, latest=latest, record_name=record_name)
    # History is append-only: a name already in the org is refused, never overwritten.
    history = result.record_names[0]
    try:
        existing = {r.get("DeveloperName") for r in query_rows(target_org, runner)}
    except Exception:  # noqa: BLE001 - no table yet (first stamp) or unreadable; the deploy decides
        existing = set()
    if history.lower() in {str(n).lower() for n in existing if n}:
        raise BuildStampError(
            f"history record {history!r} already exists in the org; history is append-only, so the "
            "write is refused (a stamp in the same second for the same commit, or a reused --record-name)"
        )
    temp_dir = tempfile.mkdtemp(prefix="rlm_stamp_")
    try:
        record.write_project(temp_dir, result.records, api_version)
        deploy(temp_dir, target_org, runner)
    finally:
        shutil.rmtree(temp_dir, ignore_errors=True)
    result.deployed = True
    if do_read_back:
        result.verdict, result.diffs = read_back(stamp, result.record_names, target_org, runner)
    return result
