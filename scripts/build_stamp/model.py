"""BuildStamp: the value written to, and read from, ``RLM_Build_Info__mdt`` (schema v2).

Pure data and parsing, no I/O. A stamp has a flat scalar part (the fields SOQL and Setup
show) and a JSON payload (everything else). ``to_payload()`` builds the payload,
``from_payload()`` inverts it, and ``from_record()`` parses a record row of either schema:
v2 (``RLM_SchemaVersion__c`` set) or the v1 shape written before schema versions existed.
"""
import json
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

SCHEMA_VERSION = 2
TEXT_MAX = 255

V2_FIELDS = (
    "RLM_SchemaVersion__c", "RLM_Commit__c", "RLM_Branch__c", "RLM_DirtyTree__c",
    "RLM_CCIFlow__c", "RLM_OrgShape__c", "RLM_OrgRelease__c", "RLM_OriginalOrgId__c",
    "RLM_DevHubOrgId__c", "RLM_StartedAt__c", "RLM_StampedAt__c", "RLM_Payload__c",
)
V1_FIELDS = (
    "RLM_Commit_Hash__c", "RLM_Full_Commit_Hash__c", "RLM_Branch__c", "RLM_Dirty_Tree__c",
    "RLM_Build_Timestamp__c", "RLM_CCI_Flow__c", "RLM_Org_Definition__c", "RLM_Feature_Flags__c",
)
# v1 fields that are not also v2 fields (RLM_Branch__c is shared).
V1_ONLY_FIELDS = tuple(f for f in V1_FIELDS if f not in V2_FIELDS)


class BuildStampError(Exception):
    """A stamp could not be collected, written or read."""


def utf16_len(text: str) -> int:
    """Length in UTF-16 code units, which is how Salesforce counts field length."""
    return len(text.encode("utf-16-le")) // 2


def cut_text(value: Optional[str], limit: int = TEXT_MAX) -> str:
    """Cut a Text field value to ``limit`` UTF-16 units, ending in an ellipsis when cut."""
    text = "" if value is None else str(value)
    if utf16_len(text) <= limit:
        return text
    out, used = [], 0
    for ch in text:
        width = utf16_len(ch)
        if used + width > limit - 1:
            break
        out.append(ch)
        used += width
    return "".join(out) + "\u2026"


_DT_RE = re.compile(
    r"^(\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d)(\.\d+)?(Z|[+-]\d\d:?\d\d)?$"
)


def normalize_datetime(value: Any) -> Optional[str]:
    """Any ISO-8601 datetime (``Z``, ``+0000``, ``+00:00``, fractions) -> ``YYYY-MM-DDTHH:MM:SSZ`` (UTC)."""
    if value is None or value == "":
        return None
    match = _DT_RE.match(str(value).strip())
    if not match:
        return None
    base, _frac, tz = match.groups()
    moment = datetime.strptime(base, "%Y-%m-%dT%H:%M:%S")
    if tz and tz != "Z":
        sign = 1 if tz[0] == "+" else -1
        digits = tz[1:].replace(":", "")
        offset = sign * (int(digits[:2]) * 60 + int(digits[2:]))
        from datetime import timedelta
        moment = moment - timedelta(minutes=offset)
    return moment.replace(tzinfo=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def as_bool(value: Any) -> Optional[bool]:
    if value is None or value == "":
        return None
    if isinstance(value, bool):
        return value
    return str(value).strip().lower() == "true"


def _blank(value: Any) -> Optional[str]:
    return None if value is None or value == "" else str(value)


def parse_flat_yaml(text: str) -> Dict[str, Any]:
    """The v1 flags field: flat ``key: scalar`` YAML. PyYAML when installed, else a line parser."""
    try:
        import yaml
        loaded = yaml.safe_load(text)
        if isinstance(loaded, dict):
            return loaded
    except ImportError:
        pass
    except Exception:  # noqa: BLE001 - unparsable: fall through to the line parser
        pass
    out: Dict[str, Any] = {}
    for line in text.splitlines():
        key, sep, value = line.partition(":")
        if not sep or not key.strip() or line.startswith((" ", "-", "#")):
            return {"_raw": text}
        value = value.strip()
        if value in ("true", "True"):
            parsed: Any = True
        elif value in ("false", "False"):
            parsed = False
        elif value in ("null", "~", ""):
            parsed = None
        else:
            try:
                parsed = int(value)
            except ValueError:
                try:
                    parsed = float(value)
                except ValueError:
                    parsed = value.strip("'\"")
        out[key.strip()] = parsed
    return out


def _int_or(value: Any, default: int) -> int:
    try:
        return int(float(value)) if value not in (None, "") else default
    except (TypeError, ValueError, OverflowError):
        return default


@dataclass
class BuildStamp:
    commit: str = ""
    branch: str = ""
    dirty: bool = False
    flow: str = "manual"
    org_shape: Optional[str] = None
    org_release: Optional[str] = None
    original_org_id: Optional[str] = None
    dev_hub_org_id: Optional[str] = None
    started_at: Optional[str] = None
    stamped_at: Optional[str] = None
    flags: Dict[str, Any] = field(default_factory=dict)
    git: Dict[str, Any] = field(default_factory=dict)        # extras: dirty_paths, start_commit, ...
    org: Dict[str, Any] = field(default_factory=dict)        # extras: org_type, instance, created, ...
    toolchain: Dict[str, Any] = field(default_factory=dict)
    run: Dict[str, Any] = field(default_factory=dict)        # extras: run_id, scenario, github_run_url
    truncated: List[str] = field(default_factory=list)
    schema_version: int = SCHEMA_VERSION
    # Set when parsed from an org, never part of the payload:
    record_name: str = ""
    source_schema: int = SCHEMA_VERSION
    notes: List[str] = field(default_factory=list)

    @property
    def short_commit(self) -> str:
        return self.commit[:7]

    def to_payload(self) -> Dict[str, Any]:
        git = {"commit": self.commit, "short": self.short_commit, "branch": self.branch,
               "dirty": self.dirty}
        git.update(self.git)
        org = {"original_org_id": self.original_org_id, "dev_hub_org_id": self.dev_hub_org_id,
               "release": self.org_release, "shape": self.org_shape}
        org.update(self.org)
        run = {"flow": self.flow, "started_at": self.started_at, "stamped_at": self.stamped_at}
        run.update(self.run)
        return {
            "schema_version": self.schema_version,
            "git": git,
            "flags": dict(self.flags),
            "org": org,
            "toolchain": dict(self.toolchain),
            "run": run,
            "truncated": list(self.truncated),
        }

    def to_json_obj(self) -> Dict[str, Any]:
        """The payload plus read-side metadata, for ``read --json``."""
        obj = self.to_payload()
        obj["record_name"] = self.record_name
        obj["source_schema"] = self.source_schema
        obj["notes"] = list(self.notes)
        return obj

    @classmethod
    def from_payload(cls, payload: Dict[str, Any]) -> "BuildStamp":
        def member(key):
            value = payload.get(key)
            return dict(value) if isinstance(value, dict) else {}

        git, org, run = member("git"), member("org"), member("run")
        stamp = cls(
            commit=git.pop("commit", "") or "",
            branch=git.pop("branch", "") or "",
            dirty=bool(git.pop("dirty", False)),
            flow=run.pop("flow", None) or "manual",
            org_shape=org.pop("shape", None),
            org_release=org.pop("release", None),
            original_org_id=org.pop("original_org_id", None),
            dev_hub_org_id=org.pop("dev_hub_org_id", None),
            started_at=run.pop("started_at", None),
            stamped_at=run.pop("stamped_at", None),
            flags=member("flags"),
            toolchain=member("toolchain"),
            truncated=[str(t) for t in (payload.get("truncated") if isinstance(payload.get("truncated"), list) else [])],
            schema_version=_int_or(payload.get("schema_version"), SCHEMA_VERSION),
        )
        git.pop("short", None)
        stamp.git, stamp.org, stamp.run = git, org, run
        stamp.source_schema = stamp.schema_version
        return stamp

    @classmethod
    def from_record(cls, row: Dict[str, Any]) -> "BuildStamp":
        """Parse one record: a SOQL row (``sf data query --json``) or ``parse_record_xml`` output.

        v2 when ``RLM_SchemaVersion__c`` is set, else v1. For a v2 record the scalar fields
        win over the payload (they are what SOQL and Setup show); stale v1 fields are ignored.
        """
        name = row.get("DeveloperName") or row.get("Label") or row.get("MasterLabel") or ""
        version = row.get("RLM_SchemaVersion__c")
        if version not in (None, ""):
            try:
                parsed = int(float(version))
            except (TypeError, ValueError, OverflowError):
                # A hand-edited record must not break every read: show it as far as v1 can.
                stamp = cls._from_v1(row, name)
                stamp.notes.append(f"RLM_SchemaVersion__c is not a number ({version!r}): read as a v1 record")
                return stamp
            return cls._from_v2(row, name, parsed)
        return cls._from_v1(row, name)

    @classmethod
    def _from_v2(cls, row, name, version) -> "BuildStamp":
        payload: Dict[str, Any] = {}
        raw = row.get("RLM_Payload__c")
        note = None
        if raw:
            try:
                parsed = json.loads(raw)
                if isinstance(parsed, dict):
                    payload = parsed
            except ValueError:
                note = "payload is not valid JSON; showing scalar fields only"
        stamp = cls.from_payload(payload) if payload else cls()
        stamp.schema_version = version
        stamp.source_schema = version
        stamp.record_name = name
        scalars = {
            "commit": _blank(row.get("RLM_Commit__c")),
            "branch": _blank(row.get("RLM_Branch__c")),
            "flow": _blank(row.get("RLM_CCIFlow__c")),
            "org_shape": _blank(row.get("RLM_OrgShape__c")),
            "org_release": _blank(row.get("RLM_OrgRelease__c")),
            "original_org_id": _blank(row.get("RLM_OriginalOrgId__c")),
            "dev_hub_org_id": _blank(row.get("RLM_DevHubOrgId__c")),
        }
        for attr, value in scalars.items():
            if value is None:
                continue
            full = getattr(stamp, attr, None)
            # A cut scalar ends in the ellipsis; the payload keeps the whole value.
            if value.endswith("\u2026") and isinstance(full, str) and full.startswith(value[:-1]):
                continue
            setattr(stamp, attr, value)
        dirty = as_bool(row.get("RLM_DirtyTree__c"))
        if dirty is not None:
            stamp.dirty = dirty
        for attr, key in (("started_at", "RLM_StartedAt__c"), ("stamped_at", "RLM_StampedAt__c")):
            value = normalize_datetime(row.get(key))
            if value:
                setattr(stamp, attr, value)
        if note:
            stamp.notes.append(note)
        if any(row.get(f) not in (None, "") for f in V1_ONLY_FIELDS):
            stamp.notes.append("stale v1 fields are present on this record and were ignored")
        return stamp

    @classmethod
    def _from_v1(cls, row, name) -> "BuildStamp":
        flags: Dict[str, Any] = {}
        raw = row.get("RLM_Feature_Flags__c")
        if raw and str(raw).strip() != "none":
            flags = parse_flat_yaml(str(raw))
        stamp = cls(
            commit=_blank(row.get("RLM_Full_Commit_Hash__c")) or _blank(row.get("RLM_Commit_Hash__c")) or "",
            branch=_blank(row.get("RLM_Branch__c")) or "",
            dirty=bool(as_bool(row.get("RLM_Dirty_Tree__c"))),
            flow=_blank(row.get("RLM_CCI_Flow__c")) or "manual",
            # v1 stored a decorated string such as "beta (scratch, orgs/beta.json)": keep the bare name.
            org_shape=((_blank(row.get("RLM_Org_Definition__c")) or "").split(" (", 1)[0].strip() or None),
            stamped_at=normalize_datetime(row.get("RLM_Build_Timestamp__c")),
            flags=flags,
            schema_version=1,
        )
        stamp.source_schema = 1
        stamp.record_name = name
        stamp.notes.append("v1 record (no schema version): converted on read")
        return stamp
