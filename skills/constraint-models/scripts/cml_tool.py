#!/usr/bin/env python3
"""CML helper CLI: report model size, push a model, scaffold a test model.

Every request goes through the ``sf`` CLI (no access token is handled).
``--target-org`` is the SF CLI alias or username, never the CCI alias.
Shipped models (``datasets/constraints/``) go through the CCI tasks
(``import_cml`` and ``prepare_constraints``); this tool is for everything else:
measuring a model, cycling a one-off model, and building a disposable catalog
plus constraint model for an experiment. ``<skill_dir>`` is the folder of the
``constraint-models`` skill.

Org access: deletes.
``size`` only reads. ``push`` replaces the stored text of a model. It first saves the old text to ``<file>.previous``,
but only when the version is active: the text of an inactive version is gone. ``scaffold`` creates records and deletes
none; ``references/tooling.md`` has the order for a clean-up. ``push`` and ``scaffold`` preview unless ``--confirm``
is given; the preview of ``scaffold`` reads the spec and not the org.

``push`` reads the stored text and the version's state back and fails when they differ. ``scaffold`` prints the ids of
what it created and does not read them back: compare them with ``SELECT ConstraintModelTagType, ConstraintModelTag,
ReferenceObjectId FROM ExpressionSetConstraintObj WHERE ExpressionSetId = '<expressionset id>'``.

Exit codes: 0 done or previewed; 1 a call failed, a check did not hold, the org has no such model, or a model is over
``--limit``; 2 wrong options, a file that cannot be read or written, a spec with errors, a picklist code too long for the
org, no ``sf`` CLI, or no connection or sign-in to the org. After a write was sent a failure is always 1.

    # byte length of every constraint model version (add --limit <bytes> for a share)
    python3 "<skill_dir>/scripts/cml_tool.py" size --target-org <sf_alias>

    # deactivate -> upload -> activate (preview unless --confirm)
    python3 "<skill_dir>/scripts/cml_tool.py" push --target-org <sf_alias> \
        --api-name <ExpressionSetApiName> --file model.cml --confirm

    # create classification, attributes, products, price book entries, the
    # constraint ExpressionSet and its Type and Port associations from a JSON spec
    python3 "<skill_dir>/scripts/cml_tool.py" scaffold --target-org <sf_alias> \
        --spec "<skill_dir>/assets/example-spec.json" --out ids.json --confirm
"""

import argparse
import base64
import json
import os
import re
import sys
import unicodedata
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE / "_shared")]
_no_bytecode = sys.dont_write_bytecode
sys.dont_write_bytecode = True  # a run leaves no __pycache__ in the skill's folder
try:
    from sf_rest import (  # noqa: E402
        _AUTH_CODES,
        READS,
        SfRestError,
        Transport,
        eprint,
        error_codes,
        run_sf,
    )
    from soql_literal import soql_text  # noqa: E402
finally:
    sys.dont_write_bytecode = _no_bytecode

DEFAULT_CONTEXT = "RLM_SalesTransactionContext"


class InputFileError(Exception):
    """A file that the options name cannot be used."""


class OneOrg(argparse.Action):
    """Refuse a second org, of which argparse would keep the last without a word, and a blank one."""

    def __call__(self, parser, namespace, value, option_string=None):
        if hasattr(namespace, "_target_org_given"):
            parser.error("--target-org is given more than once; give it once")
        if not value.strip():
            parser.error("--target-org is blank, as an unset shell variable gives; name an org")
        namespace._target_org_given = True
        namespace.target_org = value


class OrgTransport(Transport):
    """Knows whether a write was sent, whatever came of it."""

    wrote = False

    def connect(self, method, path, body=None):
        self.wrote = self.wrote or method.upper() not in READS
        return super().connect(method, path, body)


def exit_code(exc, transport):
    """2 when there is no ``sf``, or no connection or sign-in to the org, else 1; always 1 once a write was sent.

    ``sf`` prints whatever the org answers, so a call that failed without an answer never got through.
    """
    if transport.wrote:
        return 1
    if isinstance(exc.__cause__, FileNotFoundError) or _AUTH_CODES.intersection(exc.error_codes):
        return 2
    return 2 if exc.returncode and not exc.body else 1


def read_text(path):
    """The text of an input file as it stands, line ends included."""
    try:
        return Path(path).read_bytes().decode("utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        raise InputFileError(f"cannot read {path}: {getattr(exc, 'strerror', None) or exc}") from exc


def size_report(model_text, limit=None):
    """Return the byte length of a model and, given a limit, its share of it."""
    size = len((model_text or "").encode("utf-8"))
    rep = {"bytes": size, "limit": limit, "percent": None, "over": False}
    if limit:
        rep.update(percent=round(100.0 * size / limit, 3), over=size > limit)
    return rep


def fmt_size(rep):
    tail = f" = {rep['percent']}% of {rep['limit']:,}" if rep["limit"] else ""
    return f"{rep['bytes']:,} bytes{tail}" + ("  OVER LIMIT" if rep["over"] else "")


def constraint_versions(t, api_name=None):
    """Every constraint-model version: ExpressionSet id, version id, state."""
    where = "ExpressionSet.UsageType = 'Constraint'"
    if api_name:
        where += f" AND ExpressionSet.ApiName = '{soql_text(api_name)}'"
    return t.soql(
        "SELECT Id, ApiName, VersionNumber, IsActive, ExpressionSetId, ExpressionSet.ApiName "
        f"FROM ExpressionSetVersion WHERE {where} ORDER BY ExpressionSet.ApiName, VersionNumber"
    )


def esdv_id(t, version):
    rows = t.soql("SELECT Id FROM ExpressionSetDefinitionVersion "
                  f"WHERE DeveloperName = '{soql_text(version['ApiName'])}'")
    if not rows:
        raise SfRestError(f"no ExpressionSetDefinitionVersion {version['ApiName']}")
    return rows[0]["Id"]


def read_model(t, version):
    """Model text from the stored blob (ExpressionSetDefinitionVersion.ConstraintModel).

    Not the constraint-version Connect GET: that returns constraintModel HTML-escaped
    (quote -> &quot;, ampersand -> &amp;), so its length is wrong and writing it back
    breaks the model. The blob GET returns the raw text, which is not JSON, so it goes
    through the sf CLI directly.
    """
    path = (f"/services/data/v{t.api_version}/sobjects/ExpressionSetDefinitionVersion/"
            f"{esdv_id(t, version)}/ConstraintModel")
    res = run_sf(["api", "request", "rest", path, "--target-org", t.target_org], timeout=120)
    if res.returncode != 0:
        raise SfRestError(f"reading the model failed: {(res.stdout or res.stderr)[:300]}",
                          error_codes=error_codes(res.stdout), body=res.stdout.strip(), returncode=res.returncode)
    # the CLI appends one newline to the printed body
    return res.stdout[:-1] if res.stdout.endswith("\n") else res.stdout


def cmd_size(t, args):
    versions, rows = constraint_versions(t, args.api_name), []
    if args.api_name and not versions:
        raise SfRestError(f"no constraint model named {args.api_name}")
    for v in versions:
        rep = size_report(read_model(t, v), args.limit)
        rep.update(model=v["ExpressionSet"]["ApiName"], version=v["VersionNumber"], active=v["IsActive"])
        rows.append(rep)
    if args.json:
        print(json.dumps(rows, indent=2))
    else:
        for r in rows:
            print(f"{r['model']} v{r['version']} active={r['active']}: {fmt_size(r)}")
    return 1 if any(r["over"] for r in rows) else 0


def _set_status(t, path, status):
    """PATCH the version status; the resource can answer 200 with success false."""
    res = t.connect("PATCH", path, {"status": status})
    if isinstance(res, dict) and res.get("success") is False:
        raise SfRestError(f"setting status {status} reported failure: {json.dumps(res)[:400]}")


def push_model(t, version, model_bytes):
    """Deactivate if active, store the model, activate. All through the resource."""
    path = f"industries/constraints/{version['ExpressionSetId']}/versions/{version['Id']}"
    if version["IsActive"]:
        _set_status(t, path, "Inactive")
    t.sobject("PATCH", "ExpressionSetDefinitionVersion", version["_esdv"],
              {"ConstraintModel": base64.b64encode(model_bytes).decode()})
    _set_status(t, path, "Active")
    # Read back: the stored blob must equal the file and the version must be active.
    stored = read_model(t, version)
    active = t.soql(f"SELECT IsActive FROM ExpressionSetVersion WHERE Id = '{version['Id']}'")
    if stored.strip() != model_bytes.decode("utf-8").strip():
        raise SfRestError("stored model differs from the file after push")
    if not (active and active[0]["IsActive"]):
        raise SfRestError("version is not active after push")


def save_previous(t, version, path):
    """Save the model in service next to the file; return the path, or None if not saved.

    Only an active version's stored blob is the model in service. After a failed
    activation the version is inactive and holds the new blob, so a rerun must not
    overwrite the earlier backup with it.
    """
    if not version["IsActive"]:
        return None
    path.write_text(read_model(t, version))
    return path


def cmd_push(t, args):
    data = read_text(args.file).encode("utf-8")
    versions = constraint_versions(t, args.api_name)
    if not versions:
        raise SfRestError(f"no constraint model named {args.api_name}")
    version = next((v for v in versions if v["IsActive"]), versions[-1])
    version["_esdv"] = esdv_id(t, version)
    rep = size_report(data.decode("utf-8"), args.limit)
    eprint(f"{version['ApiName']} (version {version['VersionNumber']}, "
           f"{'active' if version['IsActive'] else 'inactive'}): {fmt_size(rep)}")
    if not args.confirm:
        eprint("preview only; add --confirm to deactivate, upload and activate")
        return 0
    previous = save_previous(t, version, Path(args.file + ".previous"))
    if previous:
        eprint(f"saved the current model to {previous}")
    push_model(t, version, data)
    print("pushed, read back identical, version active")
    return 0


_DEVNAME = re.compile(r"[A-Za-z][A-Za-z0-9]*(_[A-Za-z0-9]+)*")
_RESERVED = {"total"}  # measured CML reserved word (measured-cml-behavior.md)
_RELATION = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")  # a CML identifier: letters, digits, underscore; no leading digit


def _no_unknown(obj, allowed, what):
    extra = sorted(set(obj) - allowed)
    if extra:
        raise SfRestError(f"{what} has unknown keys {extra}; it reads only {sorted(allowed)}")


def _plain_text(value, what):
    """A prefix, product name, attr label, attr value or context: a non-empty string with no leading or
    trailing whitespace and no control (Unicode Cc), format (Cf: zero-width space, soft hyphen) or line
    or paragraph separator (Zl, Zp) characters. Other look-alikes pass (a no-break space, unnormalized
    accents, a blank-looking letter such as U+3164)."""
    if not isinstance(value, str) or not value or value != value.strip() \
            or any(unicodedata.category(ch) in ("Cc", "Cf", "Zl", "Zp") for ch in value):
        raise SfRestError(
            f"{what} must be a non-empty string with no leading or trailing whitespace and no control, "
            f"format, line separator or paragraph separator characters")


def _default_in(value, values, what):
    if not isinstance(value, str) or value not in values:
        raise SfRestError(f"{what} default must be one of its values {values}")


def validate_spec(spec):
    if not isinstance(spec, dict):
        raise SfRestError("spec must be a JSON object")
    _no_unknown(spec, {"prefix", "attrs", "products", "context"}, "spec")
    for key in ("prefix", "attrs", "products"):
        if not spec.get(key):
            raise SfRestError(f"spec needs a non-empty '{key}'")
    if not isinstance(spec["attrs"], list) or not isinstance(spec["products"], list):
        raise SfRestError("'attrs' and 'products' must be lists")
    if not all(isinstance(x, dict) for x in spec["attrs"]) or not all(isinstance(x, dict) for x in spec["products"]):
        raise SfRestError("'attrs' and 'products' entries must be objects")
    _plain_text(spec["prefix"], "'prefix'")
    if "context" in spec:
        _plain_text(spec["context"], "'context'")
    safe = re.sub(r"[^A-Za-z0-9]+", "_", spec["prefix"]).strip("_")
    for a in spec["attrs"]:
        _no_unknown(a, {"dev", "values", "label", "required", "default"}, "attr")
        if not isinstance(a.get("dev"), str) or not a["dev"]:
            raise SfRestError("each attr needs a string 'dev'")
        if not isinstance(a.get("values"), list) or not a["values"] \
                or not all(isinstance(v, str) and v for v in a["values"]):
            raise SfRestError(f"attr '{a['dev']}' needs 'values': a non-empty list of non-empty strings")
        if "label" in a:
            _plain_text(a["label"], f"attr '{a['dev']}' label")
        for v in a["values"]:
            _plain_text(v, f"attr '{a['dev']}' value")
        if len({v.casefold() for v in a["values"]}) != len(a["values"]):
            raise SfRestError(f"attr '{a['dev']}' values must be unique (case-insensitive)")
        if "required" in a and not isinstance(a["required"], bool):
            raise SfRestError(f"attr '{a['dev']}' required must be true or false")
        if "default" in a:
            _default_in(a["default"], a["values"], f"attr '{a['dev']}'")
        if not _DEVNAME.fullmatch(f"{safe}_{a['dev']}" if safe else "") or not _DEVNAME.fullmatch(f"CM_{safe}"):
            raise SfRestError(
                f"prefix '{spec['prefix']}' and attr '{a['dev']}' do not make a valid developer name "
                "(letters, digits and single '_'; start with a letter; no trailing '_'); "
                "the prefix must also contain a letter or digit")
    if len({a["dev"].casefold() for a in spec["attrs"]}) != len(spec["attrs"]):
        raise SfRestError("attr 'dev' values must be unique (case-insensitive)")
    for p in spec["products"]:
        _no_unknown(p, {"name", "tag", "price", "overrides", "components"}, "product")
        _plain_text(p.get("name"), "product 'name'")
        if not isinstance(p.get("tag"), str) or not _RELATION.fullmatch(p["tag"]) or p["tag"].lower() in _RESERVED:
            raise SfRestError(
                f"product '{p['name']}' needs a 'tag' that is an ASCII CML identifier "
                f"(letters, digits, '_'; no leading digit; not a reserved word {sorted(_RESERVED)})")
        if "price" in p and (isinstance(p["price"], bool) or not isinstance(p["price"], (int, float))
                             or not 0 <= p["price"] < 1e15):
            raise SfRestError(f"product '{p['name']}' price must be a number from 0 up to, not including, 1e15")
    if len({p["name"].casefold() for p in spec["products"]}) != len(spec["products"]):
        raise SfRestError("product names must be unique (case-insensitive)")
    values = {a["dev"]: a["values"] for a in spec["attrs"]}
    for p in spec["products"]:
        ov = p.get("overrides", {})
        if not isinstance(ov, dict) or not all(isinstance(v, dict) for v in ov.values()):
            raise SfRestError(f"'overrides' of '{p['name']}' must be an object of objects")
        if set(ov) - set(values):
            raise SfRestError(f"'overrides' of '{p['name']}' name unknown attrs: {sorted(set(ov) - set(values))}")
        for dev, o in ov.items():
            _no_unknown(o, {"required", "default"}, f"override '{dev}' of '{p['name']}'")
            if "required" in o and not isinstance(o["required"], bool):
                raise SfRestError(f"override '{dev}' of '{p['name']}': required must be true or false")
            if "default" in o:
                _default_in(o["default"], values[dev], f"override '{dev}' of '{p['name']}'")
    _validate_components(spec)


def _validate_components(spec):
    names = {p["name"] for p in spec["products"]}
    graph = {}
    for p in spec["products"]:
        comps = p.get("components", [])
        if not isinstance(comps, list):
            raise SfRestError(f"'components' of '{p['name']}' must be a list")
        if comps and "." in p["name"]:
            raise SfRestError(f"'{p['name']}' has components, so its name cannot contain '.'")
        seen = set()
        for c in comps:
            if not isinstance(c, dict) or not isinstance(c.get("relation"), str) or not c["relation"] \
                    or not isinstance(c.get("child"), str) or c["child"] not in names:
                raise SfRestError(
                    f"component of '{p['name']}' needs a string 'relation' and a 'child' naming a product in the spec")
            if set(c) - {"child", "relation"}:
                raise SfRestError(
                    f"component of '{p['name']}' has unknown keys {sorted(set(c) - {'child', 'relation'})}; only 'child' and 'relation' are read")
            if not _RELATION.fullmatch(c["relation"]) or c["relation"].lower() in _RESERVED:
                raise SfRestError(
                    f"relation '{c['relation']}' of '{p['name']}' is not an ASCII CML identifier "
                    f"(letters, digits, '_'; no leading digit; not a reserved word {sorted(_RESERVED)})")
            if "." in c["child"]:
                raise SfRestError(
                    f"component child '{c['child']}' of '{p['name']}' cannot contain '.' (ids are keyed parent.relation.child)")
            if c["child"] == p["name"]:
                raise SfRestError(f"'{p['name']}' cannot be its own component")
            if c["relation"].lower() in seen:
                raise SfRestError(
                    f"'{p['name']}' has two components under relation '{c['relation']}'; "
                    "the tool allows one child per relation, compared ignoring case (more than one is unmeasured)")
            seen.add(c["relation"].lower())
            graph.setdefault(p["name"], set()).add(c["child"])

    colour = {}  # absent = white, 1 = grey (on the stack), 2 = black (done)
    for root in graph:
        if root in colour:
            continue
        colour[root] = 1
        stack = [(root, iter(graph.get(root, ())))]
        while stack:
            node, it = stack[-1]
            for nxt in it:
                if colour.get(nxt) == 1:
                    raise SfRestError(f"components of '{nxt}' form a cycle")
                if nxt not in colour:
                    colour[nxt] = 1
                    stack.append((nxt, iter(graph.get(nxt, ()))))
                    break
            else:
                colour[node] = 2
                stack.pop()


def _one(t, soql, what):
    rows = t.soql(soql)
    if not rows:
        raise SfRestError(f"{what} not found")
    return rows[0]["Id"]


def _create(t, obj, rec):
    r = t.sobject("POST", obj, None, rec)
    if not (isinstance(r, dict) and r.get("success")):
        raise SfRestError(f"create {obj} failed: {r}")
    return r["id"]


def _picklist_code(prefix, dev):
    return f"{prefix}_{dev}"  # as the attribute's own Code: a rerun of the spec meets the same one


def _sends_picklist_code(t, spec):
    """Whether AttributePicklist has a Code to set: only some orgs (with B2B Commerce) have it, and those require it."""
    fields = t.connect("GET", "sobjects/AttributePicklist/describe").get("fields", [])
    code = next((f for f in fields if f["name"] == "Code" and f.get("createable")), None)
    if code is None:
        return False
    longest = max((_picklist_code(spec["prefix"], a["dev"]) for a in spec["attrs"]), key=len)
    if len(longest) > code["length"]:
        raise InputFileError(f"the picklist code '{longest}' has {len(longest)} characters; "
                             f"this org takes at most {code['length']}")
    return True


def cmd_scaffold(t, args):
    try:
        spec = json.loads(read_text(args.spec))
    except ValueError as exc:
        raise InputFileError(f"{args.spec} is not JSON: {exc}") from exc
    try:
        validate_spec(spec)
    except SfRestError as exc:
        raise InputFileError(str(exc)) from exc
    if args.out:
        out = Path(args.out)
        if not out.parent.is_dir() or out.is_dir():
            raise InputFileError(f"cannot write {out}: it needs a file name in a folder that exists")
        if out.exists():
            raise InputFileError(f"cannot write {out}: it exists, and may hold the ids of an earlier run")
        if not os.access(out.parent, os.W_OK):
            raise InputFileError(f"cannot write {out}: no permission")
    if not args.confirm:
        comps = [c for p in spec["products"] for c in p.get("components", [])]
        groups = sum(1 for p in spec["products"] if p.get("components"))
        eprint(f"preview: would create {len(spec['attrs'])} attributes, "
               f"{len(spec['products'])} products and one constraint set, "
               f"{groups} component groups, {len(comps)} related components and {len(comps)} Port rows; "
               "the org was not read")
        return 0
    pre = spec["prefix"]
    pb = _one(t, "SELECT Id FROM Pricebook2 WHERE IsStandard = true", "standard price book")
    ctx = _one(t, f"SELECT Id FROM ContextDefinition WHERE DeveloperName = "
                  f"'{soql_text(spec.get('context', DEFAULT_CONTEXT))}'", "context definition")
    rel = None  # a bundle relation needs this type; look it up before anything is created
    if any(p.get("components") for p in spec["products"]):
        rel = _one(t, "SELECT Id FROM ProductRelationshipType WHERE Name = "
                      "'Bundle to Bundle Component Relationship'", "bundle component relationship type")
    picklist_code = _sends_picklist_code(t, spec)
    psm_rows = t.soql("SELECT Id FROM ProductSellingModel WHERE SellingModelType = 'OneTime' "
                      "AND Status = 'Active' LIMIT 1")
    psm = psm_rows[0]["Id"] if psm_rows else _create(
        t, "ProductSellingModel",
        {"Name": f"{pre} One Time", "SellingModelType": "OneTime", "Status": "Active"})
    ids = {"attrs": {}, "products": {}, "esc": {}, "ports": {}, "groups": {}, "components": {}}
    try:
        _build(t, spec, ids, pb, ctx, psm, rel, picklist_code)
    finally:  # top-level ids created so far; picklists, attribute rows, selling models and price book entries are not listed
        if args.out:
            Path(args.out).write_text(json.dumps(ids, indent=1))
    print(json.dumps(ids, indent=1))
    return 0


def _build(t, spec, ids, pb, ctx, psm, rel=None, picklist_code=False):
    if rel is None and any(p.get("components") for p in spec["products"]):
        raise SfRestError("components need the bundle relationship type id (rel)")
    pre = spec["prefix"]
    safe = re.sub(r"[^A-Za-z0-9]+", "_", pre).strip("_")  # for API and developer names
    cls = ids["classification"] = _create(t, "ProductClassification", {
        "Name": f"{pre} Class", "Code": f"{pre}_Class", "Status": "Active"})
    for a in spec["attrs"]:
        dev = a["dev"]
        picklist = {"Name": f"{pre} {dev}", "DataType": "Text", "Status": "Active"}
        if picklist_code:
            picklist["Code"] = _picklist_code(pre, dev)
        pl = _create(t, "AttributePicklist", picklist)
        for i, v in enumerate(a["values"]):
            _create(t, "AttributePicklistValue", {
                "PicklistId": pl, "Name": v, "Value": v, "Code": f"{pre}_{dev}_{i}",
                "DisplayValue": v, "Status": "Active", "Sequence": i + 1})
        ad = _create(t, "AttributeDefinition", {
            "Name": f"{pre}_{dev}", "Label": a.get("label", dev), "DeveloperName": f"{safe}_{dev}", "DataType": "Picklist",
            "PicklistId": pl, "IsActive": True, "Code": f"{pre}_{dev}"})
        pca = {"Name": dev, "ProductClassificationId": cls, "AttributeDefinitionId": ad,
               "Status": "Active", "IsRequired": a.get("required", False), "Sequence": len(ids["attrs"]) + 1}
        if a.get("default"):
            pca["DefaultValue"] = a["default"]
        ids["attrs"][dev] = {"definition": ad, "classattr": _create(t, "ProductClassificationAttr", pca)}
    for p in spec["products"]:
        pid = _create(t, "Product2", {"Name": p["name"], "ProductCode": f"{pre}_{p['name']}", "BasedOnId": cls,
                                      "Type": "Bundle", "ConfigureDuringSale": "Allowed", "IsActive": True})
        for a in spec["attrs"]:
            ov = p.get("overrides", {}).get(a["dev"], {})
            pad = {"Name": a["dev"], "Product2Id": pid,
                   "AttributeDefinitionId": ids["attrs"][a["dev"]]["definition"],
                   "ProductClassificationAttributeId": ids["attrs"][a["dev"]]["classattr"], "Status": "Active",
                   "IsRequired": ov.get("required", a.get("required", False))}
            d = ov.get("default", a.get("default"))
            if d:
                pad["DefaultValue"] = d
            _create(t, "ProductAttributeDefinition", pad)
        _create(t, "ProductSellingModelOption", {"Product2Id": pid, "ProductSellingModelId": psm})
        _create(t, "PricebookEntry", {"Product2Id": pid, "Pricebook2Id": pb, "UnitPrice": p.get("price", 100),
                                      "IsActive": True, "ProductSellingModelId": psm})
        ids["products"][p["name"]] = pid
    api = "CM_" + safe
    es = ids["expressionset"] = _create(t, "ExpressionSet", {
        "ApiName": api, "Name": f"{pre} CM", "UsageType": "Constraint",
        "InterfaceSourceType": "Constraint", "ResourceInitializationType": "Off"})
    esd = _one(t, f"SELECT Id FROM ExpressionSetDefinition WHERE DeveloperName = '{api}'", "definition")
    _create(t, "ExpressionSetDefinitionContextDefinition",
            {"ExpressionSetDefinitionId": esd, "ContextDefinitionId": ctx})
    for p in spec["products"]:
        ids["esc"][p["name"]] = _create(t, "ExpressionSetConstraintObj", {
            "ExpressionSetId": es, "ReferenceObjectId": ids["products"][p["name"]],
            "ConstraintModelTag": p["tag"], "ConstraintModelTagType": "Type"})
    # A bundle relation needs a Port row on its ProductRelatedComponent, tagged with the
    # relation name written in the CML, or the model refuses to activate.
    for p in spec["products"]:
        grp = None  # a configurable parent needs a component group on each component
        for c in p.get("components", []):
            if grp is None:
                grp = ids["groups"][p["name"]] = _create(t, "ProductComponentGroup", {
                    "Name": f"{pre} {p['name']} Group", "Code": f"{pre}_{p['name']}_Group",
                    "ParentProductId": ids["products"][p["name"]], "Sequence": 1,
                    "MinBundleComponents": 0, "MaxBundleComponents": len(p["components"])})
            prc = _create(t, "ProductRelatedComponent", {
                "ParentProductId": ids["products"][p["name"]],
                "ChildProductId": ids["products"][c["child"]], "ProductRelationshipTypeId": rel,
                "ProductComponentGroupId": grp,
                "Quantity": 1, "IsComponentRequired": False, "IsDefaultComponent": False,
                "IsQuantityEditable": True, "DoesBundlePriceIncludeChild": False})
            key = f"{p['name']}.{c['relation']}.{c['child']}"
            ids["components"][key] = prc
            ids["ports"][key] = _create(t, "ExpressionSetConstraintObj", {
                "ExpressionSetId": es, "ReferenceObjectId": prc,
                "ConstraintModelTag": c["relation"], "ConstraintModelTagType": "Port"})


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    for name, fn in (("size", cmd_size), ("push", cmd_push), ("scaffold", cmd_scaffold)):
        s = sub.add_parser(name)
        s.add_argument("--target-org", action=OneOrg, required=True, help="SF CLI alias or username")
        s.set_defaults(fn=fn)
        if name != "scaffold":
            s.add_argument("--api-name", required=(name == "push"), help="ExpressionSet ApiName")
            s.add_argument("--limit", type=int, default=None,
                           help="org's model size limit in bytes; it follows the Apex code "
                                "size limit and is not readable from the org, so without "
                                "it only bytes are reported")
        if name == "size":
            s.add_argument("--json", action="store_true")
        if name == "push":
            s.add_argument("--file", required=True)
        if name != "size":
            s.add_argument("--confirm", action="store_true", help="write to the org")
        if name == "scaffold":
            s.add_argument("--spec", required=True,
                           help="JSON spec; names and codes derive from its prefix. An org whose AttributePicklist "
                                "has a Code gets <prefix>_<dev> there, the same on every run, "
                                "so the org refuses a second run of the same spec as a duplicate")
            s.add_argument("--out", help="write created ids to this JSON file, which must not exist yet")
    args = p.parse_args(argv)
    eprint(f"Org: {args.target_org}")
    t = OrgTransport(args.target_org)
    try:
        return args.fn(t, args)
    except SfRestError as exc:
        eprint(str(exc))
        return exit_code(exc, t)
    except (InputFileError, OSError) as exc:  # OSError: a file that cannot be written
        eprint(str(exc))
        return 1 if t.wrote else 2


if __name__ == "__main__":
    sys.exit(main())
