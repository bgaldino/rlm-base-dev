#!/usr/bin/env python3
"""Link a Data Processing Engine (DPE) definition to a Context Definition.

DocGen can only run a context transformation (DPE) that is *linked* to the
template's context definition; an unlinked one fails generation with
"DPE transformation [X] is not associated with this context definition."
The link is the ``contextDefinitionTfrms`` element (``sourceTransformation`` =
DPE DeveloperName, ``type`` = dpe) of the ``ContextDefinition`` metadata. It is
not an sObject and has no Connect POST, so this script retrieves the metadata,
adds the element, deploys it, then reads the links back from
``GET connect/context-definitions/{id}/context-transformations``.

Adding a link is an insert, so it applies on an active definition in place.
A definition holds at most 5 links ("Specify a maximum of 5 transformation definitions");
``--remove`` unlinks one to make room.
Idempotent: a DPE that is already linked is reported and nothing is deployed.

Usage:
    python scripts/context_service/definition/link_transformation.py \\
        --target-org <sf_alias_or_username> --context <DeveloperName> --dpe <DpeName>
    python scripts/context_service/definition/link_transformation.py \\
        --target-org <sf_alias_or_username> --context <DeveloperName> --list
    ... --dpe <DpeName> --remove   # unlink
    ... --dry-run     # print the change, deploy nothing
"""

import argparse
import re
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
from scripts.context_service._client import (  # noqa: E402
    ContextClientError,
    DEFAULT_API_VERSION,
    connect_get,
    definition_developer_name,
    eprint,
    normalize_definition_list,
)

_TFRM = re.compile(
    r"\s*<contextDefinitionTfrms>.*?</contextDefinitionTfrms>", re.DOTALL)
_SOURCE = re.compile(r"<sourceTransformation>([^<]*)</sourceTransformation>")
_VERSIONS = "<contextDefinitionVersions>"


def linked_dpes(xml: str) -> list:
    """DeveloperNames of the DPE transformations already linked in the XML."""
    return [m.group(1) for blk in _TFRM.findall(xml) for m in [_SOURCE.search(blk)] if m]


def add_link(xml: str, dpe: str) -> str:
    """Return ``xml`` with a ``contextDefinitionTfrms`` row for ``dpe`` added.

    Raises ValueError when the DPE is already linked or the XML has no
    version block to put the row in.
    """
    if dpe in linked_dpes(xml):
        raise ValueError(f"{dpe} is already linked")
    row = (
        "<contextDefinitionTfrms>\n"
        f"            <sourceTransformation>{dpe}</sourceTransformation>\n"
        "            <type>dpe</type>\n"
        "        </contextDefinitionTfrms>"
    )
    existing = list(_TFRM.finditer(xml))
    if existing:  # append after the last existing row, same indentation
        end = existing[-1].end()
        return xml[:end] + "\n        " + row + xml[end:]
    at = xml.find(_VERSIONS)
    if at < 0:
        raise ValueError("no <contextDefinitionVersions> block in the metadata")
    at += len(_VERSIONS)
    return xml[:at] + "\n        " + row + xml[at:]


def remove_link(xml: str, dpe: str) -> str:
    """Return ``xml`` without the ``contextDefinitionTfrms`` row for ``dpe``.

    Raises ValueError when the DPE is not linked.
    """
    for m in _TFRM.finditer(xml):
        src = _SOURCE.search(m.group(0))
        if src and src.group(1) == dpe:
            return xml[:m.start()] + xml[m.end():]
    raise ValueError(f"{dpe} is not linked")


def _sf(args: list) -> subprocess.CompletedProcess:
    return subprocess.run(["sf"] + args, capture_output=True, text=True)


def _retrieve(context: str, org: str, work: Path) -> Path:
    (work / "package.xml").write_text(
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<Package xmlns="http://soap.sforce.com/2006/04/metadata">'
        f"<types><members>{context}</members><name>ContextDefinition</name></types>"
        f"<version>{DEFAULT_API_VERSION.lstrip('v')}</version></Package>")
    out = work / "out"
    r = _sf(["project", "retrieve", "start", "-x", str(work / "package.xml"),
             "-t", str(out), "--target-org", org])
    zips = list(out.glob("*.zip"))
    if r.returncode != 0 or not zips:
        raise ContextClientError(f"retrieve failed: {(r.stderr or r.stdout)[-400:]}")
    with zipfile.ZipFile(zips[0]) as z:
        z.extractall(out / "x")
    found = list((out / "x").rglob(f"{context}.contextDefinition"))
    if not found:
        raise ContextClientError(f"{context}.contextDefinition not in the retrieved zip")
    return found[0]


def _context_id(context: str, org: str) -> str:
    resp = connect_get("/connect/context-definitions", org)
    for d in normalize_definition_list(resp):
        if definition_developer_name(d) == context or d.get("contextDefinitionId") == context:
            return d["contextDefinitionId"]
    raise ContextClientError(f"context definition {context!r} not found")


def read_links(context: str, org: str) -> list:
    """Linked transformations read back from Connect: [(name, source type, isActive)]."""
    resp = connect_get(
        f"/connect/context-definitions/{_context_id(context, org)}/context-transformations", org)
    return [(t.get("name"), t.get("transformationSourceType"), t.get("isActive"))
            for t in resp.get("contextDefinitionTransformations", [])]


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("--target-org", required=True,
                   help="SF CLI alias or username — NOT the CCI alias.")
    p.add_argument("--context", required=True, help="ContextDefinition DeveloperName.")
    p.add_argument("--dpe", help="BatchCalcJobDefinition DeveloperName to link.")
    p.add_argument("--remove", action="store_true",
                   help="Unlink --dpe instead of linking it (a definition holds at most 5 links).")
    p.add_argument("--list", action="store_true", help="Only list the linked transformations.")
    p.add_argument("--dry-run", action="store_true", help="Show the change; deploy nothing.")
    a = p.parse_args(argv)
    if not a.list and not a.dpe:
        p.error("give --dpe to link or --remove, or --list")
    try:
        if a.list:
            for name, kind, active in read_links(a.context, a.target_org):
                print(f"{name}\t{kind}\tisActive={active}")
            return 0
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            src = _retrieve(a.context, a.target_org, work)
            xml = src.read_text()
            try:
                new = (remove_link if a.remove else add_link)(xml, a.dpe)
            except ValueError as exc:
                print(f"No change: {exc}.")
                return 0
            if a.dry_run:
                print(f"Would {'unlink' if a.remove else 'link'} {a.dpe} to {a.context} (existing: {linked_dpes(xml)}).")
                return 0
            dep = work / "dep"
            (dep / "contextDefinitions").mkdir(parents=True)
            (dep / "package.xml").write_text((work / "package.xml").read_text())
            (dep / "contextDefinitions" / src.name).write_text(new)
            r = _sf(["project", "deploy", "start", "--metadata-dir", str(dep),
                     "--target-org", a.target_org, "--wait", "10"])
            if r.returncode != 0:
                eprint((r.stdout + r.stderr)[-800:])
                return 1
        links = [n for n, _, _ in read_links(a.context, a.target_org)]
        if (a.dpe in links) == a.remove:
            eprint(f"Deployed, but read-back disagrees about {a.dpe}: {links}")
            return 1
        print(f"{'Unlinked' if a.remove else 'Linked'} {a.dpe} {'from' if a.remove else 'to'} {a.context}; read-back lists: {', '.join(links)}")
        return 0
    except ContextClientError as exc:
        eprint(str(exc))
        return 1


if __name__ == "__main__":
    sys.exit(main())
