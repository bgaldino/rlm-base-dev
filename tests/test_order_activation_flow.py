#!/usr/bin/env python3
"""An activated order still reaches fulfillment when the flow's own asset request fails.

RLM_Submit_Order_on_Activation submits an order to fulfillment, then asks for its assets, in one
transaction. Without an error path on the asset request a failure there undoes the submit too. The
error path writes the failure to the order's list of errors (RevenueTransactionErrorLog), and that
write has an error path of its own, because a refused row would undo the submit as well. The flow
ships twice, and whichever deploys last wins, so both copies are checked:
- force-app: every order with the usage assignment is submitted, large deals too.
- unpackaged/post_large_stx: a large deal is not submitted. Its asset request is an action of its own
  with NO error path. The platform queues that request, so a failure in the queue never reaches the
  flow; a request that is refused at once must still end as a flow error, not vanish.

Run from the repo root: python tests/test_order_activation_flow.py (no org, no dependencies).
"""
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _harness import Harness  # noqa: E402

harness = Harness("order activation flow")
check = harness.equal
REPO = Path(__file__).resolve().parents[1]
NAME = "flows/RLM_Submit_Order_on_Activation.flow-meta.xml"
NS = "{http://soap.sforce.com/2006/04/metadata}"
CREATE_ASSETS = "createOrUpdateAssetFromOrder"
# The docs tell readers to recognize the row by its first sentence and to act on the rest, so the whole
# text is checked, and so is that the docs quote its first sentence. ErrorMessage holds 2000 characters.
ROW_TEXT = (
    'LEFT("The order activation flow could not create this order\'s assets. '
    "Check the order's assets first: nothing needs doing if they exist, or if its products are not meant to become assets. "
    "The order was still submitted, and fulfillment asks for the assets again when its plan completes. "
    'This row belongs to the order\'s owner. Error: " & {!AssetRequestError}, 2000)')
ROW_START = "The order activation flow could not create this order's assets"
DOCS = ("skills/dro-plans/references/updates-and-runtime.md",
        "skills/troubleshooting/references/feature-and-transaction-errors.md")


def text(element, path):
    """The text at a path such as connector/targetReference, or None."""
    found = element.find("/".join(NS + part for part in path.split("/")))
    return None if found is None else found.text


def elements(path):
    """Every named element of the flow, by name."""
    return {text(e, "name"): e for e in ET.parse(path).getroot() if text(e, "name")}


def action(flow, name):
    """What an action calls, in which transaction, and where it goes after success and after an error."""
    if name not in flow:
        return "missing"
    return tuple(text(flow[name], p) for p in (
        "actionName", "flowTransactionModel", "connector/targetReference", "faultConnector/targetReference"))


def keeps_message(flow, name):
    """For an assignment that only keeps the flow's error message: in which text variable, and what is next."""
    element = flow.get(name)
    if element is None or element.tag != NS + "assignments" \
            or len(element.findall(NS + "assignmentItems")) != 1 \
            or text(element, "assignmentItems/operator") != "Assign" \
            or text(element, "assignmentItems/value/elementReference") != "$Flow.FaultMessage":
        return "missing"
    variable = text(element, "assignmentItems/assignToReference")
    if variable not in flow or (flow[variable].tag, text(flow[variable], "dataType")) != (NS + "variables", "String"):
        return "undeclared"
    return variable, text(element, "connector/targetReference")


def row_values(row):
    """What a create element gives each field."""
    return {text(a, "field"): text(a, "value/stringValue") or text(a, "value/elementReference")
            for a in row.findall(NS + "inputAssignments")}


def after_gate(flow):
    return text(flow["IsRevenueLifecycleManagement"], "rules/connector/targetReference")


def orders_sent(flow):
    """The order Id that the flow's actions are given."""
    return {text(e, "inputParameters/value/elementReference") if text(e, "inputParameters/name") == "orderId"
            else None for e in flow.values() if e.tag == NS + "actionCalls"}


def filters(element):
    """What an element filters on: field, operator and value of each filter."""
    return [tuple(e.text for e in f.iter() if len(e) == 0) for f in element.findall(NS + "filters")]


def loose_ends(flow, start):
    """Second rules, conditions and paths, which the other checks would not see."""
    found = [name for name, e in flow.items() if e.tag == NS + "decisions"
             and [len(r.findall(NS + "conditions")) for r in e.findall(NS + "rules")] != [1]]
    found += [f"filterLogic of {e.tag.split('}')[1]}" for e in (start, flow["Get_ApplicationUsageAssignment"])
              if text(e, "filterLogic") != "and"]
    if len(start.findall(NS + "scheduledPaths")) != 1 or start.find(NS + "connector") is not None:
        found.append("a second path from the start")
    return found


FLOWS = {"standard": REPO / "force-app/main/default" / NAME,
         "large_stx": REPO / "unpackaged/post_large_stx" / NAME}
standard, large = elements(FLOWS["standard"]), elements(FLOWS["large_stx"])

for label, flow in (("standard", standard), ("large_stx", large)):
    check(f"{label}: the flow is active", text(ET.parse(FLOWS[label]).getroot(), "status"), "Active")
    start = ET.parse(FLOWS[label]).getroot().find(NS + "start")
    check(f"{label}: the flow starts when an order is updated to Activated",
          (text(start, "object"), text(start, "triggerType"), text(start, "recordTriggerType"),
           text(start, "doesRequireRecordChangedToMeetCriteria"), filters(start)),
          ("Order", "RecordAfterSave", "Update", "true", [("StatusCode", "EqualTo", "Activated")]))
    check(f"{label}: it runs on its own after that change is saved",
          (text(start, "scheduledPaths/pathType"), text(start, "scheduledPaths/connector/targetReference")),
          ("AsyncAfterCommit", "Get_ApplicationUsageAssignment"))
    check(f"{label}: one start path, and each decision has one rule with one condition", loose_ends(flow, start), [])
    usage, gate = flow["Get_ApplicationUsageAssignment"], flow["IsRevenueLifecycleManagement"]
    check(f"{label}: the usage assignment is looked up for the activated order",
          (text(usage, "object"), filters(usage)),
          ("AppUsageAssignment", [("RecordId", "EqualTo", "$Record.Id"),
                                  ("AppUsageType", "EqualTo", "RevenueLifecycleManagement")]))
    check(f"{label}: only an order with the usage assignment goes on",
          (text(usage, "connector/targetReference"), text(gate, "rules/conditions/leftValueReference"),
           text(gate, "rules/conditions/operator"), text(gate, "rules/conditions/rightValue/booleanValue"),
           text(gate, "defaultConnector/targetReference")),
          ("IsRevenueLifecycleManagement", "Get_ApplicationUsageAssignment.Id", "IsNull", "false", None))
    check(f"{label}: every action gets the activated order", orders_sent(flow), {"$Record.Id"})
    check(f"{label}: the order is submitted first, then its assets are requested",
          action(flow, "Submit_Order"), ("submitOrder", "CurrentTransaction", "Assetize_Order", None))
    check(f"{label}: a failed asset request goes to the error path, so the submit is kept",
          action(flow, "Assetize_Order"),
          (CREATE_ASSETS, "CurrentTransaction", None, "Read_Asset_Request_Error"))
    check(f"{label}: the error path keeps the message, then writes the error row",
          keeps_message(flow, "Read_Asset_Request_Error"), ("AssetRequestError", "Record_Asset_Request_Error"))
    row = flow.get("Record_Asset_Request_Error")
    check(f"{label}: a refused error row goes to an error path of its own, so the submit is kept",
          row is not None and (row.tag, text(row, "object"), text(row, "connector/targetReference"),
                               text(row, "faultConnector/targetReference")),
          (NS + "recordCreates", "RevenueTransactionErrorLog", None, "Keep_Order_Submitted"))
    check(f"{label}: the row is on the order and its owner's, with the platform's category for a failed asset request",
          row is not None and row_values(row),
          {"Category": "OrderToAsset", "ErrorMessage": "AssetErrorRowText", "OwnerId": "$Record.OwnerId",
           "PrimaryRecordId": "$Record.Id"})
    says = flow.get("AssetErrorRowText")
    check(f"{label}: the row has the expected text with the platform's message, cut to fit the field",
          says is not None and (says.tag, text(says, "dataType"), text(says, "expression")),
          (NS + "formulas", "String", ROW_TEXT))
    check(f"{label}: the second error path leads nowhere",
          keeps_message(flow, "Keep_Order_Submitted"), ("ErrorRowError", None))

check("the docs quote the row's first sentence",
      [ROW_START in ROW_TEXT] + [ROW_START in (REPO / doc).read_text(encoding="utf-8") for doc in DOCS], [True] * 3)
check("standard: an order goes straight to the submit", after_gate(standard), "Submit_Order")
check("large_stx: an order is first tested for a large deal", after_gate(large), "Is_Large_Deal")
gate = large["Is_Large_Deal"]
check("large_stx: only a large deal skips the submit",
      (text(gate, "rules/conditions/leftValueReference"), text(gate, "rules/conditions/operator"),
       text(gate, "rules/conditions/rightValue/booleanValue"), text(gate, "rules/connector/targetReference"),
       text(gate, "defaultConnector/targetReference")),
      ("$Record.IsLargeDeal", "EqualTo", "true", "Assetize_Large_Order", "Submit_Order"))
check("large_stx: a refused asset request of a large deal stays a flow error",
      action(large, "Assetize_Large_Order"), (CREATE_ASSETS, "CurrentTransaction", None, None))

sys.exit(harness.finish())
