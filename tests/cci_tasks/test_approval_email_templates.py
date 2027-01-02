#!/usr/bin/env python3
"""The approval email templates end up active and on Quote, because an alert uses no other.

create_approval_email_templates creates them over REST, where a template has neither unless the call
sets it.

Run from the repo root: python tests/cci_tasks/test_approval_email_templates.py (no org; needs requests).
"""
import csv
import json
import logging
import os
import sys
from pathlib import Path
from unittest.mock import MagicMock

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))
# tests/ itself, for the shared harness (_harness.py).
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.realpath(__file__))))
from _harness import Harness  # noqa: E402
from tasks.rlm_create_approval_email_templates import CreateApprovalEmailTemplates, TaskOptionsError  # noqa: E402

harness = Harness("approval email templates")
check = harness.equal
ROW = {"Name": "T", "DeveloperName": "T", "Subject": "s", "HtmlValue": "h", "UiType": "SFX", "RelatedEntityType": "Quote"}
PLAN = REPO / "datasets/sfdmu/qb/en-US/qb-approvals/EmailTemplate.csv"


def writes(records, ok=True, row=ROW):
    """What the task writes when the org already holds `records`."""
    task = CreateApprovalEmailTemplates.__new__(CreateApprovalEmailTemplates)
    task.logger = logging.getLogger("quiet")
    session = MagicMock()

    def query(url, params, **_):  # like the org, return only the fields asked for
        fields = params["q"].split(" FROM ")[0].replace("SELECT ", "").split(", ")
        return MagicMock(**{"json.return_value": {"records": [{f: r[f] for f in fields} for r in records]}})

    session.get.side_effect = query
    session.post.return_value.status_code = 201
    session.patch.return_value.ok = ok
    try:
        task._create_templates("https://x", session, [row], "folder")
    except (RuntimeError, TaskOptionsError):
        return "refused"
    sent = [(c[0], c[1][0].rsplit("/", 1)[1], json.loads(c[2]["data"]))
            for c in session.method_calls if c[0] in ("post", "patch")]
    return [(verb, target, body.get("IsActive"), body.get("RelatedEntityType")) for verb, target, body in sent]


def held(active, entity):
    return [{"Id": "1", "Name": "T", "IsActive": active, "RelatedEntityType": entity}]


check("a missing template is created usable", writes([]), [("post", "EmailTemplate", True, "Quote")])
check("an inactive one is repaired", writes(held(False, "Quote")), [("patch", "1", True, "Quote")])
check("one without an entity is repaired", writes(held(True, None)), [("patch", "1", True, "Quote")])
check("a usable one is left alone", writes(held(True, "Quote")), [])
check("one on another object is repaired", writes(held(True, "Order")), [("patch", "1", True, "Quote")])
check("a row with a blank entity is refused", writes([], row={**ROW, "RelatedEntityType": ""}), "refused")
check("a file without the column is refused",
      writes([], row={k: v for k, v in ROW.items() if k != "RelatedEntityType"}), "refused")
check("a space around the entity does not count", writes(held(True, "Quote"), row={**ROW, "RelatedEntityType": "Quote "}), [])
check("two templates of one name are refused, because an alert could get either",
      writes(held(False, None) + [{**held(True, "Quote")[0], "Id": "2"}]), "refused")
check("a refused repair stops the task", writes(held(False, None), ok=False), "refused")
with open(PLAN, newline="", encoding="utf-8") as f:
    check("every shipped template is on Quote", {row["RelatedEntityType"] for row in csv.DictReader(f)}, {"Quote"})

sys.exit(harness.finish())
