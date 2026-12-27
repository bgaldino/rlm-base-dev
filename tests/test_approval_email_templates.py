#!/usr/bin/env python3
"""The approval email templates end up active, because an alert uses only an active one.

create_approval_email_templates creates them over REST, where a template is inactive unless the call
says otherwise.

Run from the repo root: python tests/test_approval_email_templates.py (no org; needs requests).
"""
import json
import logging
import sys
from pathlib import Path
from unittest.mock import MagicMock

REPO = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(REPO), str(REPO / "tests")]
from _harness import Harness  # noqa: E402
from tasks.rlm_create_approval_email_templates import CreateApprovalEmailTemplates  # noqa: E402

harness = Harness("approval email templates")
check = harness.equal
ROW = {"Name": "T", "DeveloperName": "T", "Subject": "s", "HtmlValue": "h", "UiType": "SFX"}


def writes(records, ok=True):
    """What the task writes when the org already holds `records`."""
    task = CreateApprovalEmailTemplates.__new__(CreateApprovalEmailTemplates)
    task.logger = logging.getLogger("quiet")
    session = MagicMock()
    session.get.return_value.json.return_value = {"records": records}
    session.post.return_value.status_code = 201
    session.patch.return_value.ok = ok
    try:
        task._create_templates("https://x", session, [ROW], "folder")
    except RuntimeError:
        return "refused"
    return [(c[0], c[1][0].rsplit("/", 1)[1], json.loads(c[2]["data"]).get("IsActive"))
            for c in session.method_calls if c[0] in ("post", "patch")]


check("a missing template is created active", writes([]), [("post", "EmailTemplate", True)])
check("an inactive one is activated", writes([{"Id": "1", "Name": "T", "IsActive": False}]), [("patch", "1", True)])
check("an active one is left alone", writes([{"Id": "1", "Name": "T", "IsActive": True}]), [])
check("a refused activation stops the task", writes([{"Id": "1", "Name": "T", "IsActive": False}], ok=False), "refused")

sys.exit(harness.finish())
