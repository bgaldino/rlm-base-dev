"""Tests for scripts.build_harness.harness.failure.

Locks in the contract of ``classify_signature`` and ``infer_failure_signature``.
The CLI scenario runner uses ``classify_signature`` to decide whether to retry
a failed CCI step; the TUI runner shows the result in the failure banner. Both
must agree on the bucket name spellings ("transient" / "deterministic" /
"unknown") because the strings flow into JSON manifests downstream consumers
parse.
"""

from __future__ import annotations

import importlib.util
import subprocess
import sys

import pytest

from scripts.build_harness.harness.failure import (
    DETERMINISTIC_PATTERNS,
    TRANSIENT_PATTERNS,
    classify_signature,
    infer_failure_signature,
    scratch_delete_outcome,
)


class TestClassifySignatureBuckets:
    """The bucket names are part of the on-disk manifest schema."""

    @pytest.mark.parametrize("text", ["", "no signal here", "succeeded"])
    def test_returns_unknown_when_no_pattern_matches(self, text: str) -> None:
        assert classify_signature(text) == "unknown"

    @pytest.mark.parametrize(
        "text",
        [
            "Connection timed out after 30s",
            "HTTP 503 Service Unavailable",
            "got 502 from upstream",
            "rate limited: 429",
            "connection reset by peer",
            "name or service not known: na123.salesforce.com",
        ],
    )
    def test_transient_patterns_classify_as_transient(self, text: str) -> None:
        assert classify_signature(text) == "transient"

    @pytest.mark.parametrize(
        "text",
        [
            "INVALID FIELD: Foo__c does not exist",
            "Traceback (most recent call last):",
            "AssertionError: expected 1 got 2",
            "validation error: bad config",
            "KeyError: 'missing'",
            "yaml.parser.ParserError: bad indent",
            "command not found: cci",
        ],
    )
    def test_deterministic_patterns_classify_as_deterministic(self, text: str) -> None:
        assert classify_signature(text) == "deterministic"

    def test_case_insensitive(self) -> None:
        assert classify_signature("TIMED OUT") == "transient"
        assert classify_signature("traceback") == "deterministic"
        assert classify_signature("TraceBack") == "deterministic"

    def test_transient_takes_priority_over_deterministic(self) -> None:
        # "timed out" comes first in TRANSIENT_PATTERNS; if a line happens to
        # contain both flavors of substring (rare but possible), the transient
        # check runs first. Pin this behavior so the retry policy is stable.
        text = "Traceback: connection timed out"
        assert "timed out" in TRANSIENT_PATTERNS
        assert "traceback" in DETERMINISTIC_PATTERNS
        assert classify_signature(text) == "transient"


class TestInferFailureSignature:
    def test_empty_input_returns_empty_string(self) -> None:
        assert infer_failure_signature([]) == ""

    def test_picks_last_error_line_walking_backwards(self) -> None:
        lines = [
            "Step 1: ok",
            "Step 2: error A",
            "Step 3: error B",
            "Done",
        ]
        # Walks in reverse; "Done" has no error keyword, "error B" matches first.
        assert infer_failure_signature(lines) == "Step 3: error B"

    def test_skips_cci_help_noise(self) -> None:
        # CCI prints these on every non-zero exit; they should never surface
        # as the failure signature even though they appear at the very end.
        lines = [
            "AssertionError: thing broke",
            "Run cci error --help for more details",
            "See debugging errors in the CCI docs",
        ]
        assert infer_failure_signature(lines) == "AssertionError: thing broke"

    def test_falls_back_to_last_line_when_no_error_keyword(self) -> None:
        lines = ["INFO: starting", "INFO: working", "INFO: done"]
        assert infer_failure_signature(lines) == "INFO: done"

    def test_strips_trailing_whitespace_on_returned_line(self) -> None:
        lines = ["  Traceback (most recent call last):  \n"]
        assert infer_failure_signature(lines) == "Traceback (most recent call last):"

    def test_recognizes_all_keyword_variants(self) -> None:
        for keyword in ["error", "exception", "failed", "traceback"]:
            lines = ["benign", f"Something {keyword} happened", "tail"]
            assert infer_failure_signature(lines) == f"Something {keyword} happened"

    def test_handles_iterables_not_just_lists(self) -> None:
        # Generators, deques, etc. are valid inputs (the CLI passes a deque
        # tail buffer). Confirm we materialize before reversing.
        gen = (line for line in ["info", "an error occurred", "tail"])
        assert infer_failure_signature(gen) == "an error occurred"

    def test_blank_lines_in_input_are_treated_as_no_keyword(self) -> None:
        lines = ["error: real failure", "", "   "]
        # Walks backward: "   " (no keyword) then "" (no keyword) then "error:..."
        assert infer_failure_signature(lines) == "error: real failure"


_ADVICE = "Use `cci org remove demo` to remove it from your keychain."
_SKIP = "Skipping org deletion: the scratch org does not exist."


@pytest.mark.parametrize("exit_code, lines, expected", [
    (0, [], ("deleted", "")),
    (0, ["[01/02/27 10:00:00] Deleting scratch org", "Successfully marked scratch org x for deletion"], ("deleted", "")),
    (0, ["Failed to delete scratch org", _ADVICE], ("refused", "Failed to delete scratch org")),
    (0, ["[Errno 28] No space left on device", _ADVICE], ("refused", "[Errno 28] No space left on device")),
    (1, ["Error: Org demo is not a scratch org", "Run this command for more information about debugging errors: cci error --help"],
     ("refused", "Error: Org demo is not a scratch org")),
    (1, [], ("refused", "exit code 1")),
    (0, [f"[01/02/27 10:00:00] {_SKIP}"], ("skipped", "CumulusCI has no record that the org was created, so it did not try")),
])
def test_scratch_delete_outcome(exit_code, lines, expected) -> None:
    assert scratch_delete_outcome(exit_code, lines) == expected


@pytest.mark.skipif(importlib.util.find_spec("cumulusci") is None, reason="needs CumulusCI, for its own text")
@pytest.mark.parametrize("columns", [40, 80])
def test_the_skip_is_recognised_in_what_cumulusci_prints(monkeypatch, columns) -> None:
    """Its own code logs it here, for an org that is a stand-in, and wraps it at the terminal's width.

    In a process of its own: importing CumulusCI empties the path of this repository's `tasks` package.
    """
    monkeypatch.setenv("COLUMNS", str(columns))
    code = (
        "import logging\nfrom types import SimpleNamespace\nfrom cumulusci.cli.logger import init_logger\n"
        "from cumulusci.core.config.scratch_org_config import ScratchOrgConfig\ninit_logger()\n"
        "org = SimpleNamespace(created=False, logger=logging.getLogger('cumulusci'))\n"
        "ScratchOrgConfig.delete_org(org)\n"
    )
    printed = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True).stdout
    assert (len(printed.strip().splitlines()) > 1) == (columns == 40)
    assert scratch_delete_outcome(0, printed.splitlines())[0] == "skipped"
