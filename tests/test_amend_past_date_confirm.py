#!/usr/bin/env python3
"""Amend Assets and Add Filtered Assets ask before they use a date in the past.

The two flows of unpackaged/post_asset_lifecycle_actions pass the start date to the standard Initiate
Amendment action, which takes a past date without a question. None of these rules gives an error at deploy time:
- A start date before the user's today goes to a confirmation screen, as in the managed assets list (flow
  RLM_ARC_Assets), and the two say the same about billing. The list stops a past date for a usage-based
  product before that; these two say on the screen that the platform refuses it.
- No route from the first screen reaches the standard action without the check.
- The confirmation has Previous, and the chosen assets are collected only after it. Were they collected
  before, going back would pass each asset twice.

Run from the repo root: python tests/test_amend_past_date_confirm.py (no org, no dependencies).
"""
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _harness import Harness  # noqa: E402

harness = Harness("amend past date confirmation")
check = harness.equal
REPO = Path(__file__).resolve().parents[1]
NS = "{http://soap.sforce.com/2006/04/metadata}"
LIST_FLOW = REPO / "unpackaged/post_utils/flows/RLM_ARC_Assets.flow-meta.xml"
#: flow: its element that calls Initiate Amendment
FLOWS = {"RLM_AmendFromOpportunity": "Initiate_Amendment_Quote", "RLM_AddFilteredAssets": "Add_Assets_To_Quote"}
FIRST, CHECK, CONFIRM, COLLECT = "Choose_Assets", "Is_Backdated", "Confirm_Backdated", "Loop_Selected_Assets"
#: The part of the list's text that says what a past date does to billing.
BILLING = ("If Revenue Cloud Billing is in use, then once the resulting order is activated, billing is prorated for "
           "the affected period and credit memos are generated for periods already invoiced. This change can also "
           "affect revenue recognition.")


def text(element, path):
    return element.findtext("/".join(NS + p for p in path.split("/")))


def load(name):
    root = ET.parse(REPO / f"unpackaged/post_asset_lifecycle_actions/flows/{name}.flow-meta.xml").getroot()
    return root, {text(e, "name"): e for e in root if text(e, "name")}


def routes(element):
    """Every element this one can go to, fault routes left out."""
    return {t.text for c in element.iter() if c.tag.endswith("onnector") and c.tag != NS + "faultConnector"
            for t in c.findall(NS + "targetReference")}


def leads_to(elements, target):
    return {name for name, e in elements.items() if target in routes(e)}


def test_the_check_stands_between_the_screen_and_the_action():
    for name, action in FLOWS.items():
        _, elements = load(name)
        check(f"{name}: the first screen goes to the check only", routes(elements[FIRST]), {CHECK})
        rules = elements[CHECK].findall(NS + "rules")
        check(f"{name}: the rule that holds goes to the confirmation",
              [text(r, "connector/targetReference") for r in rules], [CONFIRM])
        check(f"{name}: any other date goes on", text(elements[CHECK], "defaultConnector/targetReference"), COLLECT)
        check(f"{name}: the confirmation goes on", routes(elements[CONFIRM]), {COLLECT})
        check(f"{name}: assets are collected only after both", leads_to(elements, COLLECT) - {"Add_Selected_Asset_Id"},
              {CHECK, CONFIRM})
        check(f"{name}: only the collected assets lead to the action", leads_to(elements, action), {COLLECT})


def test_past_means_before_the_users_today():
    for name in FLOWS:
        _, elements = load(name)
        got = [(text(c, "leftValueReference"), text(c, "operator"), text(c, "rightValue/elementReference"))
               for c in elements[CHECK].iter(NS + "conditions")]
        check(f"{name}: the condition", got, [("Amendment_Start_Date", "LessThan", "$Flow.CurrentDate")])


def test_the_confirmation_says_what_the_date_does():
    check("the managed assets list has the billing text", BILLING in LIST_FLOW.read_text(encoding="utf-8"), True)
    for name in FLOWS:
        _, elements = load(name)
        words = "".join(text(f, "fieldText") or "" for f in elements[CONFIRM].findall(NS + "fields"))
        check(f"{name}: the billing text is the list's", BILLING in words, True)
        check(f"{name}: the text names the products that refuse it",
              "refused for usage-based products" in words, True)
        check(f"{name}: the text names the date", "{!Amendment_Start_Date}" in words, True)
        check(f"{name}: the date can be changed", text(elements[CONFIRM], "allowBack"), "true")


def test_the_date_typed_is_the_date_used():
    for name, action in FLOWS.items():
        root, elements = load(name)
        check(f"{name}: one Initiate Amendment",
              [text(e, "name") for e in root.findall(NS + "actionCalls")
               if text(e, "actionType") == "initiateAmendment"], [action])
        got = {text(p, "name"): text(p, "value/elementReference")
               for p in elements[action].findall(NS + "inputParameters")}
        check(f"{name}: its start date", got.get("amendStartDate"), "Amendment_Start_Date")


if __name__ == "__main__":
    sys.exit(harness.run_groups(globals()))
