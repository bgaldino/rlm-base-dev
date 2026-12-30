#!/usr/bin/env python3
"""Turn on the three Document Generation controls that ``prepare_docgen`` needs.

    export PLAYWRIGHT_BROWSERS_PATH=0  # the browser inside .venv-ui; the task sets this itself
    .venv-ui/bin/python scripts/setup_ui/enable_document_builder.py --org <username> --outputdir <folder>
    .venv-ui/bin/python scripts/setup_ui/enable_document_builder.py --check

Normally run by ``cci task run enable_document_builder_toggle --org <cci_alias>``. ``--org`` takes
what ``sf org open -o`` takes: a username or an ``sf`` alias. For a scratch org the task adds
``--scratch-org``; without it the script stops if Salesforce asks for a new password.

A control that is already on is not clicked. Success means every control read "on" again after a
reload of its page. Exit 0 on success, 1 on failure, 3 when ``--check`` finds something to install.
"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from setup_page import Control, StepFailed, check_installed, run_step  # noqa: E402

_DOCGEN = "setup_industries_docgen-preference-toggle"
_BUILDER = 'input[name="documentBuilderEnabled"]'
_DESIGN = 'lightning-input[data-name="DesignDocumentTemplatePreference"]'
_EXPORT = 'input[data-name="MetadataPreference"]'

DOCUMENT_BUILDER = Control(
    "Document Builder", "runtime_revenue_admin_console-rev-lifecycle-mgmt-settings",
    # Two labels enclose the checkbox; the inner one is the switch.
    _BUILDER, f"lightning-primitive-input-toggle label:has({_BUILDER})")
DESIGN_TEMPLATES = Control("Design Document Templates", _DOCGEN, f"{_DESIGN} input", f"{_DESIGN} label")
TEMPLATES_EXPORT = Control("Document Templates Export", _DOCGEN, _EXPORT, f"label:has({_EXPORT})")

# In order: Salesforce keeps Document Templates Export disabled until Design Document Templates is on.
PAGES = (
    ("/lightning/setup/RevenueSettings/home", (DOCUMENT_BUILDER,)),
    ("/lightning/setup/GeneralSettings/home", (DESIGN_TEMPLATES, TEMPLATES_EXPORT)),
)


def steps(page, results):
    for number, (path, controls) in enumerate(PAGES):
        if number:
            page.open(path)
        else:
            page.sign_in(path)
        rows = []
        for control in controls:
            row = {"name": control.name, "before": "on" if page.read(control) else "off", "clicked": False}
            rows.append(row)
            results.data["controls"].append(row)
            if row["before"] == "off":
                row["clicked"] = page.turn_on(control)
                if row["clicked"] is False:
                    row["before"] = "on"  # its saved value had not loaded when it was read
                else:
                    page.wait_on(control)
            if row["before"] == "on":
                results.say(f"{control.name}: already on.")
            page.reload()  # also what makes the page enable the next control
            _confirm(page, control, row)  # now, so that a lost change is not reported for the next control
            results.say(f"{control.name}: on after a reload.")
        for control, row in list(zip(controls, rows))[:-1]:
            _confirm(page, control, row)  # again: a later change on the page could have turned it off


def _confirm(page, control, row):
    row["after_reload"] = "on" if page.read(control, expect_on=True) else "off"
    if row["after_reload"] != "on":
        page.collect(control)
        raise StepFailed(f"{control.name} was not on after the page was reloaded")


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
