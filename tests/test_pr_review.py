#!/usr/bin/env python3
"""Offline tests: `verify` in scripts/ai/pr_review.py stops on a failed `gh` call. Usage: python tests/test_pr_review.py"""
import contextlib
import io
import json
import subprocess
import sys
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts" / "ai"))
import pr_review  # noqa: E402
from _harness import Harness  # noqa: E402

harness = Harness("pr review")


def _reply(code, cursor=None, err=""):
    nodes = [{"id": "T", "isResolved": True, "comments": {"nodes": []}}]
    threads = {"pageInfo": {"hasNextPage": bool(cursor), "endCursor": cursor}, "nodes": nodes}
    body = {"data": {"repository": {"pullRequest": {"reviewThreads": threads}}}}
    return subprocess.CompletedProcess([], code, json.dumps(body), err)


def _verify(*replies):
    """Run `verify` against the fake replies. Returns (return value or SystemExit code, stdout)."""
    out = io.StringIO()
    with mock.patch.object(pr_review, "_run", side_effect=replies), contextlib.redirect_stdout(out):
        try:
            return pr_review.cmd_verify("o/r", 7), out.getvalue()
        except SystemExit as exc:  # a string code: Python prints it to stderr and exits 1
            return exc.code, out.getvalue()


def test_failed_call_is_a_tool_error_on_every_page():
    for page, replies in ((1, [_reply(1, err="HTTP 503\n(request failed)\n")]),
                          (2, [_reply(0, "c1"), _reply(1, err="HTTP 503\n(request failed)\n")])):
        code, out = _verify(*replies)
        harness.equal(f"page {page}: one-line tool error", code,
                      f"Could not read page {page} of PR #7 threads in o/r (gh exit 1): HTTP 503 (request failed)")
        harness.equal(f"page {page}: no count printed", out, "")


def test_successful_calls_are_unchanged():
    code, out = _verify(_reply(0, "c1"), _reply(0))
    harness.equal("ok: exit", code, 0)
    harness.check("ok: count printed", "2 thread(s), 0 unresolved" in out, out)


if __name__ == "__main__":
    sys.exit(harness.run_groups(globals()))
