#!/usr/bin/env python3
"""
Offline invariants for ValidateCML's per-model validation (``data_dirs``).

    python tests/cci_tasks/test_rlm_cml_validate.py

No org and no CumulusCI install required.

Why this file exists
--------------------
The build previously checked historical reference copies against a single
model's ESC rows instead of validating every imported blob. ``data_dirs`` validates
each directory's own
``blobs/*.ffxblob`` (what ``import_cml`` uploads) against that directory's ESC
rows. The ESC CSVs key rows by ``ExpressionSet.ApiName``, which differs from the
display ``Name`` for models such as "QuantumBit Bundle",
so the model name must come from ``ApiName`` or every association reads as
missing.
"""
import os
import sys
import tempfile
import time
from pathlib import Path

# tests/ itself, for the shared harness (_harness.py).
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.realpath(__file__))))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))

from tasks.rlm_cml import ValidateCML  # noqa: E402


from _harness import Harness  # noqa: E402  (tests/ is on sys.path when run directly)

harness = Harness("rlm cml validate")
check = harness.check


class _Log:
    def __init__(self):
        self.lines = []

    def info(self, msg):
        self.lines.append(msg)

    warning = error = info


def _task(**options):
    t = ValidateCML.__new__(ValidateCML)
    t.options = options
    t.logger = _Log()
    return t


def _model_dir(root, api_name, display_name, tags, blob=True, blob_name=None, body="type Widget;\n"):
    d = os.path.join(root, api_name)
    os.makedirs(os.path.join(d, "blobs"))
    with open(os.path.join(d, "ExpressionSet.csv"), "w") as f:
        f.write("ApiName,Name\n" f"{api_name},{display_name}\n")
    with open(os.path.join(d, "ExpressionSetDefinitionVersion.csv"), "w") as f:
        f.write("DeveloperName,VersionNumber\n" f"{api_name}_V1,1\n")
    with open(os.path.join(d, "ExpressionSetDefinitionContextDefinition.csv"), "w") as f:
        f.write("ContextDefinitionApiName\nRLM_SalesTransactionContext\n")
    # Both name columns, with differing values, as an export can carry: the
    # reader must key rows by ApiName or the display Name hides every row.
    with open(os.path.join(d, "ExpressionSetConstraintObj.csv"), "w") as f:
        f.write("ExpressionSet.ApiName,ExpressionSet.Name,ConstraintModelTag,ConstraintModelTagType\n")
        for tag in tags:
            f.write(f"{api_name},{display_name},{tag},Type\n")
    if blob:
        name = blob_name or f"ESDV_{api_name}_V1.ffxblob"
        with open(os.path.join(d, "blobs", name), "w") as f:
            f.write(body)
    return d


def _raises(fn, needle):
    try:
        fn()
    except Exception as exc:  # TaskOptionsError / CumulusCIFailure, or Exception without CumulusCI
        return needle in str(exc)
    return False


with tempfile.TemporaryDirectory() as root:
    a = _model_dir(root, "ModelA", "Model A", ["Widget"])
    b = _model_dir(root, "ModelB", "ModelB", ["Widget"])

    print("data_dirs validates each directory's own blob against its own rows")
    targets = _task(data_dirs=f"{a},{b}")._collect_targets()
    check("one target per model blob", len(targets) == 2, repr(targets))
    check("each target is checked against its own directory only",
          [t[2] for t in targets] == [[a], [b]], repr(targets))
    check("targets are the .ffxblob files import_cml uploads",
          all(t[0].endswith(".ffxblob") for t in targets), repr(targets))

    # todo 488: data_dirs is a task option, read through requested_names. A YAML list was
    # stringified ("['a', 'b']") and split into paths that do not exist.
    for label, value in (("a list", [a, b]), ("a padded list with a trailing comma", [f" {a} ", f"{b},"]),
                         ("a padded comma string", f" {a} ,, {b} ")):
        targets = _task(data_dirs=value)._collect_targets()
        check(f"data_dirs as {label} gives both models",
              [t[2] for t in targets] == [[a], [b]], repr(targets))
    for value, needle in ((5, "data_dirs must be a comma-separated string"),
                          ([a, None], "data_dirs items must be names"),
                          ([" ", ""], "data_dirs contains no names")):
        check(f"data_dirs {value!r} is refused, naming the option",
              _raises(lambda v=value: _task(data_dirs=v)._collect_targets(), needle))

    print("The model name comes from ApiName, which keys the ESC rows")
    check("ApiName wins over a differing display Name",
          ValidateCML._infer_expression_set_name(targets[0][0], [a]) == "ModelA")
    t = _task(data_dirs=f"{a},{b}")
    t._run_task()
    missing = [line for line in t.logger.lines if "Missing" in line or "not found in CML" in line]
    check("a model whose Name differs from its ApiName reports no false missing associations",
          not missing, repr(missing))

    print("Only the exact blob import_cml uploads is accepted")
    empty = _model_dir(root, "ModelC", "ModelC", ["Widget"], blob=False)
    check("missing blob raises naming the expected file",
          _raises(lambda: _task(data_dirs=empty)._collect_targets(), "ESDV_ModelC_V1.ffxblob"))
    misnamed = _model_dir(root, "ModelD", "ModelD", ["Widget"], blob_name="ESDV_ModelD_V2.ffxblob")
    check("a misnamed blob is rejected, not validated in place of the expected one",
          _raises(lambda: _task(data_dirs=misnamed)._collect_targets(), "not found"))
    stray = _model_dir(root, "ModelE", "ModelE", ["Widget"])
    Path(stray, "blobs", "ESDV_Old_V1.ffxblob").write_text("type Old;\n")
    check("an extra blob beside the expected one is rejected",
          _raises(lambda: _task(data_dirs=stray)._collect_targets(), "Unexpected blob"))

    print("Every CSV import_cml reads must be present, checked before any import")
    no_esc = _model_dir(root, "ModelK", "ModelK", ["Widget"])
    os.remove(os.path.join(no_esc, "ExpressionSetConstraintObj.csv"))
    check("a directory missing its ESC CSV is rejected",
          _raises(lambda: _task(data_dirs=no_esc)._collect_targets(), "ExpressionSetConstraintObj.csv is missing"))
    no_es = _model_dir(root, "ModelL", "ModelL", ["Widget"])
    os.remove(os.path.join(no_es, "ExpressionSet.csv"))
    check("a directory missing ExpressionSet.csv is rejected",
          _raises(lambda: _task(data_dirs=no_es)._collect_targets(), "ExpressionSet.csv is missing"))
    empty_esc = _model_dir(root, "ModelM", "ModelM", [])
    check("an ESC CSV with no rows is rejected",
          _raises(lambda: _task(data_dirs=empty_esc)._collect_targets(), "has no rows"))
    check("problems in a later directory fail before the earlier one is used",
          _raises(lambda: _task(data_dirs=f"{a},{no_esc}")._collect_targets(), "ModelK"))

    print("A structural error fails the task, so it blocks the imports that follow")
    broken = _model_dir(root, "ModelF", "ModelF", ["Widget"], body="type Widget {\n}\n}\n")
    check("an unbalanced brace raises instead of only logging",
          _raises(lambda: _task(data_dirs=broken)._run_task(), "CML validation found errors"))

    print("Braces inside string literals are data, not syntax")
    quoted = _model_dir(root, "ModelG", "ModelG", ["Widget"],
                        body='type Widget {\n    string label = "}";\n    string open = \'{(\';\n}\n')
    t = _task(data_dirs=quoted)
    try:
        t._run_task()
        ok = True
    except Exception as exc:
        ok, t.logger.lines = False, t.logger.lines + [str(exc)]
    check("a brace or paren inside a string literal does not fail validation",
          ok and not any("Unbalanced" in line for line in t.logger.lines), repr(t.logger.lines[-3:]))

    print("Comment markers inside string literals are data, not comments")
    markers = _model_dir(root, "ModelH", "ModelH", ["Widget"], body=(
        'type Widget {\n'
        '    string a = "/*";\n'
        "    string b = '//';\n"
        '    string c = "*/";\n'
        "    string d = '/*';\n"
        '    string e = "esc \\" // still a string";\n'
        '}\n'))
    t = _task(data_dirs=markers)
    try:
        t._run_task()
        ok = True
    except Exception as exc:
        ok, t.logger.lines = False, t.logger.lines + [str(exc)]
    check("//, /* and */ inside either quote style do not start or end a comment",
          ok and not any("Unbalanced" in line for line in t.logger.lines), repr(t.logger.lines[-3:]))

    print("Unbalanced parentheses are errors that fail the task")
    early = _model_dir(root, "ModelI", "ModelI", ["Widget"], body="type Widget {\n    x = 1);\n}\n")
    check("a stray ')' fails validation",
          _raises(lambda: _task(data_dirs=early)._run_task(), "CML validation found errors"))
    unclosed = _model_dir(root, "ModelJ", "ModelJ", ["Widget"],
                          body="type Widget {\n    constraint(foo(\n}\n")
    check("an unclosed '(' at end of file fails validation",
          _raises(lambda: _task(data_dirs=unclosed)._run_task(), "CML validation found errors"))

    print("An expression_set_name override matches by display Name or ApiName")
    for override in ("Model A", "ModelA"):
        t = _task(cml_dir=os.path.dirname(targets[0][0]), data_dir=a, expression_set_name=override)
        t._collect_targets = lambda: [(targets[0][0], "blob", [a])]
        t._run_task()
        miss = [line for line in t.logger.lines if "Missing" in line or "not found in CML" in line]
        check(f"override {override!r} finds the model's associations", not miss, repr(miss))

    print("Standalone .cml validation requires an explicit directory")
    check("no input gives actionable options guidance instead of a deleted-folder lookup",
          _raises(lambda: _task()._collect_targets(), "Specify data_dirs"))
    check("association data alone cannot silently choose historical model files",
          _raises(lambda: _task(data_dir=a)._collect_targets(), "cml_dir"))
    cml_dir = os.path.join(root, "cml")
    os.makedirs(cml_dir)
    Path(cml_dir, "One.cml").write_text("type Widget;\n")
    Path(cml_dir, "notes.txt").write_text("ignored\n")
    legacy = _task(cml_dir=cml_dir, data_dir=a)._collect_targets()
    check("cml_dir .cml files are checked against data_dir",
          legacy == [(os.path.join(cml_dir, "One.cml"), "One.cml", [a])], repr(legacy))
    check("build data_dirs takes precedence over a nonexistent standalone directory",
          _task(data_dirs=a, cml_dir=os.path.join(root, "missing"))._collect_targets()
          == [targets[0]])

print("Asset-sourced relations: the two shapes that refuse owned accounts are warned")


def _asset_issues(body):
    with tempfile.TemporaryDirectory() as d:
        path = os.path.join(d, "m.cml")
        Path(path).write_text(body)
        issues = _task()._validate_file(path)[0]
    return [msg for sev, _, msg in issues if " reads owned " in msg and sev == "warning"]


_PARTS = "type Part;\n"
_ROOT = 'type System {\n    @(sourceContextNode = "Asset", closeRelation = true)\n    relation owned : %s;\n}\n'
found = _asset_issues(_PARTS + "type Conn {\n    string V = \"a\";\n}\n" + _ROOT % "Conn")
check("an unbounded Asset relation to a type with no required children passes", not found, repr(found))
found = _asset_issues(_PARTS + "type Conn {\n}\n" + _ROOT % "Conn[0..10]")
check("an upper bound on an Asset relation is warned with the bound",
      len(found) == 1 and "upper bound of 10" in found[0], repr(found))
found = _asset_issues(_PARTS + "type Conn {\n}\n" + _ROOT % "Conn[1]")
check("a fixed count on an Asset relation is an upper bound too",
      len(found) == 1 and "upper bound of 1" in found[0], repr(found))
found = _asset_issues(_PARTS + "type Gen {\n    relation parts : Part[1];\n    relation opts : Part[0..3];\n}\n"
                      + _ROOT % "Gen")
check("a target with a required child is warned, naming it; an optional child is not",
      len(found) == 1 and "'Gen.parts' (at least 1)" in found[0], repr(found))
found = _asset_issues(_PARTS + "type Base {\n    relation parts : Part[2..9];\n}\ntype Gen : Base {\n}\n"
                      + _ROOT % "Gen")
check("a required child on the target's base type is warned",
      len(found) == 1 and "'Base.parts' (at least 2)" in found[0], repr(found))
found = _asset_issues(_PARTS + "type Gen {\n}\ntype Gen_A : Gen {\n    relation parts : Part[1];\n}\n"
                      + _ROOT % "Gen")
check("a required child on a subtype of the target is warned",
      len(found) == 1 and "'Gen_A.parts' (at least 1)" in found[0], repr(found))
found = _asset_issues(_PARTS + "type Gen {\n    relation parts : Part[1];\n}\n"
                      + 'type System {\n    @(sourceContextNode = "SalesTransaction.SalesTransactionItem")\n'
                      '    relation gens : Gen[0..10];\n}\n')
check("a bounded relation to a type with required children, not from Asset, passes", not found, repr(found))
found = _asset_issues(_PARTS + "type Gen {\n" + "".join(f"    relation r{i} : Part[1];\n" for i in range(5))
                      + "}\n" + _ROOT % "Gen")
check("many required children give one warning that names three and counts the rest",
      len(found) == 1 and "'Gen.r2' (at least 1) and 2 more" in found[0], repr(found))
found = _asset_issues(_PARTS + "type Gen {\n}\ntype Other {\n    relation parts : Part[1];\n}\n" + _ROOT % "Gen")
check("a required child on an unrelated type that follows the target is not charged to it",
      not found, repr(found))
found = _asset_issues(_PARTS + "type Conn {\n}\n"
                      + 'type System {\n    @(sourceContextNode = "Asset") relation owned : Conn[0..10];\n}\n')
check("an annotation on the relation's own line is read",
      len(found) == 1 and "upper bound of 10" in found[0], repr(found))
found = _asset_issues(_PARTS + "type Conn {\n}\n"
                      + 'type System {\n    @(sourceContextNode = "Asset", filterExpression = "a[1] > 0") relation owned : Conn;\n}\n')
check("a bracket inside an annotation is not read as the relation's bound", not found, repr(found))
found = _asset_issues(_PARTS + "type Gen {\n    relation parts : Part[1]; }\n" + _ROOT % "Gen")
check("a relation on the line that closes its type still counts for that type",
      len(found) == 1 and "'Gen.parts' (at least 1)" in found[0], repr(found))
found = _asset_issues(_PARTS + "type Gen {\n}\nrelation stray : Part[1];\n" + _ROOT % "Gen")
check("a relation outside any type is not charged to the type before it", not found, repr(found))
found = _asset_issues(_PARTS + "@(split = true) type Gen {\n    relation parts : Part[1];\n}\n" + _ROOT % "Gen")
check("a type with an annotation on its own line keeps its relations",
      len(found) == 1 and "'Gen.parts' (at least 1)" in found[0], repr(found))
found = _asset_issues(_PARTS + "type A : B {\n}\ntype B : A {\n}\n" + _ROOT % "A")
check("an inheritance cycle ends", not found, repr(found))
found = _asset_issues(_PARTS + "type Conn {\n}\n"
                      + "type System {\n    @(sourceContextNode = 'Asset')\n    relation owned : Conn[0..10];\n}\n")
check("a single-quoted source is read", len(found) == 1, repr(found))
repo = Path(__file__).resolve().parent.parent.parent
blobs = sorted(repo.glob("datasets/constraints/*/*/blobs/*.ffxblob"))
check("the tracked models are found", len(blobs) >= 4, repr(blobs))
for blob in blobs:
    issues = _task()._validate_file(str(blob))[0]
    hits = [msg for _, _, msg in issues if " reads owned " in msg]
    check(f"{blob.parent.parent.name}: no Asset relation warning", not hits, repr(hits))

gen_blob = next(b for b in blobs if b.parent.parent.name == "genSet")
gen_text = gen_blob.read_text(encoding="utf-8")
bad_text = gen_text.replace("relation assetVoltages : VoltageConnection", "relation assetVoltages : GeneratorSet")
check("the shipped genSet text has the Asset relation this check reads", bad_text != gen_text)
found = _asset_issues(bad_text)
check("retyping the shipped Asset relation to the generator type (the measured refusal) is warned",
      len(found) == 1 and "'assetVoltages'" in found[0], repr(found))

print("Inline annotation prefixes match without exponential backtracking (CodeQL py/redos)")
from tasks.rlm_cml import CONSTRAINT_LINE_RE, EXTERN_RE, FIELD_RE, RELATION_RE, TYPE_RE  # noqa: E402

two = '@(contextPath = "SalesTransaction.Qty") @(virtual = "true") '
m = EXTERN_RE.match(two + "extern int Qty = 1;")
check("extern after two inline annotations still parses",
      m is not None and m.groups() == ("int", "Qty", "= 1"), repr(m and m.groups()))
m = FIELD_RE.match("  " + two + 'string Fuel = "Hydrogen (H2)";')
check("field after inline annotations keeps its parenthesised default",
      m is not None and m.groups() == ("string", "Fuel", '"Hydrogen (H2)"'), repr(m and m.groups()))
m = CONSTRAINT_LINE_RE.match(two + "constraint(Qty > 0);")
check("constraint after inline annotations still parses",
      m is not None and m.group(1) == "constraint", repr(m and m.groups()))
check("a bare annotation line is not mistaken for a declaration",
      not any(r.match('@(defaultValue = "x")') for r in (EXTERN_RE, FIELD_RE, CONSTRAINT_LINE_RE)))
# 28 stacked annotations and no declaration: the old repeated group took ~12s here (time
# grows ~16x per four more), so it fails this bound instead of hanging the suite. The fixed
# pattern takes microseconds, so a one-second bound cannot flake.
hostile = "@(" + ")@(" * 28 + ")"
for name, rx in (("EXTERN_RE", EXTERN_RE), ("FIELD_RE", FIELD_RE),
                 ("CONSTRAINT_LINE_RE", CONSTRAINT_LINE_RE), ("RELATION_RE", RELATION_RE), ("TYPE_RE", TYPE_RE)):
    started = time.monotonic()
    rx.match(hostile)
    elapsed = time.monotonic() - started
    check(f"{name} rejects 28 stacked annotations in under a second",
          elapsed < 1.0, f"{elapsed:.2f}s")

sys.exit(harness.finish())
