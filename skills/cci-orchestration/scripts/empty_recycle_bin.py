#!/usr/bin/env python3
"""Permanently purge deleted records from an org's Recycle Bin.

Org access: deletes.
Nothing restores a purged record. Without --execute this only counts them (a preview).

    python3 "<skill_dir>/scripts/empty_recycle_bin.py" --target-org <sf_alias>
    python3 "<skill_dir>/scripts/empty_recycle_bin.py" --target-org <sf_alias> --objects Account,Quote --execute

Without --objects it covers every object that has a Recycle Bin. A misspelled --exclude name is
ignored, and that object IS purged: run the preview and read its list before you add --execute.

--objects and --exclude choose which objects' own deleted records are purged. A child deleted together with
its parent, such as a contact of a deleted account, is lost when the parent is purged, and cannot be restored.

It takes one org: a second --target-org is refused, and so is any other option with a value given twice.

There is no "empty the whole bin" API call, so this finds the deleted Ids and passes them to the
SOAP `emptyRecycleBin` call:

1. Discover the objects from the global describe: `queryable` and `undeletable`. Skipped with --objects.
2. Count the deleted rows of each with `queryAll ... WHERE IsDeleted = true`, 25 objects per request.
3. Collect the Ids of the objects that have any.
4. Purge them, 200 Ids per call, and count what could not be purged, naming up to five records per object.

Purged rows keep matching that query until the platform removes them, so a count can include
records that are already purged, and the preview cannot tell them from records still in the bin.

Read-back: run the same command again, with --execute. For each object, "already purged" is then what the
first run called purged and already purged together, or less once the platform has removed some of the rows.
That run is itself a purge: it also purges what was deleted in between.

It purges only what the running user may purge: with Modify All Data every user's deleted
records, otherwise the user's own. Needs the sf CLI, signed in to the org, and the Python package `requests`.

Exit codes:
  0  previewed, purged, or nothing to do
  1  some records could not be purged, some objects could not be counted (their records are not in the
     list, and are not purged), an object asked for by name got any answer but a count or a code named
     under 2 (its status and code are printed), or an API or network call failed, also because of an
     --api-version the org does not have
  2  bad input (an object asked for by name that the org refuses to count with HTTP 400 and INVALID_TYPE,
     INVALID_FIELD, INVALID_TYPE_FOR_OPERATION or MALFORMED_QUERY; a name that is not a plain object name;
     a blank --objects, --exclude or --target-org; an option with a value given twice), an sf CLI that is
     missing or cannot be run, no sign-in to the org, or no `requests` package
"""

import argparse
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Sequence, Tuple
from urllib.parse import quote
from xml.sax.saxutils import escape

try:
    import requests
except ImportError:  # main() says what to install
    requests = None

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE / "_shared")]
from sf_token import SfTokenError, org_auth  # noqa: E402

BATCH_SIZE = 25  # composite/batch subrequest limit
PURGE_CHUNK = 200  # emptyRecycleBin Id limit per call
# The codes of an object that refuses the count, all with HTTP 400: the org has no such object, it has no
# IsDeleted, or it takes no query, or none without a filter on an Id. Any other answer is a count that failed: a
# query that timed out is an HTTP 400 too, and must not pass for an object with nothing to purge.
# [Measured: 2026-12-25, 264. MALFORMED_QUERY: for two of the objects the script finds, the same two on a bare
# scratch org and on a full default build, and for names given by hand on the bare org. INVALID_TYPE,
# INVALID_FIELD and INVALID_TYPE_FOR_OPERATION: only for names given by hand, on the bare org.]
REFUSALS = {"INVALID_TYPE", "INVALID_FIELD", "INVALID_TYPE_FOR_OPERATION", "MALFORMED_QUERY"}
TIMEOUT = 120

_SOAP_NS = "http://schemas.xmlsoap.org/soap/envelope/"
_PARTNER_NS = "urn:partner.soap.sforce.com"


class RecycleBinError(RuntimeError):
    """An API call failed in a way the run cannot continue past."""


class ObjectNameError(RecycleBinError):
    """The org refuses to count an object that was asked for by name, with one of the codes in REFUSALS."""


def chunked(items: Sequence, size: int) -> Iterable[Sequence]:
    for i in range(0, len(items), size):
        yield items[i:i + size]


class Org:
    """Thin REST/SOAP client. Holds the token; never logs or prints it."""

    def __init__(self, instance_url: str, token: str, api_version: Optional[str] = None):
        self.instance_url = instance_url.rstrip("/")
        self._session = requests.Session()
        self._session.headers["Authorization"] = f"Bearer {token}"
        self._token = token
        self.api_version = api_version or self._latest_api_version()

    def _latest_api_version(self) -> str:
        versions = self._get(f"{self.instance_url}/services/data/")
        return max((v["version"] for v in versions), key=float)

    @property
    def data_url(self) -> str:
        return f"{self.instance_url}/services/data/v{self.api_version}"

    def _get(self, url: str, params: Optional[dict] = None):
        resp = self._session.get(url, params=params, timeout=TIMEOUT)
        if resp.status_code >= 400:
            raise RecycleBinError(f"GET {url.split('?')[0]} -> {resp.status_code}: {resp.text[:300]}")
        return resp.json()

    def describe_global(self) -> List[dict]:
        return self._get(f"{self.data_url}/sobjects/")["sobjects"]

    def composite_batch(self, urls: Sequence[str]) -> List[dict]:
        """GET each relative url (<= 25) in one request; return per-item results."""
        body = {"haltOnError": False, "batchRequests": [{"method": "GET", "url": u} for u in urls]}
        resp = self._session.post(f"{self.data_url}/composite/batch", json=body, timeout=TIMEOUT)
        if resp.status_code >= 400:
            raise RecycleBinError(f"composite/batch -> {resp.status_code}: {resp.text[:300]}")
        return resp.json()["results"]

    def query_all(self, soql: str) -> List[dict]:
        data = self._get(f"{self.data_url}/queryAll/", {"q": soql})
        records = list(data["records"])
        while not data["done"]:
            data = self._get(f"{self.instance_url}{data['nextRecordsUrl']}")
            records.extend(data["records"])
        return records

    def empty_recycle_bin(self, ids: Sequence[str]) -> List[dict]:
        """SOAP emptyRecycleBin for <= 200 Ids. Returns [{id, success, errors}]."""
        id_xml = "".join(f"<urn:ids>{escape(i)}</urn:ids>" for i in ids)
        envelope = (
            f'<soapenv:Envelope xmlns:soapenv="{_SOAP_NS}" xmlns:urn="{_PARTNER_NS}">'
            f"<soapenv:Header><urn:SessionHeader><urn:sessionId>{escape(self._token)}"
            f"</urn:sessionId></urn:SessionHeader></soapenv:Header>"
            f"<soapenv:Body><urn:emptyRecycleBin>{id_xml}</urn:emptyRecycleBin></soapenv:Body>"
            f"</soapenv:Envelope>"
        )
        resp = requests.post(
            f"{self.instance_url}/services/Soap/u/{self.api_version}",
            data=envelope.encode("utf-8"),
            headers={"Content-Type": "text/xml; charset=UTF-8", "SOAPAction": '""'},
            timeout=TIMEOUT,
        )
        return parse_empty_response(resp.status_code, resp.text)


def parse_empty_response(status: int, text: str) -> List[dict]:
    """Parse an emptyRecycleBin SOAP response (or fault) into per-Id results."""
    try:
        root = ET.fromstring(text)
    except ET.ParseError:
        raise RecycleBinError(f"emptyRecycleBin returned non-XML (HTTP {status})") from None
    fault = root.find(f".//{{{_SOAP_NS}}}Fault")
    if fault is not None:
        msg = fault.findtext("faultstring") or "unknown fault"
        raise RecycleBinError(f"emptyRecycleBin fault: {msg[:300]}")
    results = []
    for res in root.iter(f"{{{_PARTNER_NS}}}result"):
        errors = [
            e.findtext(f"{{{_PARTNER_NS}}}message") or "unknown error"
            for e in res.findall(f"{{{_PARTNER_NS}}}errors")
        ]
        results.append({
            "id": res.findtext(f"{{{_PARTNER_NS}}}id"),
            "success": res.findtext(f"{{{_PARTNER_NS}}}success") == "true",
            "errors": errors,
        })
    if not results:
        raise RecycleBinError(f"emptyRecycleBin returned no results (HTTP {status})")
    return results


def candidate_objects(sobjects: Iterable[dict]) -> List[str]:
    """Objects that can hold Recycle Bin rows: queryable and undeletable."""
    return sorted(s["name"] for s in sobjects if s.get("queryable") and s.get("undeletable"))


def count_deleted(org: Org, objects: Sequence[str], log=print,
                  strict: bool = False) -> Tuple[Dict[str, int], List[str]]:
    """Deleted-row count per object, via composite/batch, and the objects that could not be
    counted. An object that refuses the count (REFUSALS) is skipped and in neither. With strict
    (objects asked for by name) both are raised."""
    counts: Dict[str, int] = {}
    uncounted: List[str] = []
    for group in chunked(list(objects), BATCH_SIZE):
        urls = [
            f"v{org.api_version}/queryAll/?q="
            + quote(f"SELECT COUNT() FROM {name} WHERE IsDeleted = true")
            for name in group
        ]
        for name, item in zip(group, org.composite_batch(urls)):
            status, result = item.get("statusCode"), item.get("result")
            if status == 200:
                total = result.get("totalSize", 0)
                if total:
                    counts[name] = total
                continue
            code = result[0].get("errorCode") if isinstance(result, list) and result else None
            answer = f"HTTP {status} {code or '(no error code)'}"
            refused = status == 400 and code in REFUSALS
            if strict:
                raise (ObjectNameError if refused else RecycleBinError)(f"cannot count deleted {name}: {answer}")
            log(f"  {'skip' if refused else 'NOT COUNTED'} {name}: {answer}")
            if not refused:
                uncounted.append(name)
    return counts, uncounted


# Purged rows stay visible to queryAll (IsDeleted = true) until the platform
# physically removes them, so a re-run finds Ids that are already gone.
# emptyRecycleBin answers those with this message. That is the desired end state,
# not a failure. Verified live: purged Accounts still counted, undelete said
# "Entity is not in the recycle bin", and a second purge returned this error.
ALREADY_PURGED = "no recycle bin entry found"


def purge(org: Org, ids: Sequence[str]) -> tuple:
    """Purge Ids in 200-Id chunks; return (failures, already_purged_count)."""
    failures = []
    already = 0
    for group in chunked(list(ids), PURGE_CHUNK):
        for res in org.empty_recycle_bin(group):
            if res["success"]:
                continue
            if res["errors"] and all(ALREADY_PURGED in e.lower() for e in res["errors"]):
                already += 1
            else:
                failures.append({"id": res["id"], "errors": res["errors"]})
    return failures, already


def run(org: Org, objects: Optional[Sequence[str]], exclude: Iterable[str],
        execute: bool, log=print) -> int:
    excluded = {e.lower() for e in exclude}
    if objects:
        names = list(objects)
    else:
        names = candidate_objects(org.describe_global())
        log(f"Discovered {len(names)} objects with a Recycle Bin.")
    selected = len(names)
    names = [n for n in names if n.lower() not in excluded]
    if selected and not names:
        log("Every selected object is excluded. Nothing to do.")
        return 0

    counts, uncounted = count_deleted(org, names, log, strict=bool(objects))
    if uncounted:
        log(f"{len(uncounted)} object(s) could not be counted. Their deleted records are not in this list, "
            "and are not purged.")
    if not counts:
        if not uncounted:
            log("Recycle Bin is empty for the selected objects. Nothing to do.")
        return 1 if uncounted else 0
    total = sum(counts.values())
    for name, n in sorted(counts.items(), key=lambda kv: -kv[1]):
        log(f"  {name}: {n}")
    log(f"Total deleted records: {total}")
    if not execute:
        log("Dry run, and the list is not complete. Run it again before you purge." if uncounted
            else "Dry run. Re-run with --execute to permanently purge them.")
        return 1 if uncounted else 0

    purged = 0
    failed = 0
    already_total = 0
    for name in sorted(counts):
        ids = [r["Id"] for r in org.query_all(f"SELECT Id FROM {name} WHERE IsDeleted = true")]
        failures, already = purge(org, ids)
        purged += len(ids) - len(failures) - already
        already_total += already
        failed += len(failures)
        for f in failures[:5]:
            log(f"  FAILED {name} {f['id']}: {'; '.join(f['errors'])}")
        if len(failures) > 5:
            log(f"  ... and {len(failures) - 5} more {name} failures")
        log(f"  {name}: purged {len(ids) - len(failures) - already}, "
            f"already purged {already}, failed {len(failures)}")
    log(f"Purged {purged} record(s); {already_total} already purged; "
        f"{failed} could not be purged."
        + (f" {len(uncounted)} object(s) could not be counted." if uncounted else ""))
    return 1 if failed or uncounted else 0


class Once(argparse.Action):
    """Take an option's value, and refuse the option a second time: argparse would keep the last one without a
    word, and purge another org, or an object that the first --exclude named."""

    def __call__(self, parser, namespace, value, option_string=None):
        if getattr(namespace, self.dest) is not None:
            parser.error(f"{self.option_strings[0]} is given more than once; give it once")
        setattr(namespace, self.dest, value)


def refuse_odd_names(names: Iterable[str], option: str, error: type) -> None:
    """Raise `error` for a name that is not a plain object name. With "Account Contact", SOQL takes the second
    word for an alias: it would purge Account, and an exclusion of Account would not match."""
    for name in names:
        if not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]*", name):
            raise error(f"{option}: {name!r} is not an object name; separate the names with commas")


def names_in(p: argparse.ArgumentParser, option: str, value: Optional[str], left_out: str) -> List[str]:
    """The object names given to `option`; exits 2 on input that would purge more than the caller asked for."""
    if value is None:
        return []
    names = [x.strip() for x in value.split(",") if x.strip()]
    if not names:  # an unset shell variable gives this
        p.error(f"{option} names no object; leave the option out to {left_out}")
    try:
        refuse_odd_names(names, option, ValueError)
    except ValueError as exc:
        p.error(str(exc))
    return names


def main(argv: Optional[Sequence[str]] = None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--target-org", action=Once, required=True, help="sf CLI alias or username (not a CCI alias)")
    p.add_argument("--objects", action=Once,
                   help="Comma-separated sObjects to purge; default is every object with a Recycle Bin")
    p.add_argument("--exclude", action=Once,
                   help="Comma-separated sObjects whose own deleted records to keep; a misspelled name is ignored")
    p.add_argument("--api-version", action=Once, help="API version, e.g. 68.0 (default: org's latest)")
    p.add_argument("--execute", action="store_true", help="Actually purge; without it this only counts")
    args = p.parse_args(argv)

    if requests is None:
        print("ERROR: this script needs the Python package requests. Install it for the Python that runs "
              f"this script: {sys.executable} -m pip install requests", file=sys.stderr)
        return 2
    objects = names_in(p, "--objects", args.objects, "cover every object")
    exclude = names_in(p, "--exclude", args.exclude, "exclude nothing")
    if not args.target_org.strip():  # never leave it to the sf CLI which org a blank name means
        p.error("--target-org is blank")

    try:
        instance_url, token = org_auth(args.target_org)
    except OSError as exc:
        print(f"ERROR: the sf CLI is missing or cannot be run: {exc}", file=sys.stderr)
        return 2
    except SfTokenError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    print(f"Org: {args.target_org} ({instance_url})")
    try:
        return run(Org(instance_url, token, args.api_version), objects, exclude, args.execute)
    except (RecycleBinError, requests.RequestException) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2 if isinstance(exc, ObjectNameError) else 1


if __name__ == "__main__":
    sys.exit(main())
