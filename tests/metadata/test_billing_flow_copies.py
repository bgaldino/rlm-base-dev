#!/usr/bin/env python3
"""
The Invoice "Apply Payment" flows ship in two bundles that can each be deployed on their own
(post_billing, post_collections), so each carries its own copy. Whichever bundle
deploys last wins, so a fix made in one copy and not the others silently reverts. This fails
when the copies drift.

    python tests/metadata/test_billing_flow_copies.py

Stdlib only.
"""
import os
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent.parent
BUNDLES = ("post_billing", "post_collections")
FLOWS = ("RLM_Apply_Payments_on_Invoice", "RLM_Apply_Payment_To_Invoice_Lines")

# tests/ itself, for the shared harness (_harness.py).
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.realpath(__file__))))
from _harness import Harness  # noqa: E402  (tests/ is on sys.path when run directly)

harness = Harness("billing flow copies")
for flow in FLOWS:
    paths = [REPO / "unpackaged" / b / "flows" / f"{flow}.flow-meta.xml" for b in BUNDLES]
    missing = [str(p.relative_to(REPO)) for p in paths if not p.is_file()]
    drifted = []
    if not missing:
        reference = paths[0].read_bytes()
        drifted = [str(p.relative_to(REPO)) for p in paths[1:] if p.read_bytes() != reference]
    problem = (f"missing {', '.join(missing)}" if missing else
               f"differs from unpackaged/post_billing/flows/: {', '.join(drifted)}")
    harness.check(f"{flow} is identical in {', '.join(BUNDLES)}", not (missing or drifted),
                  f"{problem}. Edit the post_billing copy, then copy it to the other bundles.")
sys.exit(harness.finish())
