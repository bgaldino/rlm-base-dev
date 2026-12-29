#!/usr/bin/env python3
"""The managed assets list says why the platform refused an action started from it.

The list runs the flow RLM_ARC_Assets of unpackaged/post_utils. None of these rules gives an error at deploy time:
- When the standard action fails, the flow keeps the reason and shows it on a screen. Without the screen the
  dialog just closes, and the reason is behind a mark on the asset's row.
- The reason still goes back to the list (`errorMessage`), which marks the row with it.
- An action that worked never reaches the screen. A successful Amend passes through `errorMessageAssignment`,
  so a screen after that element would show an error after every amendment.
- The check before the actions is no refusal of the platform: when it fails, its reason goes to the list alone.

Run from the repo root: python tests/test_managed_assets_refusal.py (no org, no dependencies).
"""
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _harness import Harness  # noqa: E402

harness = Harness("managed assets refusal")
check = harness.equal
REPO = Path(__file__).resolve().parents[1]
NS = "{http://soap.sforce.com/2006/04/metadata}"
FLOW = REPO / "unpackaged/post_utils/flows/RLM_ARC_Assets.flow-meta.xml"
KEEP, LOOKUP, SCREEN = "Keep_Refusal_Reason", "Get_Refused_Asset", "Action_Refused"
#: The standard actions behind the list's buttons. Each one makes a quote when it works.
TYPES = {"initiateAmendment", "initiateRenewal", "initiateCancellation", "initiateSwap", "initiateUpgrade",
         "initiateDowngrade", "initiateTransfer", "initiateRollBackLastAction"}


def text(element, path):
    return element.findtext("/".join(NS + p for p in path.split("/")))


ELEMENTS = {text(e, "name"): e for e in ET.parse(FLOW).getroot() if text(e, "name")}
CALLS = {n: e for n, e in ELEMENTS.items() if e.tag == NS + "actionCalls"}
SHOWN = {n for n, e in CALLS.items() if text(e, "actionType") in TYPES}


def routes(element):
    """Every element this one can go to, fault routes left out."""
    return {t.text for c in element.iter() if c.tag.endswith("onnector") and c.tag != NS + "faultConnector"
            for t in c.findall(NS + "targetReference")}


def reachable(start):
    seen, todo = set(), [start]
    while todo:
        name = todo.pop()
        if name not in seen:
            seen.add(name)
            todo.extend(routes(ELEMENTS[name]))
    return seen


def test_a_refusal_is_shown_and_still_handed_back():
    check("the fourteen calls behind the list's actions, from an account and from a contract", SHOWN,
          {"Amend_Assets", "Amend_From_Account", "Renew_Assets", "RenewalfromAccount", "Cancel_Assets",
           "Cancel_FromAccount", "Swap_From_Contract", "Swap_Assets_from_Account", "Upgrade_From_Contract",
           "Upgrade_Assets_from_Account", "Downgrade_From_Contract", "Downgrade_Assets_from_Account",
           "Transfer_Assets", "Rollback_Last_Action"})
    for name in sorted(SHOWN):
        check(f"{name}: a failure keeps the reason", text(CALLS[name], "faultConnector/targetReference"), KEEP)
    keep, screen = ELEMENTS.get(KEEP), ELEMENTS.get(SCREEN)
    check("both elements are there", (keep is not None, screen is not None), (True, True))
    items = [(text(i, "assignToReference"), text(i, "operator"), text(i, "value/elementReference"))
             for i in keep.findall(NS + "assignmentItems")]
    check("the reason goes into the list's variable", items, [("errorMessage", "Assign", "$Flow.FaultMessage")])
    check("the list still gets it", text(ELEMENTS["errorMessage"], "isOutput"), "true")
    lookup = ELEMENTS[LOOKUP]
    check("then the asset's name, then the screen", (routes(keep), routes(lookup)), ({LOOKUP}, {SCREEN}))
    check("without a name the screen still opens", text(lookup, "faultConnector/targetReference"), SCREEN)
    shown = "".join(text(f, "fieldText") or "" for f in screen.findall(NS + "fields"))
    check("the screen shows the reason and the name",
          ["{!RefusalReason}" in shown, "{!Get_Refused_Asset.Name}" in shown], [True, True])
    check("the reason comes from the platform's message", "{!errorMessage}" in text(ELEMENTS["RefusalReason"], "expression"),
          True)
    check("the screen ends the flow", (routes(screen), text(screen, "allowFinish")), (set(), "true"))
    # After Previous a second try could succeed, and the list would still get the first reason with it.
    check("the screen has no Previous", text(screen, "allowBack"), "false")


def test_an_action_that_worked_never_shows_it():
    for name in sorted(CALLS):
        check(f"{name}: success does not lead to the screen",
              reachable(name) & {KEEP, LOOKUP, SCREEN}, set())
    into = {n for n, e in ELEMENTS.items() if routes(e) & {KEEP, LOOKUP, SCREEN}}
    check("only the kept reason leads to the screen", into, {KEEP, LOOKUP})


def test_the_screen_says_no_quote_because_the_flow_makes_quotes():
    # With another output the screen's first line would be wrong.
    check("what every action is asked to make", text(ELEMENTS["outputType"], "value/stringValue"), "Quote")
    makes = {n: [text(p, "value/elementReference") for p in CALLS[n].findall(NS + "inputParameters")
                 if "output" in text(p, "name").lower()] for n in SHOWN}
    check("each action gets that variable", {n: v for n, v in makes.items() if v != ["outputType"]}, {})


def test_a_failed_check_still_reaches_the_list():
    check("the only other call", set(CALLS) - SHOWN, {"Check_Assets_for_Usage_or_Ramps"})
    for name in sorted(set(CALLS) - SHOWN):
        check(f"{name}: a failure hands the reason back", text(CALLS[name], "faultConnector/targetReference"),
              "errorMessageAssignment")


if __name__ == "__main__":
    sys.exit(harness.run_groups(globals()))
