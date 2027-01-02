#!/usr/bin/env python3
"""Offline test for skills/constraint-models/scripts/cml_tool.py (no org, no sf CLI).

Run:  python tests/skills/constraint-models/test_cml_tool.py
"""

import functools
import os
import sys
from pathlib import Path

SKILL = Path(__file__).resolve().parents[3] / "skills" / "constraint-models"
sys.path.insert(0, str(SKILL / "scripts"))
import cml_tool  # noqa: E402


class FakeTransport:
    """Records every mutating call; answers the reads push_model never makes."""

    def __init__(self):
        self.calls = []

    def connect(self, method, path, body=None, **kw):
        self.calls.append((method, path, body))
        return {"success": True}

    def soql(self, query):
        return [{"IsActive": True}]

    def sobject(self, method, sobject, record_id=None, body=None, **kw):
        self.calls.append((method, f"{sobject}/{record_id}", sorted(body)))
        return {}


def _restores_the_tool(test):
    """The test replaces functions of the tool; put them back, so that the others run the real ones."""
    @functools.wraps(test)
    def run():
        saved = dict(vars(cml_tool))
        try:
            test()
        finally:
            vars(cml_tool).update(saved)
    return run


@_restores_the_tool
def test_cml_tool():
    rep = cml_tool.size_report("a" * 600 + "é", 1000)  # é is two bytes
    assert rep["bytes"] == 602 and rep["percent"] == 60.2 and not rep["over"], rep
    assert cml_tool.size_report("a" * 11, 10)["over"]

    model = b'message("a & b", "x");'
    stored = {"text": model.decode()}
    cml_tool.read_model = lambda t, v: stored["text"]  # the blob read, stubbed offline
    t = FakeTransport()
    version = {"Id": "V", "ExpressionSetId": "E", "IsActive": True, "_esdv": "D"}
    cml_tool.push_model(t, version, model)
    order = [c[0] + " " + c[1] for c in t.calls]
    assert order == ["PATCH industries/constraints/E/versions/V",
                     "PATCH ExpressionSetDefinitionVersion/D",
                     "PATCH industries/constraints/E/versions/V"], order
    assert t.calls[0][2] == {"status": "Inactive"} and t.calls[2][2] == {"status": "Active"}

    # A deactivation answered 200 with success false must stop before the blob is written.
    class Refusing(FakeTransport):
        def connect(self, method, path, body=None, **kw):
            super().connect(method, path, body)
            return {"success": False}
    r = Refusing()
    try:
        cml_tool.push_model(r, version, model)
    except cml_tool.SfRestError:
        pass
    else:
        raise AssertionError("failed deactivation accepted")
    assert len(r.calls) == 1, r.calls

    # A read that comes back HTML-escaped (the Connect GET does this) must fail the push.
    stored["text"] = model.decode().replace("&", "&amp;").replace('"', "&quot;")
    try:
        cml_tool.push_model(FakeTransport(), version, model)
    except cml_tool.SfRestError:
        pass
    else:
        raise AssertionError("escaped read-back accepted")

    # The backup is written for an active version and never overwritten for an inactive one
    # (the rerun after a failed activation, when the stored blob is the bad new model).
    import tempfile
    prev = Path(tempfile.mkdtemp()) / "m.cml.previous"
    stored["text"] = "old model"
    assert cml_tool.save_previous(FakeTransport(), {"IsActive": True}, prev) == prev
    stored["text"] = "bad new model"
    assert cml_tool.save_previous(FakeTransport(), {"IsActive": False}, prev) is None
    assert prev.read_text() == "old model"

    # A full confirmed push: the backup holds the old text because the blob is read before the PATCH.
    import argparse
    class T(FakeTransport):
        def sobject(self, method, sobject, record_id=None, body=None, **kw):
            stored["text"] = model.decode()
            return super().sobject(method, sobject, record_id, body)
    stored["text"] = "old model"
    cml_tool.constraint_versions = lambda t, api=None: [
        {"Id": "V", "ExpressionSetId": "E", "ApiName": "A", "VersionNumber": 1, "IsActive": True}]
    cml_tool.esdv_id = lambda t, v: "D"
    mf = Path(tempfile.mkdtemp()) / "m.cml"
    mf.write_bytes(model)
    cml_tool.cmd_push(T(), argparse.Namespace(api_name="A", file=str(mf), limit=None, confirm=True))
    assert Path(str(mf) + ".previous").read_text() == "old model"

    # Org-unique identifiers carry the prefix, so a second scaffold with a new prefix does not collide.
    class Recording(FakeTransport):
        def sobject(self, method, sobject, record_id=None, body=None, **kw):
            self.calls.append((sobject, body))
            return {"success": True, "id": "X"}

        def soql(self, query):
            return [{"Id": "Y"}]
    rec = Recording()
    spec = {"prefix": "P 1", "attrs": [{"dev": "Size", "values": ["S"]}],
            "products": [{"name": "Kit", "tag": "Kit"}]}
    cml_tool._build(rec, spec, {"attrs": {}, "products": {}, "esc": {}}, "PB", "CTX", "PSM")
    body = {o: b for o, b in rec.calls}
    ad = body["AttributeDefinition"]
    assert (ad["Name"], ad["DeveloperName"], ad["Code"]) == ("P 1_Size", "P_1_Size", "P 1_Size"), ad
    assert body["Product2"]["ProductCode"] == "P 1_Kit", body["Product2"]

    # A component relation also gets a group, a ProductRelatedComponent and a Port row tagged with the relation name.
    class Numbered(Recording):
        n = 0

        def sobject(self, method, sobject, record_id=None, body=None, **kw):
            Numbered.n += 1
            self.calls.append((sobject, body))
            return {"success": True, "id": f"{sobject}#{Numbered.n}"}
    rec = Numbered()
    spec = {"prefix": "P", "attrs": [{"dev": "Size", "values": ["S"]}],
            "products": [{"name": "Kit", "tag": "Kit", "components": [
                {"child": "Part", "relation": "parts"}, {"child": "Spare", "relation": "spares"}]},
                         {"name": "Part", "tag": "Part"}, {"name": "Spare", "tag": "Spare"}]}
    ids = {"attrs": {}, "products": {}, "esc": {}, "ports": {}, "groups": {}, "components": {}}
    cml_tool._build(rec, spec, ids, "PB", "CTX", "PSM", "REL")
    order = [o for o, b in rec.calls if o in ("ProductComponentGroup", "ProductRelatedComponent")]
    assert order == ["ProductComponentGroup", "ProductRelatedComponent", "ProductRelatedComponent"], order
    esc = [b for o, b in rec.calls if o == "ExpressionSetConstraintObj"]
    assert [b["ConstraintModelTagType"] for b in esc] == ["Type", "Type", "Type", "Port", "Port"], esc
    prc = [b for o, b in rec.calls if o == "ProductRelatedComponent"]
    assert "Name" not in prc[0] and prc[0]["ProductComponentGroupId"] == ids["groups"]["Kit"], prc[0]
    assert prc[0]["ParentProductId"] == ids["products"]["Kit"], prc[0]
    # Each relation keeps its own Port row, pointing at its own PRC.
    assert sorted(ids["ports"]) == ["Kit.parts.Part", "Kit.spares.Spare"], ids["ports"]
    assert [b["ReferenceObjectId"] for b in esc[3:]] == [ids["components"]["Kit.parts.Part"], ids["components"]["Kit.spares.Spare"]]
    assert len(set(ids["components"].values())) == 2 and all(v.startswith("ProductRelatedComponent#") for v in ids["components"].values())
    # A missing relationship type fails before any create call.
    class NoType(Numbered):
        def soql(self, query):
            return [] if "ProductRelationshipType" in query else [{"Id": "Y"}]
    nt = NoType()
    import argparse
    import json as _json
    import tempfile
    with tempfile.TemporaryDirectory() as td:
        sp = Path(td) / "spec.json"
        sp.write_text(_json.dumps(spec))
        try:
            cml_tool.cmd_scaffold(nt, argparse.Namespace(spec=str(sp), confirm=True, out=None))
        except cml_tool.SfRestError:
            pass
        else:
            raise AssertionError("missing relationship type accepted")
    assert nt.calls == [], nt.calls

    class NoTypeNoPsm(NoType):
        def soql(self, query):
            return [] if ("ProductRelationshipType" in query or "ProductSellingModel" in query) else [{"Id": "Y"}]
    np_ = NoTypeNoPsm()
    with tempfile.TemporaryDirectory() as td:
        sp = Path(td) / "spec.json"
        sp.write_text(_json.dumps(spec))
        try:
            cml_tool.cmd_scaffold(np_, argparse.Namespace(spec=str(sp), confirm=True, out=None))
        except cml_tool.SfRestError:
            pass
        else:
            raise AssertionError("missing relationship type accepted")
    assert np_.calls == [], np_.calls
    guard = Numbered()
    try:
        cml_tool._build(guard, spec, {"attrs": {}, "products": {}, "esc": {}}, "PB", "CTX", "PSM")
    except cml_tool.SfRestError:
        pass
    else:
        raise AssertionError("_build accepted components without rel")
    assert guard.calls == [], guard.calls
    plain = Recording()
    cml_tool._build(plain, {"prefix": "P", "attrs": [{"dev": "A", "values": ["S"]}],
                            "products": [{"name": "K", "tag": "K"}]},
                    {"attrs": {}, "products": {}, "esc": {}, "ports": {}, "groups": {}, "components": {}}, "PB", "CTX", "PSM")
    assert not [o for o, b in plain.calls if o == "ProductRelatedComponent"]

    for bad in ({"prefix": "p", "attrs": [{"dev": "A", "values": ["v"]}], "products": [{"name": "n", "tag": "t", "components": [{"child": "zz", "relation": "r"}]}]},
                {"prefix": "p", "attrs": [{"dev": "A", "values": ["v"]}], "products": [{"name": "n", "tag": "t", "components": [{"child": "n", "relation": "r"}]}]},
                {"prefix": "p", "attrs": [{"dev": "A", "values": ["v"]}], "products": [{"name": "n", "tag": "t", "components": [{"child": "m"}]}, {"name": "m", "tag": "u"}]},
                {"prefix": "p", "attrs": [{"dev": "A", "values": ["v"]}], "products": [{"name": "n", "tag": "t", "components": [{"child": "m", "relation": "r"}, {"child": "m", "relation": "r"}]}, {"name": "m", "tag": "u"}]},
                {"prefix": "p", "attrs": [{"dev": "A", "values": ["v"]}], "products": [{"name": "n", "tag": "t", "components": [{"child": "m", "relation": "r"}, {"child": "k", "relation": "r"}]}, {"name": "m", "tag": "u"}, {"name": "k", "tag": "v"}]},
                {"prefix": "p", "attrs": [{"dev": "A", "values": ["v"]}], "products": [{"name": "n", "tag": "t", "components": [{"child": ["m"], "relation": "r"}]}, {"name": "m", "tag": "u"}]},
                {"prefix": "p", "attrs": [{"dev": "A", "values": ["v"]}], "products": [{"name": "n", "tag": "t", "components": [{"child": {"a": 1}, "relation": "r"}]}, {"name": "m", "tag": "u"}]},
                {"prefix": "p", "attrs": [{"dev": "A", "values": ["v"]}], "products": [{"name": "n", "tag": "t", "components": [{"child": "m", "relation": "r.x"}]}, {"name": "m", "tag": "u"}]},
                {"prefix": "p", "attrs": [{"dev": "A", "values": ["v"]}], "products": [{"name": "n.y", "tag": "t", "components": [{"child": "m", "relation": "r"}]}, {"name": "m", "tag": "u"}]},
                {"prefix": "p", "attrs": [{"dev": "A", "values": ["v"]}], "products": [{"name": "n", "tag": "t", "components": [{"child": "m.z", "relation": "r"}]}, {"name": "m.z", "tag": "u"}]},
                {"prefix": "p", "attrs": [{"dev": "A", "values": ["v"]}], "products": [{"name": "n", "tag": "t", "components": [{"child": "m", "relation": "r"}]}, {"name": "m", "tag": "u", "components": [{"child": "n", "relation": "q"}]}]},
                {"prefix": "p", "attrs": [{"dev": "A", "values": ["v"]}], "products": [{"name": "n", "tag": "t", "components": [{"child": "m", "relation": "r"}]}, {"name": "m", "tag": "u", "components": [{"child": "k", "relation": "q"}]}, {"name": "k", "tag": "v", "components": [{"child": "n", "relation": "q"}]}]},
                {"prefix": "p", "attrs": [{"dev": "A", "values": ["v"]}], "products": [{"name": "n", "tag": "t", "components": None}]},
                {"prefix": "p", "attrs": [{"dev": "A", "values": ["v"]}], "products": [{"name": "n", "tag": "t", "components": ["m"]}]},
                {"prefix": "p", "attrs": [{"dev": "A", "values": ["v"]}], "products": [{"name": ["n"], "tag": "t"}]},
                {"prefix": "p", "attrs": [{"dev": "A", "values": ["v"]}], "products": [{"name": 5, "tag": "t"}]},
                {"prefix": "p", "attrs": [{"dev": "A", "values": ["v"]}], "products": [{"name": "n", "tag": "t"}, {"name": "n", "tag": "u"}]},
                {"prefix": "p", "attrs": [{"dev": "A", "values": ["v"]}], "products": ["x"]},
                {"prefix": "p", "attrs": ["a"], "products": [{"name": "n", "tag": "t"}]},
                {"prefix": "p", "attrs": [{"dev": "A", "values": ["v"]}, {"dev": "A", "values": ["w"]}], "products": [{"name": "n", "tag": "t"}]},
                {"prefix": "593", "attrs": [{"dev": "A", "values": ["v"]}], "products": [{"name": "n", "tag": "t"}]},
                {"prefix": "!!", "attrs": [{"dev": "A", "values": ["v"]}], "products": [{"name": "n", "tag": "t"}]},
                {"prefix": 5, "attrs": [{"dev": "A", "values": ["v"]}], "products": [{"name": "n", "tag": "t"}]},
                {"prefix": "p", "attrs": [{"dev": "Color Name", "values": ["v"]}], "products": [{"name": "n", "tag": "t"}]},
                {"prefix": "p", "attrs": [{"dev": "Size_", "values": ["v"]}], "products": [{"name": "n", "tag": "t"}]},
                {"prefix": "p", "attrs": [{"dev": "A__B", "values": ["v"]}], "products": [{"name": "n", "tag": "t"}]},
                {"prefix": "p", "attrs": [{"dev": ["A"], "values": ["v"]}], "products": [{"name": "n", "tag": "t"}]},
                {"prefix": "p", "attrs": [{"dev": "A", "values": []}], "products": [{"name": "n", "tag": "t"}]},
                {"prefix": "p", "attrs": [{"dev": "A", "values": "abc"}], "products": [{"name": "n", "tag": "t"}]},
                {"prefix": "p", "attrs": [{"dev": "A", "values": [""]}], "products": [{"name": "n", "tag": "t"}]},
                {"prefix": "p", "attrs": [{"dev": "A", "values": [1]}], "products": [{"name": "n", "tag": "t"}]},
                {"prefix": "p", "attrs": [{"dev": "A", "values": ["v"]}], "products": [{"name": "n", "tag": "t", "overrides": ["A"]}]},
                {"prefix": "p", "attrs": [{"dev": "A", "values": ["v"]}], "products": [{"name": "n", "tag": "t", "overrides": {"A": 1}}]},
                {"prefix": "p", "attrs": [{"dev": "A", "values": ["v"]}], "products": [{"name": "n", "tag": "t", "overrides": {"Z": {}}}]},
                {"prefix": "p", "attrs": [{"dev": "Size", "values": ["v"]}, {"dev": "size", "values": ["v"]}], "products": [{"name": "n", "tag": "t"}]},
                {}):
        try:
            cml_tool.validate_spec(bad)
        except cml_tool.SfRestError:
            continue
        raise AssertionError(f"spec accepted: {bad}")

    # Cycle check: stacked diamonds finish fast and are accepted; a cycle behind them is refused.
    import time
    t0 = time.time()
    cml_tool.validate_spec(_diamonds(25))
    assert time.time() - t0 < 2, "cycle check too slow"
    try:
        cml_tool.validate_spec(_diamonds(25, cycle=True))
    except cml_tool.SfRestError:
        pass
    else:
        raise AssertionError("cycle behind diamonds accepted")


def _diamonds(n, cycle=False):
    """Top -> (A1, B1); every Ai and Bi -> (A{i+1}, B{i+1}): 2**n paths to the bottom."""
    def prod(name, kids):
        return {"name": name, "tag": name, "components": [{"child": k, "relation": f"r{j}"} for j, k in enumerate(kids)]}
    prods = [prod("Top", ["A1", "B1"])]
    for i in range(1, n):
        for c in "AB":
            prods.append(prod(f"{c}{i}", [f"A{i+1}", f"B{i+1}"]))
    for c in "AB":
        prods.append(prod(f"{c}{n}", ["Top"] if cycle and c == "A" else []))
    return {"prefix": "p", "attrs": [{"dev": "A", "values": ["v"]}], "products": prods}


def test_validate_spec_round7_refusals():
    def spec(products=None, attrs=None):
        return {"prefix": "p", "attrs": attrs or [{"dev": "A", "values": ["v"]}],
                "products": products or [{"name": "n", "tag": "t"}]}

    def comp(**c):
        return spec([{"name": "n", "tag": "t", "components": [dict({"child": "m", "relation": "r"}, **c)]},
                     {"name": "m", "tag": "u"}])
    bad = [comp(relation=r) for r in ("my parts", "9-x", " ", "a.b", "a\n")]
    bad += [comp(min=1), comp(component="x"),
            spec(attrs=[{"dev": "A\n", "values": ["v"]}]),
            spec([{"name": "n", "tag": 5}]), spec([{"name": "n", "tag": ["x"]}]), spec([{"name": "n", "tag": ""}]),
            spec([{"name": "Kit", "tag": "t"}, {"name": "kit", "tag": "u"}])]
    for b in bad:
        try:
            cml_tool.validate_spec(b)
        except cml_tool.SfRestError:
            continue
        raise AssertionError(f"spec accepted: {b}")
    cml_tool.validate_spec(comp(relation="_my_parts2"))


def test_scaffold_component_rows_and_preview():
    import argparse
    import json as _json
    import tempfile

    class Strict(FakeTransport):
        n = 0

        def soql(self, query):
            if "ProductRelationshipType" in query:
                assert "Name = 'Bundle to Bundle Component Relationship'" in query, query
                return [{"Id": "REL_ID"}]
            return [{"Id": "Y"}]

        def sobject(self, method, sobject, record_id=None, body=None, **kw):
            Strict.n += 1
            self.calls.append((sobject, body))
            return {"success": True, "id": f"{sobject}#{Strict.n}"}

        def connect(self, method, path, body=None, **kw):
            assert (method, path) == ("GET", "sobjects/AttributePicklist/describe"), (method, path)
            return {"fields": []}
    spec = {"prefix": "P", "attrs": [{"dev": "Size", "values": ["S"]}],
            "products": [{"name": "Kit", "tag": "Kit", "components": [
                {"child": "Part", "relation": "parts"}, {"child": "Spare", "relation": "spares"}]},
                         {"name": "Part", "tag": "Part"}, {"name": "Spare", "tag": "Spare"}]}
    with tempfile.TemporaryDirectory() as td:
        sp = Path(td) / "spec.json"
        sp.write_text(_json.dumps(spec))
        import contextlib
        import io
        pv = Strict()
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            cml_tool.cmd_scaffold(pv, argparse.Namespace(spec=str(sp), confirm=False, out=None))
        assert pv.calls == []
        assert "1 component groups, 2 related components and 2 Port rows" in err.getvalue(), err.getvalue()
        t = Strict()
        with contextlib.redirect_stdout(io.StringIO()):
            cml_tool.cmd_scaffold(t, argparse.Namespace(spec=str(sp), confirm=True, out=str(Path(td) / "ids.json")))
        saved = _json.loads((Path(td) / "ids.json").read_text())
    rows = {}
    for o, b in t.calls:
        rows.setdefault(o, []).append(b)
    prod_ids, prcs, es_id = {}, {}, None
    n = Strict.n - len(t.calls)
    for o, b in t.calls:
        n += 1
        if o == "Product2":
            prod_ids[b["Name"]] = f"Product2#{n}"
        if o == "ExpressionSet":
            es_id = f"ExpressionSet#{n}"
        if o == "ProductComponentGroup":
            grp = (b, f"ProductComponentGroup#{n}")
        if o == "ProductRelatedComponent":
            prcs[b["ChildProductId"]] = (b, f"ProductRelatedComponent#{n}")
    assert len(rows["ProductComponentGroup"]) == 1 and len(prcs) == 2
    assert grp[0]["ParentProductId"] == prod_ids["Kit"] and grp[0]["MaxBundleComponents"] == 2, grp
    assert grp[0]["Code"] == "P_Kit_Group" and grp[0]["Name"] == "P Kit Group", grp
    assert grp[0]["MinBundleComponents"] == 0 and grp[0]["Sequence"] == 1, grp
    for child, rel in (("Part", "parts"), ("Spare", "spares")):
        prc = prcs[prod_ids[child]]
        assert (prc[0]["Quantity"], prc[0]["IsComponentRequired"], prc[0]["IsDefaultComponent"],
                prc[0]["IsQuantityEditable"], prc[0]["DoesBundlePriceIncludeChild"]) == (1, False, False, True, False), prc
        assert prc[0]["ParentProductId"] == prod_ids["Kit"], prc
        assert prc[0]["ProductRelationshipTypeId"] == "REL_ID" and prc[0]["ProductComponentGroupId"] == grp[1], prc
        port = [b for b in rows["ExpressionSetConstraintObj"]
                if b["ConstraintModelTagType"] == "Port" and b["ReferenceObjectId"] == prc[1]]
        assert saved["components"][f"Kit.{rel}.{child}"] == prc[1], saved
        assert saved["ports"][f"Kit.{rel}.{child}"].startswith("ExpressionSetConstraintObj#"), saved
        assert len(port) == 1 and port[0]["ConstraintModelTag"] == rel and port[0]["ExpressionSetId"] == es_id, port
    assert all(b["ExpressionSetId"] == es_id for b in rows["ExpressionSetConstraintObj"])


def test_validate_spec_round8_refusals():
    base = {"prefix": "p", "attrs": [{"dev": "A", "values": ["v", "w"]}], "products": [{"name": "n", "tag": "t"}]}

    def mod(**top):
        return dict(base, **top)

    def prod(**p):
        return mod(products=[dict({"name": "n", "tag": "t"}, **p)])

    def attr(**a):
        return mod(attrs=[dict({"dev": "A", "values": ["v", "w"]}, **a)])
    T, N = "identifier", "whitespace"
    bad = [(mod(extra=1), "unknown keys"), (mod(contxt="x"), "unknown keys"), (mod(context=5), "'context'"),
           (mod(context=""), "'context'"), (mod(prefix=" p"), N), (mod(prefix="p\n"), N),
           (mod(prefix="p\u2028"), N), (mod(prefix="p\x85"), N),
           (mod(prefix="p\x9fq"), N), (prod(name="p\u2028q"), N), (attr(values=["a\u2029b"]), N),
           (attr(label="a\x85b"), N),
           (mod(attrs="x"), "must be lists"), (mod(products="x"), "must be lists"), ([], "JSON object"),
           (prod(component=[]), "unknown keys"), (prod(colour=1), "unknown keys"),
           (attr(lable="x"), "unknown keys"), (attr(label=5), N), (attr(label=" x"), N),
           (attr(required="yes"), "required"), (attr(default="zz"), "default"), (attr(default=5), "default"),
           (attr(values=["v", "v"]), "unique"), (attr(values=["v", "V"]), "unique"),
           (attr(values=["v\n"]), N), (attr(values=[" v"]), N),
           (prod(price="x"), "price"), (prod(price=True), "price"), (prod(price=-1), "price"),
           (prod(price=float("nan")), "price"), (prod(price=1e15), "1e15"),
           (prod(overrides={"A": {"requird": True}}), "unknown keys"),
           (prod(overrides={"A": {"required": "y"}}), "required"),
           (prod(overrides={"A": {"default": "zz"}}), "default"),
           (prod(name="A\n"), N), (prod(name=" "), N), (prod(name=" A"), N), (prod(name="A\tB"), N),
           (prod(tag="T\n"), T), (prod(tag="my kit"), T), (prod(tag="9k"), T), (prod(tag="Total"), "reserved"),
           (prod(tag="t\u00e9"), T),
           (mod(products=[{"name": "A", "tag": "t"}, {"name": "A ", "tag": "u"}]), N)]
    comps = [{"name": "n", "tag": "t"}, {"name": "m", "tag": "u"}]
    bad += [(mod(products=[dict(comps[0], components=[{"child": "m", "relation": "9x"}]), comps[1]]), T),
            (mod(products=[dict(comps[0], components=[{"child": "m", "relation": "total"}]), comps[1]]), "reserved"),
            (mod(products=[dict(comps[0], components=[{"child": "m", "relation": "r"}, {"child": "k", "relation": "R"}]),
                           comps[1], {"name": "k", "tag": "v"}]), "ignoring case"),
            (mod(products=[dict(comps[0], components=[{"child": "m", "relation": "Total"}]), comps[1]]), "reserved"),
            (mod(context=" "), N), (mod(context="A\n"), N), (prod(name="A\u200b"), N), (attr(values=["v", "\u00ad"]), N),
            (attr(label="L\u200bM"), N), (attr(values=["Stra\u00dfe", "STRASSE"]), "unique"),
            (mod(products=[{"name": "Stra\u00dfe", "tag": "t"}, {"name": "STRASSE", "tag": "u"}]), "unique")]
    for b, fragment in bad:
        try:
            cml_tool.validate_spec(b)
        except cml_tool.SfRestError as e:
            assert fragment in str(e), (fragment, str(e), b)
            continue
        raise AssertionError(f"spec accepted: {b}")
    # The price bound: 0 and the largest integer under 1e15 are accepted.
    cml_tool.validate_spec(prod(price=0))
    cml_tool.validate_spec(prod(price=999_999_999_999_999))
    # Tags may be shared by products on purpose (shipped data does this).
    cml_tool.validate_spec(mod(products=[{"name": "A", "tag": "t"}, {"name": "B", "tag": "t"}]))
    cml_tool.validate_spec(mod(context="Ctx", attrs=[{"dev": "A", "values": ["v"], "default": "v", "label": "L",
                                                      "required": True}],
                               products=[{"name": "My Kit", "tag": "K_1", "price": 12.5,
                                          "overrides": {"A": {"default": "v", "required": False}}}]))


def test_bad_spec_writes_and_reads_nothing():
    import argparse
    import json as _json
    import tempfile

    class Watch(FakeTransport):
        def __init__(self):
            super().__init__()
            self.queries = []

        def soql(self, query):
            self.queries.append(query)
            return [{"Id": "Y"}]

        def sobject(self, method, sobject, record_id=None, body=None, **kw):
            self.calls.append((sobject, body))
            return {"success": True, "id": "X"}
    bad = {"prefix": "593", "attrs": [{"dev": "A", "values": ["v"]}], "products": [{"name": "n", "tag": "t"}]}
    with tempfile.TemporaryDirectory() as td:
        sp = Path(td) / "spec.json"
        sp.write_text(_json.dumps(bad))
        for confirm in (True, False):
            w = Watch()
            try:
                cml_tool.cmd_scaffold(w, argparse.Namespace(spec=str(sp), confirm=confirm, out=None))
            except cml_tool.InputFileError:
                pass
            else:
                raise AssertionError(f"bad spec accepted (confirm={confirm})")
            assert w.calls == [] and w.queries == [], (confirm, w.calls, w.queries)


def test_validate_spec_accepts_realistic_specs():
    import json
    cml_tool.validate_spec(json.loads((SKILL / "assets" / "example-spec.json").read_text()))
    cml_tool.validate_spec({"prefix": "P 1", "attrs": [{"dev": "Size", "values": ["S"]}],
                            "products": [{"name": "Kit", "tag": "Kit"}]})
    cml_tool.validate_spec({"prefix": "p", "attrs": [{"dev": "Color2", "values": ["S"]}],
                            "products": [{"name": "Kit", "tag": "Kit"}]})


ACTIVE = {"Id": "V", "ApiName": "M_V1", "VersionNumber": 1, "IsActive": True, "ExpressionSetId": "E",
          "ExpressionSet": {"ApiName": "M"}}


def _run(argv, answer, requests=None):
    """main() with only the `sf` process replaced: its exit code, output, errors, and the method of each call.

    `answer(method, path)` gives (return code, standard output), or raises. A list given as `requests` gets
    (method, path, body text) of each call.
    """
    import contextlib
    import io
    import subprocess
    from unittest import mock
    sent, out, err = [], io.StringIO(), io.StringIO()

    def sf(command, **kw):
        method = command[command.index("-X") + 1] if "-X" in command else "GET"
        assert command[0] == "sf" and command[command.index("--target-org") + 1] == "some-org", command
        sent.append(method)
        if requests is not None:
            requests.append((method, command[4], kw.get("input")))
        code, text = answer(method, command[4])
        return subprocess.CompletedProcess(command, code, text, "" if text else "No authorization information found")

    with mock.patch("subprocess.run", sf), contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        try:
            rc = cml_tool.main(argv)
        except SystemExit as exc:
            rc = exc.code
    return rc, out.getvalue(), err.getvalue(), sent


def _rows(*rows):
    import json
    return 0, json.dumps({"records": list(rows), "done": True})


def _commands(td):
    """Each command that calls the org, with files that it can read."""
    import json
    model, spec = Path(td) / "m.cml", Path(td) / "spec.json"
    model.write_text("type LineItem;\n")
    spec.write_text(json.dumps({"prefix": "P", "attrs": [{"dev": "A", "values": ["v"]}],
                                "products": [{"name": "K", "tag": "K"}]}))
    push = ["push", "--target-org", "some-org", "--api-name", "M", "--file", str(model)]
    return (["size", "--target-org", "some-org"], push, [*push, "--confirm"],
            ["scaffold", "--target-org", "some-org", "--spec", str(spec), "--confirm"])


def test_no_sf_or_no_sign_in_exits_2_and_a_refused_call_1():
    import tempfile

    def no_sf(method, path):
        raise FileNotFoundError("sf")

    cases = ((no_sf, 2), (lambda m, p: (1, ""), 2), (lambda m, p: (1, '[{"errorCode": "INVALID_SESSION_ID"}]'), 2),
             (lambda m, p: (1, '[{"errorCode": "INVALID_FIELD"}]'), 1))
    with tempfile.TemporaryDirectory() as td:
        for argv in _commands(td):
            for answer, expected in cases:
                rc, out, err, sent = _run(argv, answer)
                assert (rc, out, sent) == (expected, "", ["GET"]), (argv, expected, rc, out, sent)
                assert err.startswith("Org: some-org\n"), err


def test_a_sign_in_lost_after_a_write_exits_1():
    import tempfile

    def lost_after_a_write():
        state = {"wrote": False}

        def answer(method, path):
            state["wrote"] = state["wrote"] or method != "GET"
            if state["wrote"]:
                return 1, ""
            return (0, "old text\n") if path.endswith("/ConstraintModel") else _rows(ACTIVE)
        return answer

    with tempfile.TemporaryDirectory() as td:
        for argv in _commands(td)[2:]:
            rc, _, _, sent = _run(argv, lost_after_a_write())
            assert rc == 1 and "GET" != sent[-1], (argv, rc, sent)
        # The sign-in can also go at the read of the model itself, which is not a call of the transport.
        rc, _, _, sent = _run(_commands(td)[0], lambda m, p: (1, "") if p.endswith("/ConstraintModel") else _rows(ACTIVE))
        assert (rc, sent) == (2, ["GET"] * 3), (rc, sent)
        expired = 1, '[{"errorCode": "INVALID_SESSION_ID"}]'
        rc, _, _, _ = _run(_commands(td)[0], lambda m, p: expired if p.endswith("/ConstraintModel") else _rows(ACTIVE))
        assert rc == 2, rc


def test_a_file_that_cannot_be_used_exits_2_before_any_call():
    import tempfile
    with tempfile.TemporaryDirectory() as td:
        latin, broken = Path(td) / "latin.cml", Path(td) / "broken.json"
        latin.write_bytes(b"\xff\xfe")
        broken.write_text("{")
        for name, option, extra in (("push", "--file", ["--api-name", "M"]), ("scaffold", "--spec", [])):
            for path in (Path(td) / "none", Path(td), latin, *([broken] if name == "scaffold" else [])):
                rc, out, err, sent = _run([name, "--target-org", "some-org", *extra, option, str(path), "--confirm"], None)
                assert (rc, out, sent) == (2, "", []) and str(path) in err, (name, path, rc, err, sent)


def test_a_spec_with_errors_exits_2_before_any_call():
    import tempfile
    with tempfile.TemporaryDirectory() as td:
        argv = _commands(td)[3]
        (Path(td) / "spec.json").write_text('{"prefix": "P", "attrs": [], "products": []}')
        for options in (argv, argv[:-1]):
            rc, out, err, sent = _run(options, None)
            assert (rc, out, sent) == (2, "", []) and "needs a non-empty 'attrs'" in err, (options, rc, err, sent)


def test_an_out_file_without_permission_stops_scaffold_before_any_call():
    import os
    import tempfile
    if os.geteuid() == 0:  # root may write anywhere
        return
    with tempfile.TemporaryDirectory() as td:
        argv, folder = _commands(td)[3], Path(td) / "locked"
        folder.mkdir()
        folder.chmod(0o555)
        try:
            rc, out, err, sent = _run([*argv, "--out", str(folder / "ids.json")], None)
        finally:
            folder.chmod(0o755)
        assert (rc, out, sent) == (2, "", []) and "ids.json: no permission" in err, (rc, err, sent)


def test_an_out_file_that_exists_keeps_the_ids_of_the_earlier_run():
    import tempfile
    with tempfile.TemporaryDirectory() as td:
        argv, kept = _commands(td)[3], Path(td) / "ids.json"
        kept.write_text("old")
        for path in (kept, Path(td) / "spec.json"):
            before = path.read_text()
            rc, out, err, sent = _run([*argv, "--out", str(path)], None)
            assert (rc, out, sent) == (2, "", []) and f"{path}: it exists" in err, (path, rc, err, sent)
            assert path.read_text() == before, path


def test_a_file_that_fails_to_be_written_exits_2_before_a_write_and_1_after():
    import json
    import tempfile
    from unittest import mock

    def org(method, path):
        if method != "GET":
            return 0, json.dumps({"id": "X", "success": True})
        return (0, "old text\n") if path.endswith("/ConstraintModel") else _rows(ACTIVE)

    def full(self, text):
        raise OSError(28, "No space left on device")

    with tempfile.TemporaryDirectory() as td:
        _, _, push, scaffold = _commands(td)
        with mock.patch.object(Path, "write_text", full):
            rc, _, err, sent = _run(push, org)  # the copy of the old model
            assert rc == 2 and "No space left" in err and set(sent) == {"GET"}, (rc, err, sent)
            rc, _, err, sent = _run([*scaffold, "--out", str(Path(td) / "ids.json")], org)
            assert rc == 1 and "No space left" in err and "POST" in sent, (rc, err, sent)


def test_an_out_file_in_no_folder_stops_scaffold_before_any_call():
    import tempfile
    with tempfile.TemporaryDirectory() as td:
        argv = _commands(td)[3]
        for path in (Path(td) / "none" / "ids.json", Path(td)):
            for options in (argv, argv[:-1]):  # with --confirm, and the preview
                rc, out, err, sent = _run([*options, "--out", str(path)], None)
                assert (rc, out, sent) == (2, "", []) and f"cannot write {path}: it needs a file name in a folder" in err, (options, rc, err)


def _scaffold_with(argv, fields):
    """`scaffold` against an org whose AttributePicklist has these fields: _run's result, and (method, path, body)s."""
    import json

    def answer(method, path):
        if method == "GET":
            return (0, json.dumps({"fields": fields})) if path.endswith("/describe") else _rows({"Id": "Y"})
        return 0, json.dumps({"id": "X", "success": True})

    requests = []
    return _run(argv, answer, requests), requests


NAME = {"name": "Name", "createable": True, "length": 80}
CODE = {"name": "Code", "createable": True, "length": 255}


def test_scaffold_sends_a_picklist_code_only_where_the_org_has_the_field():
    import tempfile
    without = '{"Name": "P A", "DataType": "Text", "Status": "Active"}'  # the whole body, as it always was
    others = []
    with tempfile.TemporaryDirectory() as td:
        for fields, body in (([NAME], without), ([NAME, {**CODE, "createable": False}], without),
                             ([NAME, CODE], without[:-1] + ', "Code": "P_A"}')):
            (rc, _, err, sent), requests = _scaffold_with(_commands(td)[3], fields)
            assert rc == 0, err
            described = [i for i, r in enumerate(requests) if r[1].endswith("/sobjects/AttributePicklist/describe")]
            assert len(described) == 1 and described[0] < sent.index("POST"), sent
            created = [(p.rsplit("/", 1)[1], b) for m, p, b in requests if m == "POST"]
            assert [b for o, b in created if o == "AttributePicklist"] == [body], (fields, created)
            others.append([c for c in created if c[0] != "AttributePicklist"])
    assert others[0] == others[1] == others[2] and others[0], others


def test_a_picklist_code_too_long_for_the_org_stops_scaffold_before_any_write():
    import tempfile
    with tempfile.TemporaryDirectory() as td:
        argv = _commands(td)[3]  # its code is P_A
        (rc, _, err, sent), _ = _scaffold_with(argv, [NAME, {**CODE, "length": 3}])
        assert rc == 0 and "POST" in sent, (rc, err)
        (rc, out, err, sent), _ = _scaffold_with(argv, [NAME, {**CODE, "length": 2}])
        assert (rc, out) == (2, "") and "POST" not in sent, (rc, out, sent)
        assert "P_A" in err and "at most 2" in err, err


def test_size_says_when_the_org_has_no_such_model():
    size = ["size", "--target-org", "some-org"]
    rc, out, err, sent = _run([*size, "--api-name", "NOPE"], lambda m, p: _rows())
    assert (rc, out, sent) == (1, "", ["GET"]) and "no constraint model named NOPE" in err, (rc, out, err, sent)
    rc, out, err, _ = _run(size, lambda m, p: _rows())  # an org without any model is no failure
    assert (rc, out) == (0, "") and "no constraint model" not in err, (rc, out, err)


def test_one_org_is_named():
    for argv, text in ((["size"], "required: --target-org"), (["size", "--target-org", " "], "--target-org is blank"),
                       (["size", "--target-org", "some-org", "--target", "other"], "--target-org is given more than once")):
        rc, _, err, sent = _run(argv, None)
        assert (rc, sent) == (2, []) and text in err, (argv, rc, err)


# tests/ itself, for the shared harness (_harness.py).
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.realpath(__file__)))))
from _harness import Harness  # noqa: E402


if __name__ == "__main__":
    sys.exit(Harness("cml tool").run_tests(globals()))
