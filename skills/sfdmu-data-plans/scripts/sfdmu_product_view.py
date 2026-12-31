#!/usr/bin/env python3
"""Capture and compare what users see for a data shape's products (todo 330).

`check_sfdmu_layering.py` compares CSVs, so it cannot see what the configurator shows. Both #675
regressions were of that kind: a renamed attribute Label, and a category link left blank by a
load that failed partway. This reads the product view from a built org through PCM's
`/connect/pcm/products/bulk`, which is what the configurator reads (the product's code, flags,
description, image URL, unit and base classification, attributes, bundle groups and components
including classification components, ungrouped bundle components and selling models, with each
component's parent and child selling model and relationship type), plus category membership and
standard price book entries by SOQL. It writes org-independent JSON: names, codes and values,
never record Ids (except a referenced Id that cannot be resolved to its code or name, kept as an
unmissable difference). Compare a layered or reloaded org's capture against
a single-shape baseline. A capture is only comparable with one made by the same version of this
tool: recapture the baseline after changing it.

  python3 "<skill_dir>/scripts/sfdmu_product_view.py" capture --target-org <sf alias or username> \\
      --shape q3 [--sku LP001 --sku OF001] --out q3-view.json
  python3 "<skill_dir>/scripts/sfdmu_product_view.py" compare baseline.json candidate.json

Org access: reads.

Exit codes: 0 done, or no difference; 1 `compare` found a difference; 2 a platform error, wrong options, or no
`--sku` and no catalog to read; 3 a field
the tool neither compares nor skips.

`capture` is read-only. It exits 3 when PCM returns a filled field the tool neither compares nor
deliberately skips (`READ`/`SKIPPED`), so a field the platform adds can't pass unseen, and 2 on a
platform error. Without --sku it takes every StockKeepingUnit in the shape's
`<shape>-pcm/Product2.csv`: the catalog, which only a clone of the repository has. Other plans' Product2.csv files are Readonly lookups
(qb's still list two products qb-pcm removed).

`compare` exits 1 when any product differs, and lists each difference by SKU and path. A SKU
missing from either side, or held by more than one product, counts as a difference, and so does a
field either capture reported as uncovered (its capture exited 3), so a clean product diff still
fails on it.
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path
from typing import Any, Dict, List

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE / "_shared")]
_no_bytecode = sys.dont_write_bytecode
sys.dont_write_bytecode = True  # a run leaves no __pycache__ in the skill's folder
try:
    from sf_rest import SfRestError, Transport  # noqa: E402
    from soql_literal import soql_text  # noqa: E402
finally:
    sys.dont_write_bytecode = _no_bytecode
REPO = Path(__file__).resolve().parents[3]

SHAPE_PLANS = {"qb": "datasets/sfdmu/qb/en-US/qb-pcm", "q3": "datasets/sfdmu/q3/en-US/q3-pcm",
               "mfg": "datasets/sfdmu/mfg/en-US/mfg-pcm"}
BULK_BATCH = 20  # the PCM bulk API rejects more (EPC_PAPI_PROD_DETAILS_008)
SOQL_BATCH = 200


class OneOrg(argparse.Action):
    # The parsed options then carry a mark, `_target_org_given`, also in vars(args). An org read into them again is refused.

    def __call__(self, parser, namespace, value, option_string=None):
        name, mark = max(self.option_strings, key=len), f"_{self.dest}_given"
        if hasattr(namespace, mark):
            parser.error(f"{name} is given more than once; give it once")
        if not (value or "").strip():  # None: a bare option with nargs="?", which the lint refuses
            parser.error(f"{name} is blank, as an unset shell variable gives; name an org")
        setattr(namespace, mark, True)
        setattr(namespace, self.dest, value)


def shape_skus(shape: str, root: Path = REPO) -> List[str]:
    path = root / SHAPE_PLANS[shape] / "Product2.csv"
    with open(path, encoding="utf-8", newline="") as f:
        return sorted({r["StockKeepingUnit"] for r in csv.DictReader(f) if r.get("StockKeepingUnit")})


def _unit(u: Any) -> Any:
    """A unit of measure by value (code, name, scale, rounding), without its record Id."""
    if not u:
        return None
    return {"code": u.get("unitCode"), "name": u.get("name"), "scale": u.get("scale"),
            "rounding": u.get("roundingMethod")}


def _seq(value: Any):
    """Sort key for a platform `sequence` (a string or number; may be missing): numeric first."""
    try:
        return (0, float(value), "")
    except (TypeError, ValueError):
        return (1, 0.0, str(value))


def _attr(a: Dict[str, Any], category: Any) -> Dict[str, Any]:
    picklist = a.get("picklist") or {}
    return {
        "category": category, "code": a.get("code"), "label": a.get("label"), "name": a.get("name"),
        "description": a.get("description"),
        "nameOverride": a.get("attributeNameOverride"), "dataType": a.get("dataType"),
        "displayType": a.get("displayType"), "default": a.get("defaultValue"),
        "required": a.get("isRequired"), "hidden": a.get("isHidden"), "readOnly": a.get("isReadOnly"),
        "priceImpacting": a.get("isPriceImpacting"), "status": a.get("status"),
        "picklist": picklist.get("name"), "picklistDataType": picklist.get("dataType"),
        "picklistDescription": picklist.get("description"),
        "sequence": a.get("sequence"), "stepValue": a.get("stepValue"),
        "unit": _unit(a.get("unitOfMeasureInfo")),
        "values": [{"code": v.get("code"), "name": v.get("name"), "displayValue": v.get("displayValue"),
                    "value": v.get("value"),
                    "status": v.get("status")}
                   for v in sorted(picklist.get("values") or [], key=lambda v: _seq(v.get("sequence")))],
    }


def _attributes(p: Dict[str, Any]) -> List[Dict[str, Any]]:
    out = [_attr(a, {"code": c.get("code"), "name": c.get("name")})
           for c in (p.get("attributeCategory") or []) for a in (c.get("attributes") or [])]
    out += [_attr(a, None) for a in (p.get("attributes") or [])]
    return sorted(out, key=lambda a: (str((a["category"] or {}).get("code")), str(a["code"])))


def _ref(refs: Dict[str, str], rid: Any, kind: str) -> Any:
    """A referenced record by its key (code, name, or a selling model's Name;SellingModelType), so
    captures from different orgs compare.

    An Id the capture couldn't resolve stays visible as `unresolved <kind> <id>`; a blank lookup is None.
    """
    return (refs.get(rid) or f"unresolved {kind} {rid}") if rid else None


def _component(c: Dict[str, Any], refs: Dict[str, str]) -> Dict[str, Any]:
    prc = c.get("productRelatedComponent") or {}
    # A classification component has no product: it is keyed by its classification's code.
    cls = _ref(refs, prc.get("productClassificationId"), "classification")
    sku = c.get("productCode") or c.get("name") or (f"classification:{cls}" if cls else None)
    return {"sku": sku, "name": c.get("name"),
            "quantity": prc.get("quantity"), "required": prc.get("isComponentRequired"),
            "default": prc.get("isDefaultComponent"), "quantityEditable": prc.get("isQuantityEditable"),
            "scale": prc.get("quantityScaleMethod"), "sequence": prc.get("sequence"),
            "inBundlePrice": prc.get("doesBundlePriceIncludeChild"), "excluded": prc.get("isExcluded"),
            "quoteVisibility": prc.get("quoteVisibility"), "minQuantity": prc.get("minQuantity"),
            "maxQuantity": prc.get("maxQuantity"), "unit": _unit(prc.get("unitOfMeasureInfo")),
            "classification": cls,
            # Blank is normal: components under a configurable bundle, and classification components,
            # can't carry selling models; only a static bundle's can, both or neither. What matters is
            # a difference: ParentSellingModelId is create-only, so a partly failed load can leave it
            # blank where the plan sets it (the sfdmu-data-plans skill lists such lookups).
            "parentSellingModel": _ref(refs, prc.get("parentSellingModelId"), "selling model"),
            "childSellingModel": _ref(refs, prc.get("childSellingModelId"), "selling model"),
            "relationshipType": _ref(refs, prc.get("productRelationshipTypeId"), "relationship type")}


def _components(items: List[Dict[str, Any]], refs: Dict[str, str]) -> List[Dict[str, Any]]:
    return sorted((_component(c, refs) for c in items or []), key=lambda c: (_seq(c["sequence"]), str(c["sku"])))


def _groups(p: Dict[str, Any], refs: Dict[str, str]) -> List[Dict[str, Any]]:
    def group(g):
        return {"code": g.get("code"), "name": g.get("name"), "sequence": g.get("sequence"),
                "excluded": g.get("isExcluded"),
                "min": g.get("minBundleComponents"), "max": g.get("maxBundleComponents"),
                "components": _components(g.get("components"), refs),
                "childGroups": [group(x) for x in sorted(g.get("childGroups") or [],
                                                           key=lambda x: str(x.get("code")))]}
    return [group(g) for g in sorted(p.get("productComponentGroups") or [], key=lambda g: str(g.get("code")))]


def _models(p: Dict[str, Any]) -> List[Dict[str, Any]]:
    out = []
    for o in p.get("productSellingModelOptions") or []:
        m = o.get("productSellingModel") or {}
        out.append({"name": m.get("name"), "type": m.get("sellingModelType"), "default": o.get("isDefault"),
                    "pricingTerm": m.get("pricingTerm"), "pricingTermUnit": m.get("pricingTermUnit"),
                    "status": m.get("status"), "autoRenew": m.get("doesAutoRenewByDefault")})
    return sorted(out, key=lambda m: (str(m["name"]), str(m["type"])))


def normalize(p: Dict[str, Any], prices: Dict[str, Dict[str, float]], sku: str,
              refs: Dict[str, str] = None, categories: Dict[str, List[Dict[str, Any]]] = None) -> Dict[str, Any]:
    """The product as users see it. `refs` maps referenced record Ids (classifications, selling
    models, relationship types) to their key: code, name, or a selling model's Name;SellingModelType."""
    refs = refs or {}
    return {"productCode": p.get("productCode"), "name": p.get("name"), "description": p.get("description"),
            "active": p.get("isActive"), "displayUrl": p.get("displayUrl"),
            # The classification the product is based on, by code (BasedOn in Product2.csv).
            "basedOn": _ref(refs, (p.get("productClassification") or {}).get("id"), "classification"),
            # Category membership (ProductCategoryProduct): where the product shows when users browse.
            # PCM's bulk response leaves `categories`/`catalogs` empty, so capture reads it by SOQL.
            "categories": (categories or {}).get(sku, []),
            "nodeType": p.get("nodeType"), "unit": _unit(p.get("unitOfMeasureInfo")),
            "configureDuringSale": p.get("configureDuringSale"),
            "assetizable": p.get("isAssetizable"), "soldOnlyWithOthers": p.get("isSoldOnlyWithOtherProds"),
            "attributes": _attributes(p), "componentGroups": _groups(p, refs),
            # Bundle components outside any group (q3's CERT007 -> ASTCERT001, LLMCERT001).
            "childProducts": _components(p.get("childProducts"), refs),
            "sellingModels": _models(p), "listPrices": prices.get(sku, {})}


# Every key PCM returns, by level, is either read above or listed here as deliberately skipped.
# `audit_fields` reports any other filled key, so a field PCM starts returning can't be silently
# dropped. Skipped: record Ids; `additionalFields` (custom-field passthrough, empty in our plans);
# `catalogs`/`categories` (empty in the bulk response: membership is read by SOQL instead);
# `productUnitOfMeasures` (no plan loads ProductUoM); a component's own product-level keys (the
# component is captured as its own product when it is in the shape's catalog).
SKIPPED = {
    "product": {"id", "additionalFields", "catalogs", "categories", "productUnitOfMeasures",
                "productRelatedComponent"},
    "attribute": {"id", "developerName", "additionalFields"},
    "picklistValue": {"id", "sequence"},
    "group": {"id", "parentProductId", "parentGroupId"},
    "relatedComponent": {"id", "childProductId", "parentProductId"},
    "picklist": {"id"},
    "category": {"id"},
    "component": {"id", "description", "displayUrl", "isActive", "isAssetizable", "isSoldOnlyWithOtherProds",
                  "nodeType", "configureDuringSale", "attributeCategory", "attributes", "childProducts",
                  "productComponentGroups", "productSellingModelOptions", "productClassification",
                  "unitOfMeasureInfo", "catalogs", "categories", "additionalFields", "productUnitOfMeasures"},
    "sellingModelOption": {"id", "productId"},
    "sellingModel": {"id"},
    "unit": {"id"},
    "classificationRef": {"id"},
}
READ = {
    "product": {"name", "description", "isActive", "displayUrl", "productClassification", "nodeType",
                "unitOfMeasureInfo", "configureDuringSale",
                "isAssetizable", "isSoldOnlyWithOtherProds", "attributeCategory", "attributes",
                "productComponentGroups", "childProducts", "productSellingModelOptions", "productCode"},
    "attribute": {"code", "label", "name", "description", "attributeNameOverride", "dataType", "displayType", "defaultValue",
                  "isRequired", "isHidden", "isReadOnly", "isPriceImpacting", "status", "picklist", "sequence",
                  "stepValue", "unitOfMeasureInfo"},
    "picklistValue": {"code", "name", "displayValue", "value", "status"},
    "group": {"code", "name", "sequence", "isExcluded", "minBundleComponents", "maxBundleComponents",
              "components", "childGroups"},
    "relatedComponent": {"quantity", "isComponentRequired", "isDefaultComponent", "isQuantityEditable",
                         "quantityScaleMethod", "sequence", "doesBundlePriceIncludeChild", "isExcluded",
                         "quoteVisibility", "minQuantity", "maxQuantity", "unitOfMeasureInfo",
                         "productClassificationId", "parentSellingModelId", "childSellingModelId",
                         "productRelationshipTypeId"},
    "picklist": {"name", "dataType", "description", "values"},
    "category": {"code", "name", "attributes"},
    "component": {"productCode", "name", "productRelatedComponent"},
    "sellingModelOption": {"isDefault", "productSellingModel"},
    "sellingModel": {"name", "sellingModelType", "pricingTerm", "pricingTermUnit", "status",
                     "doesAutoRenewByDefault"},
    "unit": {"unitCode", "name", "scale", "roundingMethod"},
    # Product.productClassification carries only the Id, resolved to its Code by SOQL.
    "classificationRef": set(),
}


def audit_fields(products: List[Dict[str, Any]]) -> List[str]:
    """`level.key` for every filled key that is neither READ nor SKIPPED (empty when all are covered)."""
    unknown = set()

    def see(level, d):
        for k, v in (d or {}).items():
            if v not in (None, [], {}, "") and k not in READ[level] | SKIPPED[level]:
                unknown.add(f"{level}.{k}")

    def product(p):
        see("product", p)
        see("unit", p.get("unitOfMeasureInfo"))
        see("classificationRef", p.get("productClassification"))
        def attribute(a):
            see("attribute", a)
            see("unit", a.get("unitOfMeasureInfo"))
            see("picklist", a.get("picklist"))
            for v in (a.get("picklist") or {}).get("values") or []:
                see("picklistValue", v)
        for c in p.get("attributeCategory") or []:
            see("category", c)
            for a in c.get("attributes") or []:
                attribute(a)
        for a in p.get("attributes") or []:
            attribute(a)
        def groups(gs):
            for g in gs or []:
                see("group", g)
                for c in g.get("components") or []:
                    see("component", c)
                    see("relatedComponent", c.get("productRelatedComponent"))
                    see("unit", (c.get("productRelatedComponent") or {}).get("unitOfMeasureInfo"))
                groups(g.get("childGroups"))
        groups(p.get("productComponentGroups"))
        for c in p.get("childProducts") or []:
            see("component", c)
            see("relatedComponent", c.get("productRelatedComponent"))
            see("unit", (c.get("productRelatedComponent") or {}).get("unitOfMeasureInfo"))
        for o in p.get("productSellingModelOptions") or []:
            see("sellingModelOption", o)
            see("sellingModel", o.get("productSellingModel"))

    for p in products:
        product(p)
    return sorted(unknown)


def capture(t: Transport, skus: List[str]) -> Dict[str, Any]:
    found_ids: Dict[str, List[str]] = {}
    for i in range(0, len(skus), SOQL_BATCH):
        chunk = ",".join(f"'{soql_text(s)}'" for s in skus[i:i + SOQL_BATCH])
        for r in t.soql(f"SELECT Id, StockKeepingUnit FROM Product2 WHERE StockKeepingUnit IN ({chunk}) "
                        "ORDER BY StockKeepingUnit, Id"):
            found_ids.setdefault(r["StockKeepingUnit"], []).append(r["Id"])
    # A SKU held by two products (a duplicating reload) is reported, never silently collapsed:
    # one of them would be captured at random and the other's prices merged in.
    duplicates = sorted(s for s, v in found_ids.items() if len(v) > 1)
    ids = {s: v[0] for s, v in found_ids.items() if len(v) == 1}
    prices: Dict[str, Dict[str, float]] = {}
    for i in range(0, len(skus), SOQL_BATCH):
        chunk = ",".join(f"'{soql_text(s)}'" for s in skus[i:i + SOQL_BATCH])
        for r in t.soql("SELECT Product2.StockKeepingUnit, ProductSellingModel.Name, "
                        "ProductSellingModel.SellingModelType, CurrencyIsoCode, "
                        "UnitPrice FROM PricebookEntry WHERE Pricebook2.IsStandard = true AND IsActive = true "
                        f"AND Product2.StockKeepingUnit IN ({chunk})"):
            # By Name;SellingModelType, as components' selling models are: Name alone can repeat
            # across types, and two such models' prices would then merge or swap unseen.
            psm = r.get("ProductSellingModel") or {}
            model = f"{psm.get('Name')};{psm.get('SellingModelType')}" if psm.get("Name") else "-"
            entry = prices.setdefault(r["Product2"]["StockKeepingUnit"], {})
            key = f"{model} {r['CurrencyIsoCode']}"
            # Two active standard entries for one model and currency (a duplicating price load)
            # show as a list rather than one overwriting the other.
            entry[key] = sorted([*entry[key], r["UnitPrice"]] if isinstance(entry.get(key), list)
                                else [entry[key], r["UnitPrice"]]) if key in entry else r["UnitPrice"]
    refs = {r["Id"]: r["Code"] for r in t.soql("SELECT Id, Code FROM ProductClassification")}
    # A selling model by Name;SellingModelType, the plans' key: Name alone can repeat across types.
    refs.update({r["Id"]: f"{r['Name']};{r['SellingModelType']}"
                 for r in t.soql("SELECT Id, Name, SellingModelType FROM ProductSellingModel")})
    refs.update({r["Id"]: r["Name"] for r in t.soql("SELECT Id, Name FROM ProductRelationshipType")})
    categories: Dict[str, List[Dict[str, Any]]] = {}
    for i in range(0, len(skus), SOQL_BATCH):
        chunk = ",".join(f"'{soql_text(s)}'" for s in skus[i:i + SOQL_BATCH])
        for r in t.soql("SELECT Product.StockKeepingUnit, ProductCategory.Code, ProductCategory.Catalog.Code, "
                        f"IsPrimaryCategory FROM ProductCategoryProduct WHERE Product.StockKeepingUnit IN ({chunk})"):
            cat = r.get("ProductCategory") or {}
            categories.setdefault(r["Product"]["StockKeepingUnit"], []).append(
                {"category": cat.get("Code"), "catalog": (cat.get("Catalog") or {}).get("Code"),
                 "primary": r.get("IsPrimaryCategory")})
    for v in categories.values():
        v.sort(key=lambda c: (str(c["catalog"]), str(c["category"])))
    found = sorted(ids)
    by_id = {v: k for k, v in ids.items()}  # key by the SKU asked for: productCode can be blank
    products: Dict[str, Any] = {}
    raw: List[Dict[str, Any]] = []
    for i in range(0, len(found), BULK_BATCH):
        resp = t.connect("POST", "connect/pcm/products/bulk",
                         {"productIds": [ids[s] for s in found[i:i + BULK_BATCH]]})
        for p in (resp or {}).get("products") or []:
            raw.append(p)
            sku = by_id.get(p.get("id"))
            if sku:
                products[sku] = normalize(p, prices, sku, refs, categories)
    return {"skus": skus, "missing": sorted(set(skus) - set(found_ids)), "duplicates": duplicates,
            "notReturned": sorted(set(ids) - set(products)),
            # Filled PCM fields this tool neither compares nor deliberately skips: extend READ/SKIPPED.
            "uncoveredFields": audit_fields(raw),
            "products": {s: products[s] for s in sorted(products)}}


# Lists compared as sets keyed by these fields, so one inserted item doesn't misreport every later one.
LIST_KEYS = {"attributes": ("categoryCode", "code"), "componentGroups": ("code",), "components": ("sku",),
             "childProducts": ("sku",),
             "childGroups": ("code",), "sellingModels": ("name", "type")}


def _key(it: Dict[str, Any], fields) -> str:
    def part(f):
        if f == "categoryCode":  # a category rename is one field change, not every attribute moving
            return str((it.get("category") or {}).get("code"))
        return str(it.get(f))
    return "|".join(part(f) for f in fields)


def _keyed(items: List[Any], fields) -> Dict[str, Any]:
    """Items by key. Items that share a key are kept as one list, so their (arbitrary) API order
    can't produce a false or masked difference; diff compares them as a sorted group."""
    out: Dict[str, Any] = {}
    for it in items:
        out.setdefault(_key(it, fields), []).append(it)
    return {k: v[0] if len(v) == 1 else sorted(v, key=lambda x: json.dumps(x, sort_keys=True))
            for k, v in out.items()}


def diff(a: Any, b: Any, path: str = "") -> List[str]:
    name = path.rsplit("/", 1)[-1]
    if name in LIST_KEYS and isinstance(a, list) and isinstance(b, list):
        ka, kb = _keyed(a, LIST_KEYS[name]), _keyed(b, LIST_KEYS[name])
        out = [f"{path}[{k}]: removed" for k in sorted(set(ka) - set(kb))]
        out += [f"{path}[{k}]: added" for k in sorted(set(kb) - set(ka))]
        for k in sorted(set(ka) & set(kb)):
            ga, gb = isinstance(ka[k], list), isinstance(kb[k], list)
            if ga != gb:  # one side holds two or more items with this key
                side, n = ("baseline", len(ka[k])) if ga else ("candidate", len(kb[k]))
                out.append(f"{path}[{k}]: duplicated ({n}) in {side}")
            else:
                out += diff(ka[k], kb[k], f"{path}[{k}]")
        return out
    if isinstance(a, dict) and isinstance(b, dict):
        out: List[str] = []
        for k in sorted(set(a) | set(b), key=str):
            if k not in a:
                out.append(f"{path}/{k}: added {json.dumps(b[k], sort_keys=True)[:200]}")
            elif k not in b:
                out.append(f"{path}/{k}: removed {json.dumps(a[k], sort_keys=True)[:200]}")
            else:
                out += diff(a[k], b[k], f"{path}/{k}")
        return out
    if isinstance(a, list) and isinstance(b, list):
        if len(a) == len(b):
            return [d for i, (x, y) in enumerate(zip(a, b)) for d in diff(x, y, f"{path}[{i}]")]
        ja, jb = [json.dumps(x, sort_keys=True) for x in a], [json.dumps(y, sort_keys=True) for y in b]
        return ([f"{path}: removed {x[:200]}" for x in ja if x not in jb]
                + [f"{path}: added {y[:200]}" for y in jb if y not in ja]
                or [f"{path}: {len(a)} -> {len(b)} items"])
    return [] if a == b else [f"{path}: {json.dumps(a, sort_keys=True)[:200]} -> {json.dumps(b, sort_keys=True)[:200]}"]


def compare(base: Dict[str, Any], cand: Dict[str, Any]) -> List[str]:
    out = [f"{s}: {what} in {label}" for label, side in (("baseline", base), ("candidate", cand))
           for key, what in (("missing", "missing from the org"), ("notReturned", "not returned by PCM"),
                             ("duplicates", "held by more than one product"),
                             ("uncoveredFields", "returned by PCM but not compared (capture exited 3)"))
           for s in side.get(key, [])]
    bp, cp = base.get("products", {}), cand.get("products", {})
    for sku in sorted(set(bp) | set(cp)):
        if sku not in cp:
            out.append(f"{sku}: only in baseline")
        elif sku not in bp:
            out.append(f"{sku}: only in candidate")
        else:
            out += [f"{sku}{d}" for d in diff(bp[sku], cp[sku])]
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("capture", help="Read the product view from an org (read-only).")
    c.add_argument("--target-org", action=OneOrg, required=True, help="SF CLI alias or username; not a CCI alias.")
    c.add_argument("--shape", choices=sorted(SHAPE_PLANS), required=True)
    c.add_argument("--sku", action="append", help="Limit to these SKUs (repeatable).")
    c.add_argument("--out", required=True)
    d = sub.add_parser("compare", help="Diff two captures; exit 1 on any difference.")
    d.add_argument("baseline")
    d.add_argument("candidate")
    args = ap.parse_args(argv)
    if args.cmd == "capture":
        try:
            skus = sorted(set(args.sku)) if args.sku else shape_skus(args.shape)
        except OSError as exc:
            print(f"cannot read the {args.shape} catalog, which only a clone of the repository has: name the products "
                  f"with --sku ({exc})", file=sys.stderr)
            return 2
        try:
            view = {"shape": args.shape, **capture(Transport(args.target_org, terse=True, log_file=True), skus)}
        except SfRestError as exc:
            print(f"capture failed: {exc}", file=sys.stderr)
            return 2
        Path(args.out).write_text(json.dumps(view, indent=1, sort_keys=True) + "\n", encoding="utf-8")
        print(f"{len(view['products'])} product(s) captured, {len(view['missing'])} missing, "
              f"{len(view['duplicates'])} duplicated, {len(view['notReturned'])} not returned by PCM -> {args.out}")
        if view["uncoveredFields"]:
            print("PCM returned fields this tool doesn't compare (extend READ/SKIPPED): "
                  + ", ".join(view["uncoveredFields"]), file=sys.stderr)
            return 3
        return 0
    base = json.loads(Path(args.baseline).read_text(encoding="utf-8"))
    cand = json.loads(Path(args.candidate).read_text(encoding="utf-8"))
    diffs = compare(base, cand)
    for line in diffs:
        print(line)
    print(f"{len(diffs)} difference(s)")
    return 1 if diffs else 0


if __name__ == "__main__":
    sys.exit(main())
