"""CMDT record generation and parsing, and payload truncation. Pure: no sf, no git."""
import json
import os
import re
import xml.etree.ElementTree as ET
from typing import Any, Dict, List, Tuple

from .model import BuildStamp, BuildStampError, TEXT_MAX, cut_text, utf16_len

MD_NS = "http://soap.sforce.com/2006/04/metadata"
XSI_NS = "http://www.w3.org/2001/XMLSchema-instance"
XSD_NS = "http://www.w3.org/2001/XMLSchema"
TYPE_NAME = "RLM_Build_Info"
LATEST = "Latest"
# LongTextArea maximum assumed for the CMDT payload field; confirm live.
PAYLOAD_MAX = 32768
CMDT_DIR = os.path.join("force-app", "main", "default", "customMetadata")


HISTORY_NAME_MAX = 40
_NAME_RE = re.compile(r"^[A-Za-z][A-Za-z0-9]*(_[A-Za-z0-9]+)*$")


def check_record_name(name: str) -> None:
    """Refuse a ``--record-name`` that would overwrite ``Latest`` or is not a valid, short API name."""
    if name.lower() == LATEST.lower():
        raise BuildStampError("record name 'Latest' is reserved for the current build; history records are append-only")
    if len(name) > HISTORY_NAME_MAX or not _NAME_RE.fullmatch(name):
        raise BuildStampError(
            f"record name {name!r} must be letters, digits and single underscores, start with a letter, "
            f"and be at most {HISTORY_NAME_MAX} characters"
        )


def history_name(stamp: BuildStamp) -> str:
    """``B<yyyymmddHHMMSS>_<sha8>`` (24 characters)."""
    digits = "".join(ch for ch in (stamp.stamped_at or "") if ch.isdigit())[:14]
    if len(digits) != 14:
        raise BuildStampError("stamp has no stamped_at; cannot name a history record")
    return f"B{digits}_{stamp.commit[:8]}"


def payload_text(payload: Dict[str, Any]) -> str:
    return json.dumps(payload, separators=(",", ":"), ensure_ascii=False)


def fit_payload(stamp: BuildStamp, max_len: int = PAYLOAD_MAX) -> Tuple[Dict[str, Any], str]:
    """The payload and its JSON text, never longer than ``max_len``.

    Never cuts mid-JSON. When too long, whole sections are dropped in a fixed order
    (toolchain, git.dirty_paths, flags) and named in ``"truncated"``; ``stamp.truncated`` is
    updated to match so the stamp stays the intended value.
    """
    stamp.truncated = []
    payload = stamp.to_payload()
    steps = (
        ("toolchain", lambda p: p.__setitem__("toolchain", {}),
         lambda p: bool(p.get("toolchain"))),
        ("git.dirty_paths", lambda p: p["git"].pop("dirty_paths", None),
         lambda p: bool(p["git"].get("dirty_paths"))),
        ("flags", lambda p: p.__setitem__("flags", {}), lambda p: bool(p.get("flags"))),
    )
    text = payload_text(payload)
    for name, drop, present in steps:
        if utf16_len(text) <= max_len:
            break
        if not present(payload):
            continue
        drop(payload)
        payload["truncated"].append(name)
        text = payload_text(payload)
    if utf16_len(text) > max_len:
        raise BuildStampError(f"payload is {utf16_len(text)} characters after dropping {payload['truncated']}; limit {max_len}")
    stamp.truncated = list(payload["truncated"])
    return payload, text


def record_values(stamp: BuildStamp, payload_json: str) -> List[Tuple[str, str, Any]]:
    """(field, xsi type, value) for every v2 field. A value of None is written as xsi:nil."""
    def text(v):
        return None if v in (None, "") else cut_text(v, TEXT_MAX)
    return [
        ("RLM_SchemaVersion__c", "xsd:double", str(stamp.schema_version)),
        ("RLM_Commit__c", "xsd:string", text(stamp.commit)),
        ("RLM_Branch__c", "xsd:string", text(stamp.branch)),
        ("RLM_DirtyTree__c", "xsd:boolean", "true" if stamp.dirty else "false"),
        ("RLM_CCIFlow__c", "xsd:string", text(stamp.flow)),
        ("RLM_OrgShape__c", "xsd:string", text(stamp.org_shape)),
        ("RLM_OrgRelease__c", "xsd:string", text(stamp.org_release)),
        ("RLM_OriginalOrgId__c", "xsd:string", text(stamp.original_org_id)),
        ("RLM_DevHubOrgId__c", "xsd:string", text(stamp.dev_hub_org_id)),
        ("RLM_StartedAt__c", "xsd:dateTime", stamp.started_at or None),
        ("RLM_StampedAt__c", "xsd:dateTime", stamp.stamped_at or None),
        ("RLM_Payload__c", "xsd:string", payload_json),
    ]


def record_xml(label: str, values: List[Tuple[str, str, Any]]) -> str:
    """The ``<name>.md-meta.xml`` text for one record, built with ElementTree (escaping is its job)."""
    ET.register_namespace("", MD_NS)
    ET.register_namespace("xsi", XSI_NS)
    ET.register_namespace("xsd", XSD_NS)
    root = ET.Element(f"{{{MD_NS}}}CustomMetadata")
    root.set("xmlns:xsd", XSD_NS)  # only used inside attribute values, so ET would not declare it
    ET.SubElement(root, f"{{{MD_NS}}}label").text = label
    ET.SubElement(root, f"{{{MD_NS}}}protected").text = "false"
    for field_name, xsi_type, value in values:
        node = ET.SubElement(root, f"{{{MD_NS}}}values")
        ET.SubElement(node, f"{{{MD_NS}}}field").text = field_name
        v = ET.SubElement(node, f"{{{MD_NS}}}value")
        if value is None:
            v.set(f"{{{XSI_NS}}}nil", "true")
        else:
            v.set(f"{{{XSI_NS}}}type", xsi_type)
            v.text = value
    ET.indent(root, space="    ")
    body = ET.tostring(root, encoding="unicode")
    return '<?xml version="1.0" encoding="UTF-8"?>\n' + body + "\n"


def parse_record_xml(text: str) -> Dict[str, Any]:
    """A record's XML as a SOQL-row-like dict: ``{"Label", field: value-text}`` (nil -> None)."""
    root = ET.fromstring(text)
    row: Dict[str, Any] = {"Label": (root.find(f"{{{MD_NS}}}label").text or "")}
    row["DeveloperName"] = row["Label"]
    for node in root.findall(f"{{{MD_NS}}}values"):
        field_name = node.find(f"{{{MD_NS}}}field").text
        v = node.find(f"{{{MD_NS}}}value")
        row[field_name] = None if v is None or v.get(f"{{{XSI_NS}}}nil") == "true" else (v.text or "")
    return row


def build_records(stamp: BuildStamp, names: List[str]) -> Tuple[Dict[str, str], Dict[str, Any]]:
    """``({record name: xml}, payload)``, the same values under each name."""
    payload, text = fit_payload(stamp)
    values = record_values(stamp, text)
    return {name: record_xml(name, values) for name in names}, payload


def write_project(temp_dir: str, records: Dict[str, str], api_version: str) -> None:
    """A minimal sfdx project holding the records, deployable with ``--source-dir force-app``."""
    project = {
        "packageDirectories": [{"path": "force-app", "default": True}],
        "sfdcLoginUrl": "https://login.salesforce.com",
        "sourceApiVersion": str(api_version).lstrip("v"),
    }
    with open(os.path.join(temp_dir, "sfdx-project.json"), "w", encoding="utf-8") as f:
        json.dump(project, f, indent=2)
    out_dir = os.path.join(temp_dir, CMDT_DIR)
    os.makedirs(out_dir, exist_ok=True)
    for name, xml in records.items():
        with open(os.path.join(out_dir, f"{TYPE_NAME}.{name}.md-meta.xml"), "w", encoding="utf-8") as f:
            f.write(xml)
