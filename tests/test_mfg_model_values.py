#!/usr/bin/env python3
"""Every picklist value a manufacturing constraint model names is a Value in the catalog plan.

The configurator engine compares an attribute's stored `AttributePicklistValue.Value`, not its Name or Code. The fuel
cell's CSA certificate once had the Name `CSA_C22.2`, which the model lists, and another Value, so choosing it
failed with "not in domain" and none of its rules ran.

A model field belongs to a catalog attribute when it has the attribute's DeveloperName. For those with a
picklist, this checks the values the field can take, its default, and those that rules, filters and tables compare it with.

Run from the repo root: python tests/test_mfg_model_values.py (no org, no dependencies).
"""
import csv
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _harness import Harness  # noqa: E402

harness = Harness("mfg model values")
check = harness.equal
REPO = Path(__file__).resolve().parents[1]
CATALOG = REPO / "datasets/sfdmu/mfg/en-US/mfg-pcm"
MODELS = REPO / "datasets/constraints/mfg"

STRING = r'"((?:[^"\\]|\\.)*)"'
DEFINE = re.compile(r"^\s*define\s+(\w+)\s+\[(.*)\]\s*$", re.M)
FIELD = re.compile(r"^\s*string\s+(\w+)\s*=\s*(.+?);\s*(?://.*)?$", re.M)
# An annotation line right above the field it is for.
DEFAULT = re.compile(rf"^\s*@\([^\n]*\bdefaultValue\s*=\s*{STRING}[^\n]*\)\s*\n\s*string\s+(\w+)", re.M)
# A filterExpression is itself a quoted string, so its values have single quotes.
COMPARED = re.compile(rf"\b(\w+)\s*[!=]=\s*(?:{STRING}|'([^']*)')")
TABLE = re.compile(r"\btable\(([\w\s,]+?),\s*((?:\{[^}]*\}[\s,]*)+)\)")


def rows(name):
    with open(CATALOG / name, encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def named(text):
    """{field: every string value the model text gives it or compares it with}"""
    lists = {name: re.findall(STRING, body) for name, body in DEFINE.findall(text)}
    found = {}
    for field, right in FIELD.findall(text):
        # A list, one string, or a define's name. Anything else is computed, and names no value.
        if right[0] in '["':
            found.setdefault(field, set()).update(re.findall(STRING, right))
        elif right in lists:
            found.setdefault(field, set()).update(lists[right])
    for value, field in DEFAULT.findall(text):
        found.setdefault(field, set()).add(value)
    for field, double, single in COMPARED.findall(text):
        found.setdefault(field, set()).add(double or single)
    for fields, body in TABLE.findall(text):
        for row in re.findall(r"\{([^}]*)\}", body):
            for field, value in zip(re.findall(r"\w+", fields), re.findall(STRING, row)):
                found.setdefault(field, set()).add(value)
    return found


def unknown(text, picklists):
    """[(field, value)] the model names and the attribute's picklist does not hold as a Value."""
    return sorted((field, value) for field, values in named(text).items() if field in picklists
                  for value in values - picklists[field])


values = {}
for row in rows("AttributePicklistValue.csv"):
    values.setdefault(row["Picklist.Name"], set()).add(row["Value"])
PICKLISTS = {row["DeveloperName"]: values[row["Picklist.Name"]] for row in rows("AttributeDefinition.csv")
             if row["Picklist.Name"] in values}

models = sorted(MODELS.glob("*/blobs/*.ffxblob"))
check("both manufacturing models are read", [m.parent.parent.name for m in models], ["fuelCell", "genSet"])
for path in models:
    text = path.read_text(encoding="utf-8")
    check(f"{path.parent.parent.name}: every value is one the catalog stores", unknown(text, PICKLISTS), [])
    # A model whose fields no longer match an attribute by name would pass the line above unread.
    read = {field for field in named(text) if field in PICKLISTS}
    want = {"fuelCell": {"Fuel_Type", "gc_certificate"},
            "genSet": {"Voltage", "DutyRating", "standardsAndCompliance", "seismicCertification",
                       "specialApplication", "applicationEmissionCertification", "controlPlacement",
                       "controlLanguage"}}[path.parent.parent.name]
    check(f"{path.parent.parent.name}: the attributes its rules use are read", want - read, set())

# The check itself: the defect it was written for, in each form these models use to name a value.
known = {"Cert": {"NONE", "UL2200 & CSA C22.2"}}
for label, text in (("a list", 'string Cert = ["NONE", "CSA_C22.2"];'),
                    ("a define", 'define CERTS ["NONE", "CSA_C22.2"]\n    string Cert = CERTS;'),
                    ("a default", '@(defaultValue = "CSA_C22.2")\n    string Cert = CERTS;'),
                    ("a rule", 'require(Cert == "CSA_C22.2", battery[Battery] == 2);'),
                    ("a filter", """@(filterExpression = "(parent.Cert=='CSA_C22.2')?A==true:B==true")"""),
                    ("a table", 'constraint(table(Fuel,Cert,{"H2","NONE"},{"H2","CSA_C22.2"}), "text")')):
    check(f"a value the catalog does not store is caught in {label}", unknown(text, known), [("Cert", "CSA_C22.2")])
check("a field that is no attribute is left alone", unknown('string Bay = ["load"];', known), [])

sys.exit(harness.finish())
