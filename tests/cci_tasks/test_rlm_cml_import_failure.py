#!/usr/bin/env python3
"""
Offline invariants for ImportCML's failure reporting.

    python tests/cci_tasks/test_rlm_cml_import_failure.py

No org and no CumulusCI install required.

Why this file exists
--------------------
``ImportCML`` calls ``create_record()`` inline as it walks the ESC list, so any
failure part-way leaves the org holding the rows that already succeeded plus the
entire previous generation (step 6, which deletes the old rows, only runs on a
clean pass). There were two ways to fail and they behaved very differently:

A. A reference will not resolve -- ``unresolved_tags`` is non-empty, and the task
   raised. But it raised *before* the step-6 warning, so the operator was never
   told the org had been left holding a mix.

B. ``create_record()`` returned ``None`` while every reference resolved --
   ``import_failed`` was True but ``unresolved_tags`` was empty, so the
   ``if unresolved_tags:`` raise never fired. Execution fell through, the
   ConstraintModel blob uploaded over a partial ESC set, "Import complete" was
   logged, and the task returned **exit 0**. ``prepare_constraints`` runs this
   task, so a build went green carrying a partial constraint model.

B is the dangerous one: a partial apply reported as success. It is the
"reporting without failing" class from REVIEW.md. Both paths now converge on
``describe_esc_import_failure``; a truthy detail means "fail, and do not upload
the blob".

These assert on the decision, not on an exit code -- the old behaviour exited 0,
so an exit-code test would have passed against the bug.
"""
import json
import os
import sys
import tempfile
import types
from pathlib import Path

# tests/ itself, for the shared harness (_harness.py).
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.realpath(__file__))))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))

from tasks import rlm_cml  # noqa: E402
from tasks.rlm_cml import (  # noqa: E402
    MAX_INLINE_UNRESOLVED_TAGS,
    ImportCML,
    describe_esc_import_failure,
)


from _harness import Harness  # noqa: E402  (tests/ is on sys.path when run directly)

harness = Harness("rlm cml import failure")
check = harness.check


print("A successful import reports nothing")
detail, overflow = describe_esc_import_failure(False, [], 57, 57)
check("clean pass yields an empty detail", detail == "", repr(detail))
check("clean pass yields no overflow list", overflow is None, repr(overflow))
# import_failed False dominates: even if a caller passed stray tags, a successful
# run must not be reported as a failure.
detail, _ = describe_esc_import_failure(False, ["StrayTag (Type)"], 57, 57)
check("import_failed=False wins over stray tags", detail == "", repr(detail))

print()
print("Mode A -- an unresolved reference")
detail, overflow = describe_esc_import_failure(
    True, ["QuantumBitDatabaseTokenCommitBounded (Port)"], 57, 56
)
check("reports the unresolved count", "1 ESC association(s) could not be resolved" in detail, detail)
check("names the offending tag", "QuantumBitDatabaseTokenCommitBounded (Port)" in detail, detail)
check("points at the usual cause (qb-pcm)", "qb-pcm" in detail, detail)
check("no overflow list below the cap", overflow is None, repr(overflow))

# Duplicate tags are deduped -- the same tag can appear once per failing row.
detail, _ = describe_esc_import_failure(True, ["Dup (Type)", "Dup (Type)", "Dup (Type)"], 10, 7)
check("duplicate tags are deduped", detail.startswith("1 ESC association(s)"), detail[:60])

print()
print(f"Mode A -- more than {MAX_INLINE_UNRESOLVED_TAGS} unresolved tags truncate")
many = [f"Tag{i:02d} (Type)" for i in range(MAX_INLINE_UNRESOLVED_TAGS + 5)]
detail, overflow = describe_esc_import_failure(True, many, 57, 40)
check("counts every unique tag", f"{len(many)} ESC association(s)" in detail, detail[:70])
check("truncates the inline list", "and 5 more (see log above)" in detail, detail)
check("returns the full list for separate logging", overflow == sorted(many), repr(overflow)[:80])
check(
    "inline list is capped",
    detail.count("(Type)") == MAX_INLINE_UNRESOLVED_TAGS,
    f"found {detail.count('(Type)')}",
)

print()
print("Mode B -- create_record failed while every reference resolved")
# THE REGRESSION THIS FILE EXISTS FOR: this combination used to return success.
detail, overflow = describe_esc_import_failure(True, [], 57, 55)
check("mode B is reported as a failure at all", detail != "", "empty detail == silent partial apply")
check("reports how many rows failed", "2 of 57 ESC record(s) failed" in detail, detail)
check("points at the create errors in the log", "Failed to create ExpressionSetConstraintObj" in detail, detail)
check(
    "distinguishes it from a data-matching problem",
    "API/validation/limit failure" in detail,
    detail,
)
check("does not blame qb-pcm", "qb-pcm" not in detail, detail)
check("no overflow list for mode B", overflow is None, repr(overflow))

# A single failed row still fails.
detail, _ = describe_esc_import_failure(True, [], 57, 56)
check("a single failed create still fails", "1 of 57 ESC record(s) failed" in detail, detail)

# Nothing created at all.
detail, _ = describe_esc_import_failure(True, [], 57, 0)
check("total create failure reports all rows", "57 of 57 ESC record(s) failed" in detail, detail)

print()
print("Mode A takes precedence when both signals are present")
detail, _ = describe_esc_import_failure(True, ["Unresolved (Port)"], 57, 40)
check(
    "unresolved references are reported over create failures",
    "could not be resolved" in detail and "failed to be created" not in detail,
    detail,
)

print()
print("=" * 70)
print("SAFETY BEHAVIOUR -- _finalize_esc_import (steps 6-7)")
print("=" * 70)
print("""
The checks above exercise only the message formatter. On their own they would
still pass if _run_task stopped raising, or uploaded the blob before raising --
which is the very behaviour this change exists to guarantee. These drive the
real step 6-7 sequence against a stub and assert on what it *did*.
""".strip())
print()


class _Recorder:
    """Minimal stand-in for the parts of CMLBaseTask that touch an org."""

    def __init__(self):
        self.deleted = []
        self.uploaded = []
        self.logger = self
        self.messages = []

    # logger surface
    def info(self, msg, *a):
        self.messages.append(("info", str(msg) % a if a else str(msg)))

    def warning(self, msg, *a):
        self.messages.append(("warning", str(msg) % a if a else str(msg)))

    def error(self, msg, *a):
        self.messages.append(("error", str(msg) % a if a else str(msg)))

    # org surface
    def delete_record(self, obj, record_id):
        self.deleted.append((obj, record_id))
        return True

    def upload_blob(self, obj, record_id, field, path):
        self.uploaded.append((obj, record_id, field, path))
        return True


#: Holds the model file the esdv below names, so a run that gets to step 7 uploads it.
_BLOB_TMP = tempfile.TemporaryDirectory()
BLOB_DIR = Path(_BLOB_TMP.name)
ESDV_ROW = {"DeveloperName": "QuantumBitComplete_V1", "VersionNumber": "1"}
(BLOB_DIR / rlm_cml.expected_blob_filename(ESDV_ROW)).write_text("type A;\n")


def run_finalize(**overrides):
    """Drive ImportCML._finalize_esc_import against a recorder. Returns (rec, raised)."""
    rec = _Recorder()
    kwargs = dict(
        import_failed=False,
        unresolved_tags=[],
        esc_total=57,
        created_count=57,
        existing_esc_ids=["1JE000000000001", "1JE000000000002"],
        dry_run=False,
        esdv=ESDV_ROW,
        devname="QuantumBitComplete_V1",
        blob_dir=str(BLOB_DIR),
        esdv_id="9QB000000000001",
    )
    kwargs.update(overrides)
    raised = None
    try:
        ImportCML._finalize_esc_import(rec, **kwargs)
    except Exception as exc:  # noqa: BLE001 -- the type is asserted by the caller
        raised = exc
    return rec, raised


def reached_blob_step(rec):
    """True if execution got as far as step 7."""
    return bool(rec.uploaded)


print("Success -- deletes the old rows and proceeds to the blob step")
rec, raised = run_finalize()
check("does not raise", raised is None, repr(raised))
check("deletes every old ESC row", len(rec.deleted) == 2, repr(rec.deleted))
check("reaches the blob upload step", reached_blob_step(rec))
check("logs Import complete", any("Import complete" in m for _, m in rec.messages))

print()
print("Mode B -- create failure with every reference resolved (THE regression)")
rec, raised = run_finalize(import_failed=True, unresolved_tags=[], created_count=55)
check(
    "RAISES -- this path used to fall through and exit 0",
    raised is not None,
    "no exception == the original defect",
)
check("raises CumulusCIFailure", type(raised).__name__ in ("CumulusCIFailure", "Exception"), type(raised).__name__)
check("does NOT upload the blob", not rec.uploaded, repr(rec.uploaded))
check(
    "does NOT reach the blob step at all",
    not reached_blob_step(rec),
    "execution continued past the raise",
)
check("does NOT delete the old rows", not rec.deleted, repr(rec.deleted))
check(
    "warns that the org was left holding both generations",
    any("skipping deletion of old ESC records" in m for lvl, m in rec.messages if lvl == "warning"),
    repr(rec.messages),
)
check("explains the create failure", "failed to be created" in str(raised), str(raised)[:90])
check("says the blob was not uploaded", "NOT uploaded" in str(raised), str(raised)[:90])
check("tells the operator to re-run", "re-run" in str(raised), str(raised)[:90])

print()
print("Mode A -- an unresolved reference")
rec, raised = run_finalize(
    import_failed=True, unresolved_tags=["somethingport (Port)"], created_count=29
)
check("raises", raised is not None)
check("does NOT upload the blob", not rec.uploaded, repr(rec.uploaded))
check("does NOT reach the blob step", not reached_blob_step(rec))
check("does NOT delete the old rows", not rec.deleted, repr(rec.deleted))
check(
    "warns BEFORE raising -- mode A never used to show this",
    any("skipping deletion of old ESC records" in m for lvl, m in rec.messages if lvl == "warning"),
    repr(rec.messages),
)
check("explains the unresolved reference", "could not be resolved" in str(raised), str(raised)[:90])

print()
print("Overflow tags are logged separately, not just truncated into the message")
many = [f"Tag{i:02d} (Type)" for i in range(MAX_INLINE_UNRESOLVED_TAGS + 3)]
rec, raised = run_finalize(import_failed=True, unresolved_tags=many, created_count=10)
check(
    "full tag list reaches the log",
    any("Full unresolved tag list" in m for lvl, m in rec.messages if lvl == "error"),
    repr([m for lvl, m in rec.messages if lvl == "error"])[:120],
)

print()
print("Dry run -- reports without raising and without writing")
rec, raised = run_finalize(import_failed=True, unresolved_tags=["x (Port)"], dry_run=True)
check("does NOT raise on a dry run", raised is None, repr(raised))
check("does NOT upload", not rec.uploaded, repr(rec.uploaded))
check("does NOT delete", not rec.deleted, repr(rec.deleted))
check(
    "logs the failure at error level",
    any(lvl == "error" for lvl, _ in rec.messages),
    repr(rec.messages),
)
check(
    "does not claim the org was changed",
    any("nothing was written" in m for _, m in rec.messages),
    repr(rec.messages),
)
check(
    "does not emit the real-org 'skipping deletion' warning",
    not any("skipping deletion" in m for _, m in rec.messages),
    repr(rec.messages),
)

print()
print("A successful dry run still skips the destructive steps")
rec, raised = run_finalize(dry_run=True)
check("no raise", raised is None, repr(raised))
check("deletes nothing", not rec.deleted, repr(rec.deleted))
check("uploads nothing", not rec.uploaded, repr(rec.uploaded))

print()
print("=" * 70)
print("WHOLE RUN -- _run_task against a fake org that refuses one request")
print("=" * 70)
print("""
Every one of these used to log an error (or nothing) and return, so CumulusCI
reported the step as passed. A build then went on without the constraint model.
""".strip())
print()

ESDV_ID, ESDCD_ID, SET_ID, BLOB_TEXT = "9QB01", "11O01", "9QL01", "type A;\n"


class _Response:
    def __init__(self, status_code, body=None):
        self.status_code = status_code
        self._body = body
        self.text = json.dumps(body)

    def json(self):
        return self._body


class _FakeOrg:
    """Stands in for `requests` in tasks.rlm_cml: answers by object, records every write.

    `refuse` holds (method, object) pairs answered with HTTP 400, "next" for the second page of a
    query; `absent` holds objects whose query finds no row.
    """

    ROWS = {
        "ExpressionSet": [{"Id": SET_ID}],
        "ExpressionSetDefinitionVersion": [{"Id": ESDV_ID}],
        "ContextDefinition": [{"Id": "11O00"}],
        "ExpressionSetDefinition": [{"Id": "9QA01"}],
        "ExpressionSetDefinitionContextDefinition": [{"Id": ESDCD_ID}],
        "ExpressionSetConstraintObj": [{"Id": "1JEold1"}, {"Id": "1JEold2"}],
        "Product2": [{"Id": "01tnew", "Name": "Alpha"}],
    }

    def __init__(self, refuse=(), absent=()):
        self.refuse, self.absent, self.writes = set(refuse), set(absent), []

    def get(self, url, headers=None, params=None):
        if params is None:
            return _Response(400, [{"errorCode": "INVALID_QUERY_LOCATOR"}])
        obj = params["q"].split(" FROM ")[1].split()[0]
        if ("next", obj) in self.refuse:
            return _Response(200, {"done": False, "records": self.ROWS[obj], "nextRecordsUrl": "/next"})
        if ("get", obj) in self.refuse:
            return _Response(400, [{"errorCode": "SERVER_UNAVAILABLE"}])
        return _Response(200, {"done": True, "records": [] if obj in self.absent else self.ROWS.get(obj, [])})

    def _write(self, method, url, body=None):
        obj = url.split("/sobjects/")[1].split("/")[0]
        if method == "patch" and "ConstraintModel" in (body or {}):
            obj = "ConstraintModel"
        self.writes.append((method, obj))
        if (method, obj) in self.refuse:
            return _Response(400, [{"errorCode": "FIELD_INTEGRITY_EXCEPTION"}])
        return _Response(201 if method == "post" else 204, {"id": "new01"})

    def post(self, url, headers=None, json=None):
        return self._write("post", url, json)

    def patch(self, url, headers=None, json=None):
        return self._write("patch", url, json)

    def delete(self, url, headers=None):
        return self._write("delete", url)


def write_dataset(folder, *, blob=True, context="Ctx"):
    """A one-product constraint dataset in the shape export_cml writes."""
    files = {
        "ExpressionSet.csv": "Id,ApiName,Name,UsageType\n9QLsrc,Alpha,Alpha,Constraint\n",
        "ExpressionSetDefinitionVersion.csv": "DeveloperName,VersionNumber\nAlpha_V1,1\n",
        "ExpressionSetDefinitionContextDefinition.csv": f"Id,ContextDefinitionApiName\n11Osrc,{context}\n",
        "ExpressionSetConstraintObj.csv":
            "Id,ReferenceObjectId,ConstraintModelTag,ConstraintModelTagType\n1JEsrc,01tsrc,A,Type\n",
        "Product2.csv": "Id,Name\n01tsrc,Alpha\n",
    }
    for name, text in files.items():
        (folder / name).write_text(text)
    if blob:
        (folder / "blobs").mkdir()
        (folder / "blobs" / rlm_cml.expected_blob_filename(
            {"DeveloperName": "Alpha_V1", "VersionNumber": "1"})).write_text(BLOB_TEXT)


def run_import(*, refuse=(), absent=(), dry_run=False, **dataset):
    """Run ImportCML._run_task on a temp dataset. Returns (org, recorder, raised)."""
    org, rec = _FakeOrg(refuse, absent), _Recorder()
    task = ImportCML.__new__(ImportCML)
    task.logger = rec
    task.org_config = types.SimpleNamespace(access_token="t", instance_url="https://example.my.salesforce.com")
    task.project_config = types.SimpleNamespace(project__package__api_version="68.0")
    saved, raised = rlm_cml.requests, None
    with tempfile.TemporaryDirectory() as tmp:
        write_dataset(Path(tmp), **dataset)
        task.options = {"data_dir": tmp, "dry_run": dry_run}
        rlm_cml.requests = org
        try:
            task._run_task()
        except Exception as exc:  # noqa: BLE001 -- the message is asserted by the caller
            raised = exc
        finally:
            rlm_cml.requests = saved
    return org, rec, raised


def said(rec, text):
    return any(text in m for _, m in rec.messages)


UPLOAD = ("patch", "ConstraintModel")
DELETE = ("delete", "ExpressionSetConstraintObj")

print("The unharmed run writes everything in order")
org, rec, raised = run_import()
check("does not raise", raised is None, repr(raised))
check("set, context link, new row, old rows, then the model text", org.writes == [
    ("patch", "ExpressionSet"), ("patch", "ExpressionSetDefinitionContextDefinition"),
    ("post", "ExpressionSetConstraintObj"), DELETE, DELETE, UPLOAD], repr(org.writes))
check("logs Import complete", said(rec, "Import complete"), repr(rec.messages))

print()
print("What the dataset or the org lacks is found before the first write")
for label, kwargs, needle in (
    ("no model file", dict(blob=False), "ESDV_Alpha_V1.ffxblob"),
    ("no context definition name", dict(context=""), "ContextDefinitionApiName"),
    ("a context definition the org lacks", dict(absent=["ContextDefinition"]), "'Ctx'"),
):
    org, rec, raised = run_import(**kwargs)
    check(f"{label}: raises", raised is not None, "returned as if imported")
    check(f"{label}: names what is missing", needle in str(raised), str(raised))
    check(f"{label}: names the model", "Alpha" in str(raised), str(raised))
    check(f"{label}: writes nothing", org.writes == [], repr(org.writes))

print()
print("A refused write, or a record the first write should have made, stops the run there")
for label, kwargs, last in (
    ("set update refused", dict(refuse=[("patch", "ExpressionSet")]), ("patch", "ExpressionSet")),
    ("set create refused", dict(absent=["ExpressionSet"], refuse=[("post", "ExpressionSet")]),
     ("post", "ExpressionSet")),
    ("no version after the set was written", dict(absent=["ExpressionSetDefinitionVersion"]),
     ("patch", "ExpressionSet")),
    ("no definition after the set was written", dict(absent=["ExpressionSetDefinition"]),
     ("patch", "ExpressionSet")),
    ("context link update refused", dict(refuse=[("patch", "ExpressionSetDefinitionContextDefinition")]),
     ("patch", "ExpressionSetDefinitionContextDefinition")),
    ("context link create refused",
     dict(absent=["ExpressionSetDefinitionContextDefinition"],
          refuse=[("post", "ExpressionSetDefinitionContextDefinition")]),
     ("post", "ExpressionSetDefinitionContextDefinition")),
    ("old rows not deleted", dict(refuse=[DELETE]), DELETE),
    ("model text refused", dict(refuse=[UPLOAD]), UPLOAD),
):
    org, rec, raised = run_import(**kwargs)
    check(f"{label}: raises", raised is not None, "returned as if imported")
    check(f"{label}: names the model", "Alpha" in str(raised), str(raised))
    check(f"{label}: nothing is written after it", bool(org.writes) and org.writes[-1] == last, repr(org.writes))
    check(f"{label}: does not log Import complete", not said(rec, "Import complete"), repr(rec.messages[-2:]))

print()
print("A failed read is not an empty answer")
for obj in ("ExpressionSet", "ContextDefinition", "ExpressionSetConstraintObj", "Product2"):
    org, rec, raised = run_import(refuse=[("get", obj)])
    check(f"{obj} read refused: raises", raised is not None, "read as 'no rows'")
    check(f"{obj} read refused: says the query failed", "query" in str(raised).lower(), str(raised))
    check(f"{obj} read refused: no row deleted, no model text", not {DELETE, UPLOAD} & set(org.writes),
          repr(org.writes))

org, rec, raised = run_import(refuse=[("next", "ExpressionSetConstraintObj")])
check("a refused second page: raises", raised is not None, "a part of the old rows read as all of them")
check("a refused second page: no row deleted, no model text", not {DELETE, UPLOAD} & set(org.writes),
      repr(org.writes))

print()
print("A dry run reports the same faults, raises on none and writes nothing")
for label, kwargs in (
    ("nothing wrong", {}),
    ("no model file", dict(blob=False)),
    ("no context definition name", dict(context="")),
    ("no context definition", dict(absent=["ContextDefinition"])),
    ("a new org, no set yet", dict(absent=["ExpressionSet", "ExpressionSetDefinitionVersion"])),
    ("a failed read", dict(refuse=[("get", "ExpressionSetConstraintObj")])),
):
    org, rec, raised = run_import(dry_run=True, **kwargs)
    check(f"dry run, {label}: does not raise", raised is None, repr(raised))
    check(f"dry run, {label}: writes nothing", org.writes == [], repr(org.writes))
    check(f"dry run, {label}: does not log Import complete", not said(rec, "Import complete"), repr(rec.messages))
    if kwargs:
        check(f"dry run, {label}: logs it", any(lvl in ("error", "warning") for lvl, _ in rec.messages),
              repr(rec.messages))

_, rec, _ = run_import(dry_run=True, absent=["ExpressionSet", "ExpressionSetDefinitionVersion"])
check("dry run, a new org: does not say a real run would fail", not said(rec, "cannot be imported"),
      repr(rec.messages))

sys.exit(harness.finish())
