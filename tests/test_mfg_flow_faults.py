#!/usr/bin/env python3
"""The manufacturing flows handle a failed save, and users have the field access four of them need.

Three rules, each of which was broken before and gave no error at deploy time:
- Every element that saves data or runs an action has a fault connector to an element that exists.
  A new element without one ends in an unhandled flow error.
- RLM_MFG_RCA grants the standard fields four of the flows read and write (the fulfillment step flow
  through its Apex class). Some of them are dropped
  in silence when the grant is missing: an order is saved at a unit price of 0, and entitlements are
  saved without their contract. So the list is kept whole, at the level measured on an org.
  Contract.SalesAgreementId is read only: the pricing contract option of the sales agreement flow
  also needs edit on it, which is not granted, and that flow reports it on its own screen.
- The error screen of the fulfillment step flow offers no Finish. Finishing the flow completes the
  step, so a Finish there completed it with no service contract.

Run from the repo root: python tests/test_mfg_flow_faults.py (no org, no dependencies).
"""
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _harness import Harness  # noqa: E402

harness = Harness("mfg flow faults")
check = harness.equal
REPO = Path(__file__).resolve().parents[1]
FLOWS = REPO / "unpackaged/post_manufacturing/flows_and_actions/flows"
RCA = REPO / "unpackaged/post_manufacturing_core/permissionsets/RLM_MFG_RCA.permissionset-meta.xml"
NS = "{http://soap.sforce.com/2006/04/metadata}"
FAULTABLE = ("recordCreates", "recordUpdates", "recordDeletes", "actionCalls")
EDIT = {
    "ContractLineItem": ("AssetId", "EndDate", "StartDate"),
    "Entitlement": ("EndDate", "ServiceContractId", "StartDate"),
    "Order": ("BillingAddress", "SalesAgreementId", "ShippingAddress"),
    "ServiceContract": ("AccountId", "BillingAddress", "ContactId", "Description", "EndDate",
                        "ShippingAddress", "StartDate"),
}
READ = {"Contract": ("SalesAgreementId",), "SalesAgreementProductSchedule": ("PlannedQuantity", "SalesPrice")}


def text(element, path):
    return element.findtext("/".join(NS + p for p in path.split("/")))


def test_fault_connectors():
    flows = sorted(FLOWS.glob("RLM_MFG_*.flow-meta.xml"))
    seen = 0
    for path in flows:
        root = ET.parse(path).getroot()
        names = {text(e, "name") for e in root}
        for element in (e for tag in FAULTABLE for e in root.findall(NS + tag)):
            seen += 1
            target = text(element, "faultConnector/targetReference")
            check(f"{path.name.split('.')[0]}.{text(element, 'name')} has a fault path to an element of the flow",
                  target is not None and target in names, True)
    check("the flows and their elements were found", bool(flows) and seen > 0, True)


def test_seller_field_access():
    granted = {text(e, "field"): (text(e, "readable"), text(e, "editable"))
               for e in ET.parse(RCA).getroot().findall(NS + "fieldPermissions")}
    for fields, level in ((EDIT, ("true", "true")), (READ, ("true", "false"))):
        for name in (f"{obj}.{f}" for obj, fs in fields.items() for f in fs):
            check(f"RLM_MFG_RCA grants {name} (readable, editable)", granted.get(name), level)


def test_step_error_screen():
    root = ET.parse(FLOWS / "RLM_MFG_Order_to_Svc_Contract_DRO_Task.flow-meta.xml").getroot()
    screens = {text(s, "name"): s for s in root.findall(NS + "screens")}
    for action in root.findall(NS + "actionCalls"):
        if text(action, "actionType") != "apex":
            continue
        screen = screens.get(text(action, "faultConnector/targetReference"))
        check(f"{text(action, 'name')} faults to a screen with Previous and no Finish",
              screen is not None and (text(screen, "allowBack"), text(screen, "allowFinish")), ("true", "false"))
        break
    else:
        check("the flow has its Apex action", False, True)


if __name__ == "__main__":
    sys.exit(harness.run_groups(globals()))
