#!/usr/bin/env python3
"""The New Quote button on an opportunity works for a sales rep, and says why when it does not.

Two versions of the flow RLM_Create_New_Quote ship: the one in force-app, and the one in
unpackaged/post_prm_pricing, which replaces it when prm and prm_pricing are on. None of these rules
gives an error at deploy time:
- Every element that reads or saves data has a fault connector to a screen with a plain sentence and the
  platform's own text. Without one the user sees only "An unhandled fault has occurred in this flow".
- The two versions are the same but for the partner and distributor of the new quote, so a change to one
  is made to the other.
- RLM_PRM_QuoteCreation grants the three fields that the partner version needs beyond the sales rep's own
  set, and nothing more. With none of them the button fails on every account; without
  one of them it fails on some or all.
  tests/cci_tasks/test_access_catalog.py checks that the build gives the set to the sales rep.

Run from the repo root: python tests/test_new_quote_flow.py (no org, no dependencies).
"""
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _harness import Harness  # noqa: E402

harness = Harness("new quote flow")
check = harness.equal
REPO = Path(__file__).resolve().parents[1]
NS = "{http://soap.sforce.com/2006/04/metadata}"
FLOW = "flows/RLM_Create_New_Quote.flow-meta.xml"
PRM = REPO / "unpackaged/post_prm_pricing"
FLOWS = {"core": REPO / "force-app/main/default" / FLOW, "partner pricing": PRM / FLOW}
QUOTE_SET = PRM / "permissionsets/RLM_PRM_QuoteCreation.permissionset-meta.xml"
REP_SET = REPO / "unpackaged/post_personas/permissionsets/RLM_QuantumBit_Sales_Representative.permissionset-meta.xml"
FAULTABLE = ("recordLookups", "recordCreates", "recordUpdates", "recordDeletes", "actionCalls")
SENTENCE = "You may not have access to a field this quote needs. Ask your administrator."
PARTNER_FIELDS = {  # field of the new quote: where the partner version takes it from
    "PartnerAccountId": "Opportunity_Associated_to_the_Quote.Account.RLM_Primary_Reseller__r.Id",
    "RLM_Distributor_Account__c":
        "Opportunity_Associated_to_the_Quote.Account.RLM_Primary_Reseller__r.RLM_Primary_Distributor__r.Id"}


def text(element, path):
    return element.findtext("/".join(NS + p for p in path.split("/")))


def root(path):
    return ET.parse(path).getroot()


def field_grants(path):
    """{field: (readable, editable)} of a permission set."""
    return {text(g, "field"): (text(g, "readable") == "true", text(g, "editable") == "true")
            for g in root(path).findall(NS + "fieldPermissions")}


def assignments(flow):
    create = next(e for e in flow.findall(NS + "recordCreates") if text(e, "name") == "Create_Quote")
    return {text(a, "field"): text(a, "value/elementReference") for a in create.findall(NS + "inputAssignments")}


def test_a_failure_shows_why():
    for version, path in FLOWS.items():
        flow = root(path)
        check(f"{version}: the flow is active", text(flow, "status"), "Active")
        screens = {text(s, "name"): s for s in flow.findall(NS + "screens")}
        elements = [e for e in flow if e.tag.removeprefix(NS) in FAULTABLE]
        check(f"{version}: the elements that read or save data", sorted(text(e, "name") for e in elements),
              ["Create_Quote", "Get_First_Contact_from_Account", "Opportunity_Associated_to_the_Quote"])
        for element in elements:
            name, target = text(element, "name"), text(element, "faultConnector/targetReference")
            check(f"{version}: a fault of {name} goes to the error screen", target, "Quote_Not_Created")
        shown = " ".join(text(f, "fieldText") or "" for s in [screens.get("Quote_Not_Created")] if s is not None
                         for f in s.findall(NS + "fields"))
        order = [shown.find(part) for part in ("The quote was not created.", SENTENCE, "{!$Flow.FaultMessage}")]
        check(f"{version}: the screen says it, in plain words first", -1 not in order and order == sorted(order), True)
        screen = screens.get("Quote_Not_Created")
        check(f"{version}: the error screen ends the flow",
              screen is not None and (text(screen, "allowBack"), text(screen, "connector/targetReference")),
              ("false", None))


def test_the_versions_differ_only_in_the_partner_fields():
    core, partner = (path.read_text(encoding="utf-8") for path in FLOWS.values())
    for field in PARTNER_FIELDS:
        partner, count = re.subn(rf"        <inputAssignments>\n            <field>{field}</field>\n.*?</inputAssignments>\n",
                                 "", partner, flags=re.S)
        check(f"the partner version sets {field} once", count, 1)
    check("without the partner fields, the partner version is the core version", partner == core, True)
    check("the core version sets no partner field", sorted(set(assignments(root(FLOWS["core"]))) & set(PARTNER_FIELDS)), [])
    found = assignments(root(FLOWS["partner pricing"]))
    check("where the partner fields come from", {f: found.get(f) for f in PARTNER_FIELDS}, PARTNER_FIELDS)


def test_the_set_grants_what_the_partner_version_needs():
    check("the set exists", QUOTE_SET.is_file(), True)
    if not QUOTE_SET.is_file():
        return
    check("the fields and access it grants", field_grants(QUOTE_SET), {
        "Account.RLM_Primary_Reseller__c": (True, False),
        "Account.RLM_Primary_Distributor__c": (True, False),
        "Quote.RLM_Distributor_Account__c": (True, True)})
    check("it grants nothing else", sorted({e.tag.removeprefix(NS) for e in root(QUOTE_SET)}),
          ["description", "fieldPermissions", "hasActivationRequired", "label"])
    held = {**field_grants(REP_SET), **field_grants(QUOTE_SET)}
    source = FLOWS["partner pricing"].read_text(encoding="utf-8")
    read = {f"Account.{name}__c" for name in re.findall(r"\b(RLM_\w+?)__r\b", source)}
    write = {f"Quote.{f}" for f in assignments(root(FLOWS["partner pricing"])) if f.endswith("__c")}
    check("the custom account fields the flow reads", sorted(read),
          ["Account.RLM_Primary_Distributor__c", "Account.RLM_Primary_Reseller__c"])
    check("the rep can read each of them", sorted(f for f in read if not held.get(f, (False,))[0]), [])
    check("the rep can write each custom field the flow sets, and the partner",
          sorted(f for f in write | {"Quote.PartnerAccountId"} if not held.get(f, (False, False))[1]), [])


if __name__ == "__main__":
    sys.exit(harness.run_groups(globals()))
