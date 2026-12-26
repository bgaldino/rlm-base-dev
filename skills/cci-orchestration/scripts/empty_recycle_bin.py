#!/usr/bin/env python3
"""Permanently purge deleted records from an org's Recycle Bin.

Org access: deletes.
Nothing restores a purged record. Without --execute this only counts them (a preview).

    python3 "<skill_dir>/scripts/empty_recycle_bin.py" --target-org <sf_alias>
    python3 "<skill_dir>/scripts/empty_recycle_bin.py" --target-org <sf_alias> --objects Account,Quote --execute

Run it as one plain command, with nothing chained or piped: no `; echo`, no `&&`, no `| tail`. A permission
rule that allows this command refuses a chain that contains it, and the output itself says what the run did.

Without --objects it covers every object that the org lists and that has a Recycle Bin. A name in --objects
or --exclude that the org does not list is refused before anything is counted or purged, also in a preview.
The org lists what the signed-in user can access, and less for an older --api-version. Letter case does not
matter: account is Account, and the list of objects shows the org's own spelling.

--objects and --exclude choose which objects' own deleted records are purged. A child deleted together with
its parent, such as a contact of a deleted account, is lost when the parent is purged, and cannot be restored.

It takes one org: a second --target-org is refused, and so is any other option with a value given twice.
A blank value and an empty name in a list (",Quote") are refused: an unset shell variable gives them.

The first line of the output names the org and its URL. Leave it out when you paste the output where
others can read it.

There is no "empty the whole bin" API call, so this finds the deleted Ids and passes them to the
SOAP `emptyRecycleBin` call:

1. Read the global describe once, and look up the names in --objects and --exclude in it. Without --objects
   it also gives the objects to cover: those that are `queryable` and `undeletable`.
2. Count the deleted rows of each with `queryAll ... WHERE IsDeleted = true`, 25 objects per request.
3. Collect the Ids of the objects that have any.
4. Purge them, 200 Ids per call, and count what could not be purged. Up to five of those records per object
   are named, once every call for that object is done.

The purge takes what is in the bin at that moment, also objects that were not in the preview's list. If a
call fails partway, what was purged before it stays purged, and the totals up to that call are printed.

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
     under 2 (its status and code are printed), or an API or network call failed or gave an incomplete
     answer, also because of an --api-version the org does not have
  2  bad input (a name in --objects or --exclude that the org does not list; an object asked for by name that
     the org refuses to count with HTTP 400 and INVALID_TYPE, INVALID_FIELD, INVALID_TYPE_FOR_OPERATION or
     MALFORMED_QUERY; a name that is not a plain object name; an empty name in a list; a blank value; an option
     with a value given twice; an unknown or shortened option), an sf CLI that is missing or cannot be run, no
     sign-in to the org, or no `requests` package
"""

import argparse
import re
import sys
import xml.etree.ElementTree as ET
from collections import Counter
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
_no_bytecode = sys.dont_write_bytecode
sys.dont_write_bytecode = True  # a run leaves no __pycache__ in the skill's folder
try:
    from sf_token import SfTokenError, org_auth  # noqa: E402
finally:  # the CumulusCI task imports this module: its process keeps its own setting
    sys.dont_write_bytecode = _no_bytecode

BATCH_SIZE = 25  # composite/batch subrequest limit
PURGE_CHUNK = 200  # emptyRecycleBin Id limit per call
# The codes, all with HTTP 400, of an object that the org lists but whose deleted records it refuses to count. Any
# other answer is a count that failed: a query that timed out is an HTTP 400 too, and must not pass for an object
# with nothing to purge.
# [Measured: 2026-12-25, 264. MALFORMED_QUERY: for two of the objects the script finds, the same two on a bare
# scratch org and on a full default build, and, on the bare org, for listed objects without a Recycle Bin. INVALID_FIELD
# and INVALID_TYPE_FOR_OPERATION: only for such objects, on the bare org. INVALID_TYPE: for no listed object on the
# bare org, and for none with a Recycle Bin on the full build. It stays because no other kind of org was measured.]
REFUSALS = {"INVALID_TYPE", "INVALID_FIELD", "INVALID_TYPE_FOR_OPERATION", "MALFORMED_QUERY"}
TIMEOUT = 120

_SOAP_NS = "http://schemas.xmlsoap.org/soap/envelope/"
_PARTNER_NS = "urn:partner.soap.sforce.com"


class RecycleBinError(RuntimeError):
    """An API call failed in a way the run cannot continue past."""


class ObjectNameError(RecycleBinError):
    """A given name that the org does not list, or an object asked for by name that the org refuses to count, with
    one of the codes in REFUSALS."""


def chunked(items: Sequence, size: int) -> Iterable[Sequence]:
    for i in range(0, len(items), size):
        yield items[i:i + size]


def rows(answer, key: Optional[str], call: str, field: Optional[str] = None) -> List[dict]:
    """The list of objects in an API answer: under `key`, or the answer itself. Each must have `field`, a text.
    Any other shape is a failed call, never an empty list."""
    found = answer if key is None else answer.get(key) if isinstance(answer, dict) else None
    if not isinstance(found, list) or not all(
            isinstance(row, dict) and (field is None or isinstance(row.get(field), str)) for row in found):
        raise RecycleBinError(f"{call} gave an answer without the expected list of {key or field}")
    return found


class Org:
    """Thin REST/SOAP client. Holds the token; never logs or prints it."""

    def __init__(self, instance_url: str, token: str, api_version: Optional[str] = None):
        self.instance_url = instance_url.rstrip("/")
        self._session = requests.Session()
        self._session.headers["Authorization"] = f"Bearer {token}"
        self._token = token
        self.api_version = api_version or self._latest_api_version()

    def _latest_api_version(self) -> str:
        versions = rows(self._get(f"{self.instance_url}/services/data/"), None, "GET /services/data/", "version")
        try:
            return max((v["version"] for v in versions), key=float)
        except ValueError:  # an empty list, or a version that is no number
            raise RecycleBinError("GET /services/data/ gave no usable API version") from None

    @property
    def data_url(self) -> str:
        return f"{self.instance_url}/services/data/v{self.api_version}"

    @staticmethod
    def _json(resp, call: str):
        if resp.status_code >= 400:
            raise RecycleBinError(f"{call} -> {resp.status_code}: {resp.text[:300]}")
        try:
            return resp.json()
        except ValueError:
            raise RecycleBinError(f"{call} -> {resp.status_code}, and the answer is not JSON") from None

    def _get(self, url: str, params: Optional[dict] = None):
        return self._json(self._session.get(url, params=params, timeout=TIMEOUT), f"GET {url.split('?')[0]}")

    def describe_global(self) -> List[dict]:
        return rows(self._get(f"{self.data_url}/sobjects/"), "sobjects", "The global describe", "name")

    def composite_batch(self, urls: Sequence[str]) -> List[dict]:
        """GET each relative url (<= 25) in one request; return per-item results."""
        body = {"haltOnError": False, "batchRequests": [{"method": "GET", "url": u} for u in urls]}
        resp = self._session.post(f"{self.data_url}/composite/batch", json=body, timeout=TIMEOUT)
        return rows(self._json(resp, "composite/batch"), "results", "composite/batch")

    def query_all(self, soql: str) -> List[dict]:
        data = self._get(f"{self.data_url}/queryAll/", {"q": soql})
        records = list(rows(data, "records", "queryAll", "Id"))
        while data.get("done") is not True:
            if not isinstance(data.get("nextRecordsUrl"), str):
                raise RecycleBinError("queryAll gave a page that is not the last one and names no next page")
            data = self._get(f"{self.instance_url}{data['nextRecordsUrl']}")
            records.extend(rows(data, "records", "queryAll", "Id"))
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
        items = org.composite_batch(urls)
        if len(items) != len(group):
            raise RecycleBinError(f"composite/batch gave {len(items)} result(s) for {len(group)} objects")
        for name, item in zip(group, items):
            status, result = item.get("statusCode"), item.get("result")
            total = result.get("totalSize") if status == 200 and isinstance(result, dict) else None
            if type(total) is int and total >= 0:  # nothing else is a count, and none is not zero
                if total:
                    counts[name] = total
                continue
            error = result[0] if isinstance(result, list) and result else None
            code = error.get("errorCode") if isinstance(error, dict) else None
            code = code if isinstance(code, str) else None
            answer = f"HTTP {status} {code or ('without a count' if status == 200 else '(no error code)')}"
            refused = status == 400 and code in REFUSALS
            if strict and refused:  # the name is right, so do not say that it is wrong
                raise ObjectNameError(f"The org lists {name} but refuses to count its deleted records: {answer}. "
                                      "Nothing was purged")
            if strict:
                raise RecycleBinError(f"cannot count deleted {name}: {answer}")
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


def purge(org: Org, ids: Sequence[str], tally: Dict[str, int]) -> List[dict]:
    """Purge Ids in 200-Id chunks and return the failures. `tally` (purged, already, failed) is kept up to date
    after each chunk, so it holds when a later one raises. An answer must hold exactly one result for each Id sent:
    with one missing, doubled or for another Id, nothing in it is counted, and the call has failed."""
    failures = []
    for group in chunked(list(ids), PURGE_CHUNK):
        results = org.empty_recycle_bin(group)
        if Counter(res["id"] for res in results) != Counter(group):
            raise RecycleBinError(f"emptyRecycleBin gave {len(results)} result(s) that are not one for each of the "
                                  f"{len(group)} records sent")
        for res in results:
            if res["success"]:
                tally["purged"] += 1
            elif res["errors"] and all(ALREADY_PURGED in e.lower() for e in res["errors"]):
                tally["already"] += 1
            else:
                tally["failed"] += 1
                failures.append({"id": res["id"], "errors": res["errors"] or ["the API gave no reason"]})
    return failures


def run(org: Org, objects: Optional[Sequence[str]], exclude: Iterable[str],
        execute: bool, log=print) -> int:
    sobjects = org.describe_global()
    names = candidate_objects(sobjects)
    if not names:  # every org has some, so this is a wrong answer: no empty bin, and no ground to refuse a name
        raise RecycleBinError("The global describe lists no object with a Recycle Bin")
    # Of 2,710 names that an org listed, no two differ only in letter case [Measured: 2026-12-25, 264, scratch org]. If
    # two ever do, --objects takes the one listed last, whatever spelling was typed, and --exclude, compared in lower
    # case, keeps both. So the script leaves an object in the bin rather than purge one too many.
    listed = {s["name"].lower(): s["name"] for s in sobjects}
    given = {"objects": list(objects or ()), "exclude": list(exclude)}
    unknown = [f"{name} (in {option})" for option in given for name in given[option] if name.lower() not in listed]
    unknown = list(dict.fromkeys(unknown))
    if unknown:  # an --exclude that matches nothing would purge the object it was to keep
        raise ObjectNameError(f"For this user and API version, the org lists no object named {', '.join(unknown)}. "
                              "Nothing was purged")
    if objects:  # in the org's own spelling, so Account,account is one object
        names = list(dict.fromkeys(listed[name.lower()] for name in given["objects"]))
    else:
        log(f"Discovered {len(names)} objects with a Recycle Bin.")
    excluded = {name.lower() for name in given["exclude"]}
    names = [n for n in names if n.lower() not in excluded]
    if not names:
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

    done = {"purged": 0, "already": 0, "failed": 0}
    try:
        for name in sorted(counts):
            before = dict(done)
            ids = [r["Id"] for r in org.query_all(f"SELECT Id FROM {name} WHERE IsDeleted = true")]
            failures = purge(org, ids, done)
            for f in failures[:5]:
                log(f"  FAILED {name} {f['id']}: {'; '.join(f['errors'])}")
            if len(failures) > 5:
                log(f"  ... and {len(failures) - 5} more {name} failures")
            log(f"  {name}: purged {done['purged'] - before['purged']}, "
                f"already purged {done['already'] - before['already']}, failed {done['failed'] - before['failed']}")
    except Exception:
        log(f"Stopped at {name}: purged {done['purged']}, already purged {done['already']}, "
            f"failed {done['failed']} before the failure.")
        raise
    log(f"Purged {done['purged']} record(s); {done['already']} already purged; "
        f"{done['failed']} could not be purged."
        + (f" {len(uncounted)} object(s) could not be counted." if uncounted else ""))
    return 1 if done["failed"] or uncounted else 0


class Once(argparse.Action):
    """Take an option's value. A blank one, as an unset shell variable gives, is refused: it would purge more than
    was asked for, or leave the org to the sf CLI. So is a second one: argparse would keep the last without a word,
    and purge another org, or an object that the first --exclude named. The parsed options then carry a mark for
    each option given, such as `_target_org_given`."""

    def __call__(self, parser, namespace, value, option_string=None):
        if not value.strip():
            parser.error(f"{self.option_strings[0]} is blank, as an unset shell variable gives; give a value, or "
                         "leave the option out")
        mark = f"_{self.dest}_given"
        if hasattr(namespace, mark):
            parser.error(f"{self.option_strings[0]} is given more than once; give it once")
        setattr(namespace, mark, True)
        setattr(namespace, self.dest, value)


def object_names(value, option: str, error: type) -> List[str]:
    """The object names in a comma-separated text, or in a list of them; the script and the task both use this.
    None means that the option was not given. Every other value must be complete, so `error` is raised for an
    empty name (an unset variable in "$KEEP,Quote" would purge what it was to keep), for "None" (what CumulusCI
    puts for a $project_config value that is not set), and for a name that is not a plain object name (SOQL reads
    "Account Contact" as Account, and an exclusion of Account would not match)."""
    if value is None:
        return []
    parts = list(value) if isinstance(value, (list, tuple)) else [value]
    if not all(isinstance(part, str) for part in parts):
        raise error(f"{option} must be object names: a comma-separated text, or a list of texts")
    names = [name.strip() for part in parts for name in part.split(",")]
    if not names or "" in names or "None" in names:
        raise error(f"{option} has an empty name (or None), as an unset variable gives; name every object, or "
                    "leave the option out")
    for name in names:
        if not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]*", name):
            raise error(f"{option}: {name!r} is not an object name; separate the names with commas")
    return names


def main(argv: Optional[Sequence[str]] = None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter,
                                allow_abbrev=False)  # --exe must not purge
    p.add_argument("--target-org", action=Once, required=True, help="sf CLI alias or username (not a CCI alias)")
    p.add_argument("--objects", action=Once,
                   help="Comma-separated sObjects to purge; default is every object with a Recycle Bin")
    p.add_argument("--exclude", action=Once,
                   help="Comma-separated sObjects whose own deleted records to keep")
    p.add_argument("--api-version", action=Once, help="API version, e.g. 68.0 (default: org's latest)")
    p.add_argument("--execute", action="store_true", help="Actually purge; without it this only counts")
    args = p.parse_args(argv)

    if requests is None:
        print("ERROR: this script needs the Python package requests. Install it for the Python that runs "
              f"this script: {sys.executable} -m pip install requests", file=sys.stderr)
        return 2
    try:
        objects = object_names(args.objects, "--objects", ValueError)
        exclude = object_names(args.exclude, "--exclude", ValueError)
    except ValueError as exc:
        p.error(str(exc))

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
