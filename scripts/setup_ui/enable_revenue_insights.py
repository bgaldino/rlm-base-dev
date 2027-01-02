#!/usr/bin/env python3
"""Switch on Revenue Insights in Setup > Revenue Settings.

    .venv-ui/bin/python scripts/setup_ui/enable_revenue_insights.py --org <username> --outputdir <folder>
    .venv-ui/bin/python scripts/setup_ui/enable_revenue_insights.py --check

Normally run by ``cci task run enable_revenue_insights --org <cci_alias>``. ``--org`` takes what
``sf org open -o`` takes: a username or an ``sf`` alias. For a scratch org the task adds
``--scratch-org``; without it the script stops if Salesforce asks for a new password.

One switch and nothing else: the Data Cloud switch beside it (``revInsightsDataCloudEnabled``) is never
clicked or changed; on a failure, the diagnostics may record the state of the inputs on the page, that one
included. A switch that is already on is not clicked. Success means it read "on" again after a
reload of the page. Exit 0 on success, 1 on failure, 3 when ``--check`` finds something to install,
4 when it finds that the browser ``CHROME_BINARY`` names does not start.
"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from setup_page import Control, check_installed, run_step, turn_on_pages  # noqa: E402

_INSIGHTS = 'input[name="revenueInsightsEnabled"]'

REVENUE_INSIGHTS = Control(
    "Revenue Insights", "runtime_revenue_admin_console-rev-lifecycle-mgmt-settings",
    # Two labels enclose the checkbox, as for Document Builder on the same page; the inner one is the switch.
    _INSIGHTS, f"lightning-primitive-input-toggle label:has({_INSIGHTS})")

PAGES = (("/lightning/setup/RevenueSettings/home", (REVENUE_INSIGHTS,)),)


def steps(page, results):
    turn_on_pages(page, results, PAGES)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--check", action="store_true", help="only check that Playwright and its browser work")
    parser.add_argument("--org", help="username or sf alias")
    parser.add_argument("--scratch-org", help="CumulusCI's name of the same org, only if it is a scratch org")
    parser.add_argument("--outputdir", help="folder for result.json and timeline.jsonl")
    args = parser.parse_args(argv)
    if args.check:
        return check_installed()
    if not args.org or not args.outputdir:
        parser.error("--org and --outputdir are required")
    return run_step(steps, args.org, args.outputdir, scratch_org=args.scratch_org)


if __name__ == "__main__":
    sys.exit(main())
