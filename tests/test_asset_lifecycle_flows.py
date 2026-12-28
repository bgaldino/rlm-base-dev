#!/usr/bin/env python3
"""Amend, Renew and Cancel on the Asset page ask before a date that costs money.

The three flows of unpackaged/post_asset_lifecycle_actions wrap a standard action that takes any date.
None of these rules gives an error at deploy time:
- A date in the past goes to a confirmation screen before the quote is made, as in the managed assets
  list (flow RLM_ARC_Assets), and the two say the same about billing.
- A renewal that starts on or before the term's last day goes to the same screen: it refunds the rest of
  that term, for an expired asset too.
- No route from the first screen reaches the standard action without the check, and the confirmation
  screen has Previous, so the date can be changed.
- The term's last day is taken in GMT, as the platform stores it, not in the user's time zone.
- What is typed reaches the standard action under the right name, and an end date needs a start date.
- An expired asset is one whose end has passed now; its quantity, which is 0, is not shown.

Run from the repo root: python tests/test_asset_lifecycle_flows.py (no org, no dependencies).
"""
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _harness import Harness  # noqa: E402

harness = Harness("asset lifecycle flows")
check = harness.equal
REPO = Path(__file__).resolve().parents[1]
NS = "{http://soap.sforce.com/2006/04/metadata}"
BUNDLE = REPO / "unpackaged/post_asset_lifecycle_actions"
LIST_FLOW = REPO / "unpackaged/post_utils/flows/RLM_ARC_Assets.flow-meta.xml"
#: flow: (first screen, check, confirmation screen, standard action, date field)
FLOWS = {
    "RLM_AmendAsset": ("Amend_Details", "Is_Backdated", "Confirm_Backdated", "initiateAmendment",
                       "Amendment_Start_Date"),
    "RLM_CancelAsset": ("Cancel_Details", "Is_Backdated", "Confirm_Backdated", "initiateCancellation", "Cancel_Date"),
    "RLM_RenewAsset": ("Renew_Details", "Renewal_Start_Check", "Confirm_Renewal_Start", "initiateRenewal",
                       "Renew_Start_Date"),
}
#: The part of the list's text that says what a past date does to billing.
BILLING = ("If Revenue Cloud Billing is in use, then once the resulting order is activated, billing is prorated for "
           "the affected period and credit memos are generated for periods already invoiced. This change can also "
           "affect revenue recognition.")


def text(element, path):
    return element.findtext("/".join(NS + p for p in path.split("/")))


def load(name):
    return ET.parse(BUNDLE / f"flows/{name}.flow-meta.xml").getroot()


def named(root, name):
    return next(e for e in root if text(e, "name") == name)


def routes(element):
    """Every element this one can go to, fault routes left out."""
    paths = ("connector/targetReference", "defaultConnector/targetReference", "rules/connector/targetReference")
    return {t.text for p in paths for t in element.findall("/".join(NS + x for x in p.split("/")))}


def conditions(element):
    return [(text(c, "leftValueReference"), text(c, "operator"),
             text(c, "rightValue/elementReference") or text(c, "rightValue/booleanValue"))
            for c in element.iter(f"{NS}conditions")]


def shown(screen):
    return {text(f, "name"): (text(f, "fieldText"), conditions(f)) for f in screen.findall(f"{NS}fields")}


def formulas(root):
    return {text(f, "name"): "".join(text(f, "expression").split()) for f in root.findall(f"{NS}formulas")}


def test_the_check_stands_between_the_screen_and_the_action():
    for name, (first, decision, confirm, action, _) in FLOWS.items():
        root = load(name)
        check(f"{name}: the first screen goes to the check only", routes(named(root, first)), {decision})
        check(f"{name}: the check goes to the confirmation or on", routes(named(root, decision)),
              {confirm, "Set_Asset_Id_List"})
        check(f"{name}: the rule that holds goes to the confirmation",
              [text(r, "connector/targetReference") for r in named(root, decision).findall(f"{NS}rules")], [confirm])
        check(f"{name}: the confirmation goes on", routes(named(root, confirm)), {"Set_Asset_Id_List"})
        check(f"{name}: the confirmation has Previous", text(named(root, confirm), "allowBack"), "true")
        call = next(e for e in root.findall(f"{NS}actionCalls") if text(e, "actionType") == action)
        into = {text(e, "name") for e in root if text(e, "name") and text(call, "name") in routes(e)}
        check(f"{name}: only the id list leads to the standard action", into, {"Set_Asset_Id_List"})
        into = {text(e, "name") for e in root if text(e, "name") and "Set_Asset_Id_List" in routes(e)}
        check(f"{name}: only the check and the confirmation lead to the id list", into, {decision, confirm})


def test_a_past_date_is_one_before_today():
    for name in ("RLM_AmendAsset", "RLM_CancelAsset"):
        _, decision, _, _, date = FLOWS[name]
        check(f"{name}: past means before the user's today", conditions(named(load(name), decision)),
              [(date, "LessThan", "$Flow.CurrentDate")])
    root = load("RLM_RenewAsset")
    check("renew: past or early asks", conditions(named(root, "Renewal_Start_Check")),
          [("Is_Backdated", "EqualTo", "true"), ("Is_Early", "EqualTo", "true")])
    check("renew: either is enough", text(named(root, "Renewal_Start_Check"), "rules/conditionLogic"), "or")
    check("renew: past means before the user's today; a blank date is not", formulas(root)["Is_Backdated"],
          "IF(ISBLANK({!Renew_Start_Date}),FALSE,{!Renew_Start_Date}<{!$Flow.CurrentDate})")


def test_early_means_up_to_the_last_day_of_the_term():
    root = load("RLM_RenewAsset")
    got = formulas(root)
    check("the last day counts as early; no start or no end does not", got["Is_Early"],
          "IF(OR(ISBLANK({!Renew_Start_Date}),ISBLANK({!Get_Asset.LifecycleEndDate})),FALSE,"
          "{!Renew_Start_Date}<={!Term_End_Date})")
    check("the term's last day is the GMT day", got["Term_End_Date"],
          "IF(ISBLANK({!Get_Asset.LifecycleEndDate}),NULL,DATEVALUE(LEFT(TEXT({!Get_Asset.LifecycleEndDate}),10)))")
    check("the asset's end date is read", "LifecycleEndDate" in
          [f.text for f in named(root, "Get_Asset").findall(f"{NS}queriedFields")], True)


def test_the_screens_say_what_the_date_does():
    managed_list = LIST_FLOW.read_text(encoding="utf-8")
    check("the managed assets list has the billing text", BILLING in managed_list, True)
    for name, (_, _, confirm, _, date) in FLOWS.items():
        words, _ = shown(named(load(name), confirm))["Confirm_Backdated_Text"]
        check(f"{name}: the billing text is the list's", BILLING in words, True)
        check(f"{name}: the text names the date", f"{{!{date}}}" in words, True)
    root = load("RLM_RenewAsset")
    fields = shown(named(root, "Confirm_Renewal_Start"))
    check("renew: the past text shows only for a past date", fields["Confirm_Backdated_Text"][1],
          [("Is_Backdated", "EqualTo", "true")])
    check("renew: the early text shows only for an early one", fields["Confirm_Early_Text"][1],
          [("Is_Early", "EqualTo", "true")])
    check("renew: the early text names the refund", "refunds the rest of that term" in fields["Confirm_Early_Text"][0], True)


def test_the_first_renew_screen_says_which_term_it_renews():
    root = load("RLM_RenewAsset")
    fields = shown(named(root, "Renew_Details"))
    has_end = ("Get_Asset.LifecycleEndDate", "IsNull", "false")
    check("expired means that the end has passed now", formulas(root)["Is_Expired"],
          "IF(ISBLANK({!Get_Asset.LifecycleEndDate}),FALSE,{!Get_Asset.LifecycleEndDate}<{!$Flow.CurrentDateTime})")
    check("the quantity is not shown for an expired asset", fields["QuantityText"][1], [("Is_Expired", "EqualTo", "false")])
    check("a running term", fields["TermText"][1], [has_end, ("Is_Expired", "EqualTo", "false")])
    check("a term that is over", fields["ExpiredText"][1], [("Is_Expired", "EqualTo", "true")])
    check("no term", fields["NoTermText"][1], [("Get_Asset.LifecycleEndDate", "IsNull", "true")])
    start = next(f for f in named(root, "Renew_Details").findall(f"{NS}fields")
                 if text(f, "name") == "Renew_Start_Date")
    check("the start date's help names an expired asset", "expired asset" in text(start, "helpText"), True)


def test_what_is_typed_reaches_the_standard_action():
    inputs = {
        "RLM_AmendAsset": {"amendAssetIds": "AmendAssetIds", "amendStartDate": "Amendment_Start_Date",
                           "quantityChange": "Quantity_Change", "amendOutputType": "Quote",
                           "amendOpportunityId": "Opportunity_Choice"},
        "RLM_CancelAsset": {"cancelAssetIds": "CancelAssetIds", "cancelStartDate": "Cancel_Date",
                            "cancelOutputType": "Quote", "cancelOpportunityId": "Opportunity_Choice"},
        "RLM_RenewAsset": {"renewAssetIds": "RenewAssetIds", "renewStartDate": "Renew_Start_Date",
                           "renewEndDate": "Renew_End_Date", "renewOutputType": "Quote",
                           "renewOpportunityId": "Opportunity_Choice"},
    }
    for name, expected in inputs.items():
        calls = load(name).findall(f"{NS}actionCalls")
        got = {text(p, "name"): text(p, "value/elementReference") or text(p, "value/stringValue")
               for p in calls[0].findall(f"{NS}inputParameters")}
        check(f"{name}: one standard action", len(calls), 1)
        check(f"{name}: its inputs", got, expected)


def test_an_end_date_needs_a_start_date():
    screen = named(load("RLM_RenewAsset"), "Renew_Details")
    end = next(f for f in screen.findall(f"{NS}fields") if text(f, "name") == "Renew_End_Date")
    check("the rule on the end date", "".join((text(end, "validationRule/formulaExpression") or "").split()),
          "OR(ISBLANK({!Renew_End_Date}),NOT(ISBLANK({!Renew_Start_Date})))")


if __name__ == "__main__":
    sys.exit(harness.run_groups(globals()))
