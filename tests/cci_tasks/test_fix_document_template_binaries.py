#!/usr/bin/env python3
"""
Offline checks for tasks/rlm_docgen.py (FixDocumentTemplateBinaries).

    python tests/cci_tasks/test_fix_document_template_binaries.py

No org and no CumulusCI install needed: the org is faked. The behaviours pinned:
a rerun uploads nothing when the latest ContentVersion already has the .dt file's MD5,
a .dt file the task cannot match to a template fails the run instead of being skipped,
and an upload whose stored checksum does not read back as the file's MD5 fails the run.
"""
import base64
import hashlib
import os
import importlib.util
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

REPO = Path(__file__).resolve().parent.parent.parent
# tests/ itself, for the shared harness (_harness.py).
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.realpath(__file__))))
sys.path.insert(0, str(REPO))

_spec = importlib.util.spec_from_file_location("_rlm_test_docgen", REPO / "tasks" / "rlm_docgen.py")
mod = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(mod)

from _harness import Harness  # noqa: E402

harness = Harness("fix_document_template_binaries")
check = harness.check

META = '<DocumentTemplate xmlns="http://soap.sforce.com/2006/04/metadata"><name>{}</name></DocumentTemplate>'


class FakeSf:
    """Answers the task's four queries; records ContentVersion creates."""

    def __init__(self, docs, checksums, store_bytes=None):
        self.store_bytes = store_bytes or {}  # ContentDocument Id -> bytes stored instead of the upload (None = no version)
        self.docs = docs  # template title -> ContentDocument Id (absent = none in the library)
        self.checksums = checksums  # ContentDocument Id -> latest Checksum
        self.created = []
        self.queries = []
        self.ContentVersion = SimpleNamespace(create=self._create)

    def query(self, soql):
        self.queries.append(soql)
        if "FROM ContentWorkspace " in soql:
            return {"records": [{"Id": "058LIB"}]}
        if "FROM ContentDocument " in soql:
            for title, doc in self.docs.items():
                if f"Title = '{title}'" in soql:
                    return {"records": [{"Id": doc, "CreatedDate": "x"}]}
            return {"records": []}
        if "FROM ContentVersion " in soql:
            for doc, checksum in self.checksums.items():
                if f"ContentDocumentId = '{doc}'" in soql and "IsLatest = true" in soql:
                    return {"records": [{"Checksum": checksum}]}
            return {"records": []}
        raise AssertionError(soql)

    def _create(self, body):
        self.created.append(body)
        doc = body["ContentDocumentId"]
        stored = self.store_bytes.get(doc, base64.b64decode(body["VersionData"]))
        if stored is None:
            self.checksums.pop(doc, None)
        else:
            self.checksums[doc] = hashlib.md5(stored).hexdigest()
        return {"id": "068NEW"}


def make_task(tmp, sf):
    task = mod.FixDocumentTemplateBinaries.__new__(mod.FixDocumentTemplateBinaries)
    task.options = {"templates_dir": str(tmp)}
    task.logger = MagicMock()
    task.sf = sf
    return task


def run(task):
    try:
        task._run_task()
    except Exception as exc:  # noqa: BLE001 -- the failure is what is checked
        return exc
    return None


def write_template(tmp, stem, name, data, meta=True):
    (tmp / f"{stem}.dt").write_bytes(data)
    if meta:
        (tmp / f"{stem}.dt-meta.xml").write_text(META.format(name))
    return hashlib.md5(data).hexdigest()


print("\n[1] a matching latest checksum uploads nothing")
with tempfile.TemporaryDirectory() as d:
    tmp = Path(d)
    md5 = write_template(tmp, "A", "TplA", b"binary-a")
    sf = FakeSf({"TplA": "069A"}, {"069A": md5})
    err = run(make_task(tmp, sf))
    check("no error", err is None, repr(err))
    check("no ContentVersion created", sf.created == [], sf.created)

print("\n[2] a differing latest checksum uploads once")
with tempfile.TemporaryDirectory() as d:
    tmp = Path(d)
    write_template(tmp, "A", "TplA", b"binary-a")
    sf = FakeSf({"TplA": "069A"}, {"069A": "0" * 32})
    err = run(make_task(tmp, sf))
    check("no error", err is None, repr(err))
    check("one ContentVersion for the document", len(sf.created) == 1
          and sf.created[0]["ContentDocumentId"] == "069A", sf.created)

print("\n[3] a missing .dt-meta.xml fails the run after the other templates are handled")
with tempfile.TemporaryDirectory() as d:
    tmp = Path(d)
    write_template(tmp, "A", "TplA", b"binary-a", meta=False)
    write_template(tmp, "B", "TplB", b"binary-b")
    sf = FakeSf({"TplB": "069B"}, {"069B": "0" * 32})
    err = run(make_task(tmp, sf))
    check("raises", isinstance(err, mod.CumulusCIException), repr(err))
    check("names the file", err is not None and "A.dt" in str(err), repr(err))
    check("the other template is still fixed", len(sf.created) == 1
          and sf.created[0]["ContentDocumentId"] == "069B", sf.created)

print("\n[4] a template with no ContentDocument in the library fails the run")
with tempfile.TemporaryDirectory() as d:
    tmp = Path(d)
    write_template(tmp, "A", "TplA", b"binary-a")
    sf = FakeSf({}, {})
    err = run(make_task(tmp, sf))
    check("raises", isinstance(err, mod.CumulusCIException), repr(err))
    check("names the template", err is not None and "TplA" in str(err), repr(err))
    check("nothing uploaded", sf.created == [], sf.created)

print("\n[5] a meta file with no <name> fails the run")
with tempfile.TemporaryDirectory() as d:
    tmp = Path(d)
    (tmp / "A.dt").write_bytes(b"x")
    (tmp / "A.dt-meta.xml").write_text("<DocumentTemplate/>")
    err = run(make_task(tmp, FakeSf({}, {})))
    check("raises, naming the missing <name>", isinstance(err, mod.CumulusCIException)
          and "no <name>" in str(err), repr(err))

print("\n[6] an upload whose stored checksum differs fails the run after the other templates")
with tempfile.TemporaryDirectory() as d:
    tmp = Path(d)
    write_template(tmp, "A", "TplA", b"binary-a")
    md5_b = write_template(tmp, "B", "TplB", b"binary-b")
    sf = FakeSf({"TplA": "069A", "TplB": "069B"}, {"069A": "0" * 32, "069B": "0" * 32},
                store_bytes={"069A": b"something-else"})
    err = run(make_task(tmp, sf))
    check("raises the end-of-run summary", isinstance(err, mod.CumulusCIException)
          and str(err).startswith("DocumentTemplate binaries not fixed or not verified for:"), repr(err))
    check("names the file and the mismatch", err is not None and "A.dt" in str(err)
          and "does not match" in str(err), repr(err))
    check("the other template is still uploaded and verified",
          [c["ContentDocumentId"] for c in sf.created] == ["069A", "069B"]
          and sf.checksums["069B"] == md5_b, sf.created)

print("\n[7] an upload with no latest ContentVersion afterwards fails the run")
with tempfile.TemporaryDirectory() as d:
    tmp = Path(d)
    write_template(tmp, "A", "TplA", b"binary-a")
    sf = FakeSf({"TplA": "069A"}, {"069A": "0" * 32}, store_bytes={"069A": None})
    err = run(make_task(tmp, sf))
    check("raises the end-of-run summary, saying no version was found",
          isinstance(err, mod.CumulusCIException)
          and str(err).startswith("DocumentTemplate binaries not fixed or not verified for:")
          and "no latest ContentVersion found" in str(err), repr(err))

print("\n[8] an absent, empty or template-less directory fails the run, naming the path")
with tempfile.TemporaryDirectory() as d:
    base = Path(d)
    missing = base / "no-such-dir"
    empty = base / "empty"
    empty.mkdir()
    only_temp = base / "temp-only"
    only_temp.mkdir()
    (only_temp / "~$A.dt").write_bytes(b"x")
    (only_temp / "A.dt-meta.xml").write_text(META.format("TplA"))
    for label, path in (("absent", missing), ("empty", empty), ("no usable .dt", only_temp)):
        sf = FakeSf({}, {})
        task = make_task(path, sf)
        err = run(task)
        check(f"{label}: raises", isinstance(err, mod.CumulusCIException), repr(err))
        check(f"{label}: names the path", err is not None and str(path) in str(err), repr(err))
        check(f"{label}: nothing uploaded", sf.created == [], sf.created)
        check(f"{label}: no org query made", sf.queries == [], sf.queries)

print("\n[9] every .dt of the manufacturing bundle is matched by its template name")
bundle = REPO / "unpackaged/post_manufacturing_docgen/documentTemplates"
names = {"RLM_MFG_Price_Contract": "069P", "RLM_MFG_Sales_Proposal_Document": "069S"}
sf = FakeSf(names, {"069P": hashlib.md5((bundle / "RLM_MFG_Price_Contract_1.dt").read_bytes()).hexdigest(), "069S": "0" * 32})
err = run(make_task(bundle, sf))
check("no error", err is None, repr(err))
check("only the differing file is uploaded, to its own document",
      [c["ContentDocumentId"] for c in sf.created] == ["069S"], [c["ContentDocumentId"] for c in sf.created])

sys.exit(harness.finish())
