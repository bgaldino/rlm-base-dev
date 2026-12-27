#!/usr/bin/env python3
"""Link a Data Processing Engine (DPE) definition to a Context Definition, or unlink it.

DocGen runs a context transformation (a DPE) only when it is linked to the template's context definition; an unlinked
one fails generation with "DPE transformation [X] is not associated with this context definition." The link is the
``contextDefinitionTfrms`` element (``sourceTransformation`` = DPE name, ``type`` = dpe) of the ``ContextDefinition``
metadata. It is not an sObject, so this script retrieves the metadata, saves a copy to ``.metadata-backups/`` in the
output folder (``scripts/_output_root.py``), changes the element, deploys, and reads the links back from
``GET connect/context-definitions/{id}/context-transformations``.

A definition holds at most 5 links. Linking works on an active version. The platform refuses ``--remove`` on an
active version, so deactivate the definition first (``delete_context.py --deactivate-only``).
A DPE that is already linked, or already absent with ``--remove``, is reported and nothing is deployed.

Exit codes: 0 done, nothing to do, listed or previewed; 1 a call failed or the read-back disagrees; 2 wrong options.

Usage:
    python scripts/context_service/definition/link_transformation.py \\
        --target-org <sf_alias_or_username> --context <DeveloperName> --dpe <DpeName>
    ... --dpe <DpeName> --remove   # unlink
    ... --list                     # what is linked
    ... --dry-run                  # print the change, deploy nothing
"""

import argparse
import json
import re
import sys
import tempfile
from datetime import datetime
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(REPO_ROOT / "scripts"), str(REPO_ROOT)]
from _output_root import output_root  # noqa: E402
from scripts.context_service._client import (  # noqa: E402
    ContextClientError,
    DEFAULT_API_VERSION,
    _run_sf,
    connect_get,
    eprint,
    soql_literal,
    soql_query,
)

MAX_LINKS = 5
_NAME = re.compile(r"[A-Za-z][A-Za-z0-9_]*")
_TFRM = re.compile(r"\s*<contextDefinitionTfrms>.*?</contextDefinitionTfrms>", re.DOTALL)
_SOURCE = re.compile(r"<sourceTransformation>([^<]*)</sourceTransformation>")
_VERSIONS = "<contextDefinitionVersions>"


def linked_dpes(xml: str) -> list:
    """Names of the DPE transformations that the XML links."""
    return [m.group(1) for m in _SOURCE.finditer("".join(_TFRM.findall(xml)))]


def add_link(xml: str, dpe: str) -> str:
    """``xml`` with a link to ``dpe`` after the existing ones; ContextClientError when there is no place for it."""
    links = linked_dpes(xml)
    if len(links) >= MAX_LINKS:
        raise ContextClientError(f"the definition already has {MAX_LINKS} links ({', '.join(links)}), the most it can hold")
    row = ("\n        <contextDefinitionTfrms>\n"
           f"            <sourceTransformation>{dpe}</sourceTransformation>\n"
           "            <type>dpe</type>\n"
           "        </contextDefinitionTfrms>")
    existing = list(_TFRM.finditer(xml))
    at = existing[-1].end() if existing else xml.find(_VERSIONS) + len(_VERSIONS)
    if not existing and _VERSIONS not in xml:
        raise ContextClientError("no <contextDefinitionVersions> block in the metadata")
    return xml[:at] + row + xml[at:]


def remove_link(xml: str, dpe: str) -> str:
    """``xml`` without the link to ``dpe``."""
    return _TFRM.sub(lambda m: "" if dpe in linked_dpes(m.group(0)) else m.group(0), xml)


def _project(args: list, org: str) -> None:
    """One ``sf project`` call; ContextClientError with each component's problem."""
    done = _run_sf(["project", *args, "--wait", "10", "--target-org", org, "--json"], timeout=900)
    if done.returncode == 0:
        return
    try:
        answer = json.loads(done.stdout)
    except ValueError:
        answer = {}
    result = answer.get("result") if isinstance(answer.get("result"), dict) else {}
    failures = (result.get("details") or {}).get("componentFailures") or []
    failures = [failures] if isinstance(failures, dict) else failures
    detail = "; ".join(f"{f.get('fullName')}: {f.get('problem')}" for f in failures)
    detail = detail or answer.get("message") or done.stderr or done.stdout
    raise ContextClientError(f"sf project {' '.join(args[:2])} failed: {detail.strip()[:800]}")


def retrieve(context: str, org: str) -> str:
    with tempfile.TemporaryDirectory(prefix="ctx_") as tmp:
        _project(["retrieve", "start", "--metadata", f"ContextDefinition:{context}",
                  "--target-metadata-dir", tmp, "--unzip"], org)
        found = sorted(Path(tmp).rglob(f"{context}.contextDefinition"))
        if not found:  # sf exits 0 and writes only package.xml for a missing component
            raise ContextClientError(f"the org returned no metadata for context definition {context!r}")
        return found[0].read_text(encoding="utf-8")


def deploy(context: str, xml: str, org: str) -> None:
    with tempfile.TemporaryDirectory(prefix="ctx_") as tmp:
        folder = Path(tmp) / "contextDefinitions"
        folder.mkdir()
        (folder / f"{context}.contextDefinition").write_text(xml, encoding="utf-8")
        (Path(tmp) / "package.xml").write_text(
            '<?xml version="1.0" encoding="UTF-8"?>\n<Package xmlns="http://soap.sforce.com/2006/04/metadata">\n'
            f"    <types><members>{context}</members><name>ContextDefinition</name></types>\n"
            f"    <version>{DEFAULT_API_VERSION}</version>\n</Package>\n", encoding="utf-8")
        _project(["deploy", "start", "--metadata-dir", tmp], org)


def save_backup(context: str, xml: str) -> Path:
    folder = output_root(REPO_ROOT) / ".metadata-backups"
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{context}-{datetime.now():%Y%m%d-%H%M%S-%f}.contextDefinition"
    path.write_text(xml, encoding="utf-8")
    return path


def _context_id(context: str, org: str) -> str:
    # Not from the Connect list: it leaves out a deactivated definition, the only kind that can lose a link.
    rows = soql_query(f"SELECT Id FROM ContextDefinition WHERE DeveloperName = '{soql_literal(context)}'", target_org=org)
    if not rows:
        raise ContextClientError(f"context definition {context!r} not found")
    return rows[0]["Id"]


def read_links(context: str, org: str) -> list:
    """What the org lists: [(name, source type, isActive)]."""
    resp = connect_get(f"/connect/context-definitions/{_context_id(context, org)}/context-transformations", org)
    return [(t.get("name"), t.get("transformationSourceType"), t.get("isActive"))
            for t in resp.get("contextDefinitionTransformations", [])]


def _api_name(text: str) -> str:
    if not _NAME.fullmatch(text):
        raise argparse.ArgumentTypeError(f"{text!r} is not an API name (letters, digits, underscores)")
    return text


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--target-org", required=True, help="SF CLI alias or username, NOT the CCI alias.")
    p.add_argument("--context", required=True, type=_api_name, help="ContextDefinition DeveloperName.")
    p.add_argument("--dpe", type=_api_name, help="BatchCalcJobDefinition DeveloperName to link.")
    p.add_argument("--remove", action="store_true", help="Unlink --dpe instead of linking it.")
    p.add_argument("--list", action="store_true", help="Only list the linked transformations.")
    p.add_argument("--dry-run", action="store_true", help="Show the change; deploy nothing.")
    a = p.parse_args(argv)
    if a.list == bool(a.dpe):
        p.error("give --dpe to link or --remove, or --list")
    try:
        if a.list:
            for name, kind, active in read_links(a.context, a.target_org):
                print(f"{name}\t{kind}\tisActive={active}")
            return 0
        xml = retrieve(a.context, a.target_org)
        if (a.dpe in linked_dpes(xml)) != a.remove:
            print(f"No change: {a.dpe} is {'not linked' if a.remove else 'already linked'} in {a.context}.")
            return 0
        new = remove_link(xml, a.dpe) if a.remove else add_link(xml, a.dpe)
        if a.dry_run:
            print(f"Would {'unlink' if a.remove else 'link'} {a.dpe}; links now: {', '.join(linked_dpes(xml)) or 'none'}.")
            return 0
        print(f"Saved {a.context} to {save_backup(a.context, xml)}")
        deploy(a.context, new, a.target_org)
        links = [name for name, _, _ in read_links(a.context, a.target_org)]
        if (a.dpe in links) == a.remove:
            raise ContextClientError(f"deployed, but the org lists these links: {', '.join(links) or 'none'}")
        print(f"{'Unlinked' if a.remove else 'Linked'} {a.dpe}; {a.context} in {a.target_org} now links: {', '.join(links) or 'none'}")
        return 0
    except (ContextClientError, OSError) as exc:
        eprint(f"ERROR: {exc}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
