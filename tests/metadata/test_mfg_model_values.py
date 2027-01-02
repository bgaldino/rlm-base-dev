#!/usr/bin/env python3
"""The manufacturing constraint models and the catalog plan agree on every picklist value, both ways.

The configurator engine compares an attribute's stored `AttributePicklistValue.Value`, not its Name or Code. The fuel
cell's CSA certificate once had the Name `CSA_C22.2`, which the model lists, and another Value, so choosing it
failed with "not in domain" and none of its rules ran. So:

- every value a model gives such an attribute, or compares it with, is a Value of the attribute's picklist;
- every Value of the picklist is in each list a model declares for the attribute. A type that may have several values but
  not all is refused too; none does today.

A model field belongs to a catalog attribute when it has the attribute's DeveloperName, letter for letter.

Comments are dropped first. These forms are read, over one line or several, F being such a field:

- `define NAME ["a", "b"]`, and `string F = NAME;`, `string F = ["a", "b"];`, `string F = "a";`
- `@(defaultValue = "a")` among the annotations right before a `string F`
- `F == "a"`, `F != "a"`, and the same with single quotes inside a `filterExpression`
- `table(F, G, {"a", "b"}, ...)`

Any other string, or name of a `define` that is not of numbers, in a statement that names F fails the test ("cannot
read"), unless it is known not to be a value: a message, the words of a `rule(..., "disable" or "hide", "attribute", "F")`,
a `regexpreplace` whose pattern is a `define`, or `domainComputation`. So does an F that is not a `string`. When a model needs a new form, add it here.

The generator set model also counts generators by voltage, for the switchgear's breakers. Checked by text: every rating up
to 600 V is in both low-voltage counts, each medium-voltage count takes its low one from its own relation, and the
relation to owned generators is closed (the engine may not add any) and has no upper limit.
The terminal housings are chosen by voltage (four `exclude` rules), and the right-entry housing arrangement has the entrance type "Right".
The generator line type is split, so a line of quantity above 1 becomes one generator line per generator.

Not followed: a value F is compared with through another field, as `entranceType == controlPlacement` does.

Run from the repo root: python tests/metadata/test_mfg_model_values.py (no org, no dependencies).
"""
import csv
import os
import re
import signal
import sys
from pathlib import Path

# tests/ itself, for the shared harness (_harness.py).
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.realpath(__file__))))
from _harness import Harness  # noqa: E402

harness = Harness("mfg model values")
check = harness.equal
REPO = Path(__file__).resolve().parents[2]
CATALOG = REPO / "datasets/sfdmu/mfg/en-US/mfg-pcm"
MODELS = REPO / "datasets/constraints/mfg"

# Each string becomes #<its number># before anything else is matched, so no pattern below meets a quote, or a comma,
# bracket or `//` that is inside a string.
TOKEN = re.compile(r'"((?:[^"\\]|\\.)*)"|//[^\n]*|/\*.*?\*/', re.S)
S = r"#(\d+)#"
# One way only to match each character, or a long list with no end takes for ever. Items need a comma between them.
ITEMS = r"\[\s*((?:#\d+#\s*,\s*)*(?:#\d+#\s*)?)\]"
DEFINE = re.compile(rf"\bdefine\s+(\w+)\s+(?:{ITEMS}|{S})")
FIELD = re.compile(rf"((?:@\([^()]*\)\s*)*)\b(\w+(?:\(\d+\))?)\s+(\w+)\s*=(?!=)\s*([^;]*);")
COMPARED = re.compile(rf"\b(\w+)\s*[!=]=\s*{S}")
TABLE = re.compile(r"\btable\(([\w\s,]+?),\s*((?:\{[^}]*\}[\s,]*)+)\)")
FILTER = re.compile(rf"\bfilterExpression\s*=\s*{S}")
NOT_VALUES = [re.compile(p) for p in (
    rf"\bdomainComputation\s*=\s*{S}",
    rf"\bregexpreplace\(\s*\w+\s*,\s*\w+\s*,\s*{S}\s*\)",
    rf"\b(?:constraint|require)\(.*,\s*{S}\s*\)\s*$",
    rf"\bmessage\(.*?,\s*{S}(?:\s*,\s*{S})?\s*\)\s*$")]
RULE = re.compile(rf"\brule\(.*,\s*{S}\s*,\s*{S}\s*,\s*{S}\s*\)\s*$", re.S)


def numbers(text):
    return [int(n) for n in re.findall(S, text)]


def compare(source, picklists):
    """Every disagreement of a model's text with {attribute: its picklist's Values}, and every form not read."""
    strings, problems = [], []

    def token(match):
        if match[1] is None:
            return " "
        strings.append(match[1])
        return f"#{len(strings) - 1}#"

    text = TOKEN.sub(token, source)
    read = set()  # the numbers of the strings accounted for
    lists = {}  # the defines read as a list
    names = set(re.findall(r"\bdefine\s+(\w+)\b(?!\s+\[?\s*-?\d)", text))  # every define but those of numbers

    def value(field, number):
        read.add(number)
        if field in picklists and strings[number] not in picklists[field]:
            problems.append((field, "not in the catalog", strings[number]))

    for name, items, single in DEFINE.findall(text):
        read.update(numbers(items) or [int(single or -1)])
        if not single:
            lists[name] = numbers(items)

    for annotations, kind, field, right in FIELD.findall(text):
        if field not in picklists:
            continue
        right = right.strip()
        single, listed = re.fullmatch(S, right), re.fullmatch(ITEMS, right)
        domain = lists.get(right, numbers(right) if listed else None)
        if kind != "string" or (domain is None and not single):
            problems.append((field, "cannot read", f"{kind} {field} = {right}"))
            continue
        for number in domain if domain is not None else [int(single[1])]:
            value(field, number)
        for number in re.findall(rf"\bdefaultValue\s*=\s*{S}", annotations):
            value(field, int(number))
        if domain is not None:
            missing = picklists[field] - {strings[n] for n in domain}
            problems += [(field, "not in the model's list", v) for v in sorted(missing)]

    for field, number in COMPARED.findall(text):
        value(field, int(number))
    for fields, body in TABLE.findall(text):
        for row in re.findall(r"\{([^}]*)\}", body):
            for field, cell in zip(re.findall(r"\w+", fields), row.split(",")):
                if re.fullmatch(S, cell.strip()):
                    value(field, numbers(cell)[0])
    for number in map(int, FILTER.findall(text)):
        inside = strings[number]
        for field, single in re.findall(r"\b(\w+)\s*[!=]=\s*'([^']*)'", inside):
            if field in picklists and single not in picklists[field]:
                problems.append((field, "not in the catalog", single))
        rest = re.sub(r"\b\w+\s*[!=]=\s*'[^']*'", "", inside)
        if "'" not in rest and '"' not in rest:
            read.add(number)

    for statement in text.split(";"):
        for pattern in NOT_VALUES:
            for found in re.finditer(pattern.pattern, statement, re.S):
                read.update(int(n) for n in found.groups() if n)
        rule = RULE.search(statement)
        if rule and strings[int(rule[1])] in ("disable", "hide") and strings[int(rule[2])] == "attribute":
            read.update(map(int, rule.groups()))
        words = set(re.findall(r"\w+", re.sub(S, lambda m: strings[int(m[1])], statement)))
        unread = [strings[n] for n in numbers(statement) if n not in read]
        unread += re.findall(r"'[^']*'", statement)
        # A define by its name, other than in the define itself, as the whole of a declaration, or in a regexpreplace.
        rest = FIELD.sub(lambda m: m[1] + ("" if m[4].strip() in lists else m[4]), DEFINE.sub("", statement + ";"))
        rest = re.sub(r"\bregexpreplace\([^()]*\)", "", rest)
        unread += [name for name in sorted(names) if re.search(rf"\b{name}\b", rest)]
        problems += [(field, "cannot read", what) for field in sorted(words & set(picklists)) for what in unread]
    return sorted(set(problems))


def rows(name):
    with open(CATALOG / name, encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


values = {}
for row in rows("AttributePicklistValue.csv"):
    values.setdefault(row["Picklist.Name"], set()).add(row["Value"])
PICKLISTS = {row["DeveloperName"]: values[row["Picklist.Name"]] for row in rows("AttributeDefinition.csv")
             if row["Picklist.Name"] in values}
# The picklist attributes each model declares. A renamed attribute or field would otherwise go unread.
DECLARED = {"fuelCell": {"Fuel_Type", "gc_certificate"},
            "genSet": {"Voltage", "DutyRating", "standardsAndCompliance", "seismicCertification", "specialApplication",
                       "applicationEmissionCertification", "controlPlacement", "controlLanguage"}}
# Not read, because the case differs. `powerKW` holds whole numbers where the picklist of `powerkW` has texts, and
# `voltage` is the heaters' own, not the generators' `Voltage`.
OTHER_CASE = {"fuelCell": set(), "genSet": {"powerKW", "voltage"}}

models = {path.parent.parent.name: path.read_text(encoding="utf-8") for path in sorted(MODELS.glob("*/blobs/*.ffxblob"))}
check("both manufacturing models are read", sorted(models), sorted(DECLARED))
for name, source in models.items():
    check(f"{name}: model and catalog agree, and every form is read", compare(source, PICKLISTS), [])
    uncommented = TOKEN.sub(lambda m: " " if m[1] is None else "#0#", source)
    fields = {field for _, _, field, _ in FIELD.findall(uncommented)}
    check(f"{name}: the picklist attributes it declares", fields & set(PICKLISTS), DECLARED[name])
    lower = {attribute.lower() for attribute in PICKLISTS}
    check(f"{name}: fields that match an attribute but for upper and lower case",
          {field for field in fields - set(PICKLISTS) if field.lower() in lower}, OTHER_CASE[name])

# The switchgear's counts of quoted and owned generators.
genset = TOKEN.sub(lambda m: " " if m[1] is None else m[0], models["genSet"])
low = {rating for rating in PICKLISTS["Voltage"] if int(rating.split("/")[1]) <= 600}
for count, relation, total in (("generatorcount", "generators", "GeneratorSet"),
                               ("AssetGeneratorcount", "assetVoltages", "VoltageConnection")):
    counted = re.search(rf"\bint lv{count} = ([^;]*);", genset)
    check(f"genSet: ratings up to 600 V in lv{count}",
          sorted(re.findall(rf'\b{relation}\.count\(Voltage=="([^"]*)"\)', counted[1] if counted else "")), sorted(low))
    check(f"genSet: mv{count} is the rest of its own relation",
          f"int mv{count} = {relation}[{total}] - lv{count};" in genset, True)
check("genSet: the relation to owned generators is closed and has no upper limit",
      bool(re.search(r'@\(sourceContextNode = "Asset", closeRelation = true\)\s*relation assetVoltages : VoltageConnection;',
                     genset)), True)

# The terminal housing of a generator follows its voltage; the right-entry arrangement enters on the right.
for housing, limit in (("TerminalHousing_Bottom_LV", "> 600"), ("TerminalHousing_Top_LV", "> 600"),
                       ("TerminalHousing_Bottom_MV_HV", "<= 600"), ("TerminalHousing_Top_MV_HV", "<= 600")):
    check(f"genSet: {housing} is excluded when Voltage3 {limit}",
          f"exclude(Voltage3 {limit}, BoxArrangements[{housing}]);" in genset, True)
right = re.search(r'type HousingArrangement_Right : HousingArrangement \{\s*string entranceType = "([^"]*)";', genset)
check("genSet: the right-entry housing arrangement has the entrance type Right", right[1] if right else None, "Right")
check("genSet: the generator line type is split",
      bool(re.search(r"@\(split = true\)\s*type GeneratorSet : LineItem \{", genset)), True)

# The check itself.
known = {"Cert": {"NONE", "CSA"}}
GOOD = 'string Cert = ["NONE", "CSA"];'
for label, source in {
    "a list": GOOD,
    "a list over several lines": 'string Cert = [\n  "NONE", // none\n  "CSA"\n];',
    "a list before a comment": GOOD + ' /* "OLD" */',
    "a define with a comment": 'define CERTS [ "NONE",\n "CSA"] // "OLD"\nstring Cert = CERTS;',
    "a single value, in a type for one of them": 'string Cert = "CSA";',
    "a rule that is commented out": GOOD + '\n// require(Cert == "OLD", a[A] == 1);\n/* Cert == "OLD"\n */',
    "a message": 'require(Cert == "CSA", a[A] == 1, "Cert is a word; // and this, too");',
    "a message with a level": 'message(Cert == "CSA", "Cert", "Info");',
    "a message without one": 'message(Cert == "CSA", "Cert");',
    "a pattern by name": 'define DIGITS "^([0-9]+)$"\nint N = strtoint(regexpreplace(Cert, DIGITS, "$1"), 0);',
    "a number by name": 'define MAX 5\n' + GOOD + ' constraint(Cert == "CSA" -> n < MAX);',
    "a field that is no attribute": 'string Bay = ["load"]; int Size2 = [1, 2];',
}.items():
    check(f"accepted: {label}", compare(source, known), [])
for label, source in {
    "a list": 'string Cert = ["NONE", "CSA", "OLD"];',
    "a list over several lines": 'string Cert = [\n  "NONE", "CSA",\n  "OLD"\n];',
    "a define": 'define CERTS ["NONE", "CSA", "OLD"] // all\nstring Cert = CERTS;',
    "a single value": 'string Cert = "OLD";',
    "a default": '@(defaultValue = "OLD")\n@(other = 1)\n' + GOOD,
    "a default on the field's line": '@(defaultValue = "OLD") ' + GOOD,
    "a rule": 'require(Cert == "OLD", a[A] == 2);',
    "a filter": '@(filterExpression = "(parent.Cert==\'OLD\')?A==true:B==true") relation x : X;',
    "a table": 'constraint(table(Fuel, Cert, {"H2", "NONE"}, {"H2", "OLD"}), "text");',
}.items():
    check(f"caught, a value the catalog lacks: {label}", compare(source, known), [("Cert", "not in the catalog", "OLD")])
for label, source in {"a list": 'string Cert = ["NONE"];', "a define": 'define CERTS ["NONE"]\nstring Cert = CERTS;'}.items():
    check(f"caught, an option the model lacks: {label}", compare(source, known), [("Cert", "not in the model's list", "CSA")])
for label, source in {
    "a list with a comma missing": 'string Cert = ["NONE" "CSA"];',
    "a list by name with a comma missing": 'define CERTS ["NONE" "CSA"]\nstring Cert = CERTS;',
    "a list with a comma missing, by name in a rule": 'define CERTS ["OLD" "CSA"]\nint n = 1;\nconstraint(Cert in CERTS);',
    "a define in single quotes": "define OLD 'OLD'\nint n = 1;\nconstraint(Cert == OLD);",
    "a define of a define": 'define OLD "OLD"\ndefine ALSO OLD\nint n = 1;\nconstraint(Cert == ALSO);',
    "a comparison the other way round": 'require("CSA" == Cert, a[A] == 1);',
    "a rule that sets a value": 'rule(x, "hide", "attribute", "Cert", "value", ["CSA"]);',
    "a rule with another action": 'rule(x, "set", "attribute", "Cert");',
    "a list by name in a rule": 'define CERTS ["NONE", "CSA"]\n' + GOOD + ' constraint(Cert in CERTS);',
    "a list by name in another field": 'define OLDS ["OLD"]\nboolean old = Cert in OLDS;',
    "a string by name in a rule": 'define OLD "OLD"\nconstraint(Cert == OLD -> a[A] == 1);',
    "a string by name in a default": 'define OLD "OLD"\n@(defaultValue = OLD)\n' + GOOD,
    "a string by name in a table": 'define OLD "OLD"\nconstraint(table(Fuel, Cert, {"H2", OLD}), "text");',
    "single quotes": "constraint(Cert == 'OLD' -> a[A] == 1);",
    "a list in a rule": 'constraint(Cert in ["NONE", "CSA"]);',
    "a function": 'constraint(strcontain(Cert, "CSA"));',
    "a computed value": 'string Cert = parent(Cert);',
    "a number": 'int Cert = [1, 2];',
    "a filter with another form": '@(filterExpression = "\'CSA\'==parent.Cert") relation x : X;',
}.items():
    check(f"refused, a form that is not read: {label}",
          {problem[:2] for problem in compare(source, known)}, {("Cert", "cannot read")})


def too_slow(*_):
    raise TimeoutError


# Text that nearly matches a pattern with a repetition in it, many times over. Each takes well under a second.
signal.signal(signal.SIGALRM, too_slow)
for label, source in {
    "a define's list with no end": 'define CERTS ["a"' + ' "a"' * 3000,
    "a field's list with no end": 'string Cert = ["a"' + ' "a"' * 3000 + ";",
    "a list with commas and no end": 'string Cert = [' + '"a" , ' * 3000 + ";",
    "annotations with no field": '@(a = "b") ' * 1000,
    "a table with no end": 'constraint(table(Fuel, Cert, ' + '{"H2", "CSA"} , ' * 3000,
}.items():
    signal.alarm(30)
    try:
        compare(source, known)
        finished = True
    except TimeoutError:
        finished = False
    signal.alarm(0)
    check(f"read in time: {label}", finished, True)

sys.exit(harness.finish())
