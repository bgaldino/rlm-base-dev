#!/usr/bin/env python3
"""Does every data plan query the lookup field whose link its CSV carries?

SFDMU writes a lookup only when the query names the lookup field itself (`EmailTemplateId`). A
query that names just the relationship (`EmailTemplate.Name`) loads the row with an empty lookup:
SFDMU drops the field with a warning ("Referenced field removed from the script query") and exits
0. The approval alerts of `qb-approvals` were built without their email templates that way.

The approval alerts also need each template they name to be in the plan's own EmailTemplate.csv,
which `create_approval_email_templates` creates the templates from.

Run: `python tests/test_sfdmu_lookup_links.py` (offline, no org).
"""
import csv
import json
import pathlib
import re
import sys
import tempfile
import unittest

REPO = pathlib.Path(__file__).resolve().parent.parent
PLANS = REPO / "datasets" / "sfdmu"
WRITES = {"insert", "update", "upsert"}
QUERY = re.compile(r"select\s+(.*?)\s+from\s+(\w+)", re.I | re.S)


def lookup_field(relationship):
    return relationship[:-3] + "__c" if relationship.endswith("__r") else relationship + "Id"


def rows(path):
    with open(path, newline="", encoding="utf-8-sig") as fh:
        return list(csv.DictReader(fh))


def unlinked(plan_dir):
    """(object, relationship) for each CSV link that no pass writing the object can store."""
    export = json.loads((plan_dir / "export.json").read_text(encoding="utf-8"))
    sets = [{"objects": export.get("objects", [])}] + export.get("objectSets", [])
    fields, written = {}, set()
    for entry in (o for s in sets for o in s.get("objects", [])):
        match = QUERY.search(entry["query"])
        if entry.get("excluded") or str(entry.get("operation", "")).lower() not in WRITES or not match:
            continue
        name = match.group(2)
        written.add(name)
        fields.setdefault(name, set()).update(f.strip().lower() for f in match.group(1).split(","))
    found = []
    for name in sorted(written):
        paths = [plan_dir / f"{name}.csv", *plan_dir.glob(f"objectset_source/object-set-*/{name}.csv")]
        carried = {column.split(".")[0] for path in paths if path.exists() for row in rows(path)
                   for column, value in row.items() if column and "." in column and "$$" not in column and value}
        queried = {f.split(".")[0] for f in fields[name] if "." in f}
        found += [(name, rel) for rel in sorted(carried)
                  if rel.lower() in queried and lookup_field(rel).lower() not in fields[name]]
    return found


class LookupLinks(unittest.TestCase):
    def plan(self, query, operation="Upsert"):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        plan = pathlib.Path(tmp.name)
        (plan / "export.json").write_text(json.dumps(
            {"objectSets": [{"objects": [{"query": query, "operation": operation}]}]}), encoding="utf-8")
        (plan / "Child.csv").write_text("Name,Parent.Name\nA,P\n", encoding="utf-8")
        return plan

    def test_a_relationship_without_its_lookup_field_is_found(self):
        self.assertEqual(unlinked(self.plan("SELECT Name, Parent.Name FROM Child")), [("Child", "Parent")])

    def test_the_lookup_field_satisfies_it(self):
        self.assertEqual(unlinked(self.plan("SELECT Name, ParentId, Parent.Name FROM Child")), [])

    def test_an_object_that_is_only_read_is_not_checked(self):
        self.assertEqual(unlinked(self.plan("SELECT Name, Parent.Name FROM Child", "Readonly")), [])

    def test_every_plan_links_what_its_csv_carries(self):
        plans = sorted(p.parent for p in PLANS.rglob("export.json"))
        self.assertGreater(len(plans), 10)
        found = {str(p.relative_to(REPO)): unlinked(p) for p in plans}
        self.assertEqual({p: f for p, f in found.items() if f}, {})

    def test_every_approval_alert_names_a_template_the_plan_ships(self):
        plan = PLANS / "qb" / "en-US" / "qb-approvals"
        shipped = {row["Name"] for row in rows(plan / "EmailTemplate.csv")}
        alerts = rows(plan / "ApprovalAlertContentDef.csv")
        self.assertTrue(alerts)
        self.assertEqual([a["Name"] for a in alerts if a["EmailTemplate.Name"] not in shipped], [])


if __name__ == "__main__":
    unittest.main(argv=sys.argv)
