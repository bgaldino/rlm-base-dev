#!/usr/bin/env python3
"""The manufacturing flows handle a failed save, and users have the field access they need.

Rules, most of them broken before, none of which gives an error at deploy time:
- Every element that reads or saves data or runs an action has a fault connector, and the path from
  it is the one in FAULT_ROUTES: through the rollback where there is one, to an error screen or to
  an assignment of isSuccess = false. The flow that runs after a contract is saved goes on to the
  next element instead. A new element without a connector ends in an unhandled flow error.
- A flow that calls a subflow which reports isSuccess acts on it, by the path in AFTER_ROUTES.
- Every flow is Active.
- RLM_MFG_RCA grants the standard fields the flows read and write, directly or through their Apex
  classes. Some losses are silent when the grant is missing: an order saved at a unit price of 0,
  a discounted quote's agreement saved at list price, entitlements saved without their
  contract. So the list is kept whole, at the level measured on an org.
- A flow that creates a record or looks up a price takes the currency from the record it starts from,
  as CURRENCY gives it. Without it the default currency of the user applies, with no error.
- The error screens of the fulfillment step flow offer no Finish. Finishing the flow completes the
  step, so a Finish there completed it with no service contract. After a failed read there is no
  screen to go back to either, so that one has no footer.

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
FAULTABLE = ("recordLookups", "recordCreates", "recordUpdates", "recordDeletes", "actionCalls")
# Where a path stops being followed: these elements have a path of their own, or repeat.
STOP = FAULTABLE + ("subflows", "loops")
CONTRACT_FAULT = (
    "RollBackContract > SetErrorMessage [isSuccess = false] > Is_Called_For_Sales_Agreement "
    "(salesAgreementId IsBlank false: end; else: ContractCreationErrorScreen)")
AGREEMENT_FAULT = (
    "Roll_Back_Sales_Agreement > Was_Agreement_Already_Saved (Create_Pricing_Contract EqualTo true: "
    "Sales_Agreement_Incomplete_Error; else: Sales_Agreement_Creation_Error)")
# Nothing is written by the contract subflow before its reads, so there is nothing to roll back.
CONTRACT_READ_FAULT = CONTRACT_FAULT.removeprefix("RollBackContract > ")
SERVICE_CONTRACT_FAULT = "Roll_Back_Service_Contract > Service_Contract_Creation_Error"
# The path from each fault connector. An element that reads or saves data or runs an action must have one.
FAULT_ROUTES = {
    "Activate_Sales_Agreement.Activate_Sales_Agreement": "Activation_Error",
    "Activate_Sales_Agreement.refresh_SA_Page": "Refresh_Page_Error",
    "Add_QuoteLineItem_to_Quote.Get_Quote_Details": "Populate_Error_Message [isSuccess = false]",
    "Add_QuoteLineItem_to_Quote.Build_Quote_Line_Graph": "Populate_Error_Message [isSuccess = false]",
    "Add_QuoteLineItem_to_Quote.Get_Quote_Lines_After": "Populate_Error_Message [isSuccess = false]",
    "Add_QuoteLineItem_to_Quote.PlaceSalesTransactionIA": "Populate_Error_Message [isSuccess = false]",
    # After a contract is saved: each fault goes on to the next element, so the contract is kept.
    "Contracts_Add_Obligations.Update_Contract_Fields": "Service_Availability_Commitment",
    "Contracts_Add_Obligations.Service_Availability_Commitment": "Product_Conformance",
    "Contracts_Add_Obligations.Product_Conformance": "Copy_1_of_Product_Conformance",
    "Contracts_Add_Obligations.Copy_1_of_Product_Conformance": "Copy_2_of_Regulatory_Compliance_and_SDS_Obligation",
    "Contracts_Add_Obligations.Copy_2_of_Regulatory_Compliance_and_SDS_Obligation":
        "Copy_2_of_Safety_Handling_and_Compliance",
    "Contracts_Add_Obligations.Copy_2_of_Safety_Handling_and_Compliance": "Absorb_Obligation_Fault",
    "Create_Sales_Agreement_From_Quote.Get_Quote": "Sales_Agreement_Creation_Error",
    "Create_Sales_Agreement_From_Quote.Get_Unpriced_Quote_Line": "Sales_Agreement_Creation_Error",
    "Create_Sales_Agreement_From_Quote.Get_Quote_Line_Items": "Sales_Agreement_Creation_Error",
    "Create_Sales_Agreement_From_Quote.defaultScheduleFrequency": "Sales_Agreement_Creation_Error",
    "Create_Sales_Agreement_From_Quote.Update_QuoteAccountId": "Sales_Agreement_Creation_Error",
    "Create_Sales_Agreement_From_Quote.Create_New_Sales_Agreement": "Sales_Agreement_Creation_Error",
    "Create_Sales_Agreement_From_Quote.Update_Contract_Id_on_Agreement": AGREEMENT_FAULT,
    "Create_Sales_Agreement_From_Quote.Insert_SA_Products": AGREEMENT_FAULT,
    "Create_Sales_Agreement_From_Quote.Open_new_Sales_Agreement": "Open_Sales_Agreement_Error",
    "Create_Work_Order_DRO.Create_Work_Order": "Fail_Create_Work_Order [isSuccess = false]",
    "Order_to_Svc_Contract_DRO_Task.get_Order": "Order_Details_Error",
    "Order_to_Svc_Contract_DRO_Task.get_Quote_Details": "Order_Details_Error",
    "Order_to_Svc_Contract_DRO_Task.get_Svc_Contract_Parent_QL": "Order_Details_Error",
    "Order_to_Svc_Contract_DRO_Task.create_Service_Contracts": "Contract_Creation_Error",
    "Order_to_Svc_Contract_DRO_Task.open_Service_Contract": "Open_Service_Contract_Error",
    "Quote_to_ServiceContract.get_Quote_Details": "Service_Contract_Creation_Error",
    "Quote_to_ServiceContract.get_Svc_Contract_Parent_QL": "Service_Contract_Creation_Error",
    "Quote_to_ServiceContract.get_Quote_Line_Entitlements": "Service_Contract_Creation_Error",
    "Quote_to_ServiceContract.Create_Service_Contract": SERVICE_CONTRACT_FAULT,
    "Quote_to_ServiceContract.Create_Entitlements": SERVICE_CONTRACT_FAULT,
    "Quote_to_ServiceContract.Create_Contract_Line_Item": SERVICE_CONTRACT_FAULT,
    "RCA_Create_Quote_From_Contract.get_Contract_Details": "Quote_Creation_Error",
    "RCA_Create_Quote_From_Contract.get_contract_line_items": "Quote_Creation_Error",
    "RCA_Create_Quote_From_Contract.get_First_Contact_From_Account": "Quote_Creation_Error",
    "RCA_Create_Quote_From_Contract.get_Account": "Quote_Creation_Error",
    "RCA_Create_Quote_From_Contract.Create_Quote": "Quote_Creation_Error",
    "RCA_Create_Quote_From_Contract.open_Quote": "Open_Quote_Error",
    "RC_Create_Contract_From_Quote.GetQuoteLineItemsWithPrice": CONTRACT_READ_FAULT,
    "RC_Create_Contract_From_Quote.GetQuoteLineItemsWithDiscount": CONTRACT_READ_FAULT,
    "RC_Create_Contract_From_Quote.CreateContract": CONTRACT_FAULT,
    "RC_Create_Contract_From_Quote.Update_Contract_SalesAgreementId_Field": CONTRACT_FAULT,
    "RC_Create_Sales_Agreement_From_Contract.get_Contract": "Contract_Details_Error",
    "Sales_Agreement_Order_Execution.get_Sales_Agreement_details": "Order_Creation_Error",
    "Sales_Agreement_Order_Execution.get_SA_Product_Schedules": "Order_Creation_Error",
    "Sales_Agreement_Order_Execution.create_Order": "Order_Creation_Error",
    "Sales_Agreement_Order_Execution.open_Order": "Open_Order_Error",
    "Service_Contract_Quoting.get_Assets": "Quote_Creation_Error",
    "Service_Contract_Quoting.get_Pricebooks": "Quote_Creation_Error",
    "Service_Contract_Quoting.get_Prod2_Service_Contract": "Quote_Creation_Error",
    "Service_Contract_Quoting.get_Product_Relationship_Type": "Quote_Creation_Error",
    "Service_Contract_Quoting.get_Running_User": "Quote_Creation_Error",
    "Service_Contract_Quoting.get_PB_Entry_for_Service_Contract": "Quote_Creation_Error",
    "Service_Contract_Quoting.Create_Service_Contract_Quote": "Quote_Creation_Error",
    "Service_Contract_Quoting.Open_Quote": "Open_Quote_Error",
}
# The path after an element that decides what is reported: a subflow that reports isSuccess, the
# actions that set it, and the loop and save on the way to the report of a missing contract.
AFTER_ROUTES = {
    "Add_QuoteLineItem_to_Quote.PlaceSalesTransactionIA": "Get_Quote_Lines_After",
    "Add_QuoteLineItem_to_Quote.Get_Quote_Lines_After":
        "Count_Quote_Lines_After > Was_Quote_Line_Saved "
        "(QuoteLinesAfter GreaterThanOrEqualTo ExpectedLineCount: Populate_Output_Message [isSuccess = true]; "
        "else: Populate_Refused_Message [isSuccess = false])",
    "RC_Create_Contract_From_Quote.CreateContract":
        "SetOutputVariables [isSuccess = true] > Check_if_SalesAgreement_Exists "
        "(salesAgreementId IsBlank false: Update_Contract_SalesAgreementId_Field; else: end)",
    "RCA_Create_Quote_From_Contract.add_QL_Items":
        "Were_Lines_Added (add_QL_Items.isSuccess EqualTo true: Pricing > open_Quote; "
        "else: Roll_Back_Quote > Quote_Line_Error)",
    "Create_Sales_Agreement_From_Quote.Create_Contract_w_agreement":
        "Was_Contract_Created (Create_Contract_w_agreement.isSuccess EqualTo true: Update_Contract_Id_on_Agreement; "
        "else: Loop_through_Quote_Products)",
    # Each quote line gives one agreement product. Only the first of a repeated product is marked,
    # since an agreement with a repeated product and no marked row cannot be activated.
    "Create_Sales_Agreement_From_Quote.Set_new_SA_Product":
        "Dupe_check (productIdList Contains loopSAProduct.ProductId: "
        "Add_SA_Prod_to_List > Loop_through_Quote_Products; "
        "repeatedProductIds Contains loopSAProduct.ProductId: "
        "Mark_for_Actuals_Calculation > Add_SA_Prod_to_List > Loop_through_Quote_Products; "
        "else: Add_SA_Prod_to_List > Loop_through_Quote_Products)",
    "Create_Sales_Agreement_From_Quote.Find_Repeated_Products": "defaultScheduleFrequency",
    "Create_Sales_Agreement_From_Quote.Loop_through_Quote_Products": "Insert_SA_Products",
    "Create_Sales_Agreement_From_Quote.Insert_SA_Products":
        "Is_Contract_Missing (Create_Pricing_Contract EqualTo true and "
        "Create_Contract_w_agreement.isSuccess EqualTo false: Contract_Not_Created_Error > Open_new_Sales_Agreement; "
        "else: Open_new_Sales_Agreement)",
}
EDIT = {
    "Contract": ("ContractTerm", "SalesAgreementId"),
    "ContractLineItem": ("AssetId", "EndDate", "StartDate"),
    "Entitlement": ("EndDate", "ServiceContractId", "StartDate"),
    "Order": ("BillingAddress", "SalesAgreementId", "ShippingAddress"),
    "SalesAgreementProduct": ("IsActualsCalculationProduct", "SalesPrice"),
    "ServiceContract": ("AccountId", "BillingAddress", "ContactId", "Description", "EndDate",
                        "ShippingAddress", "StartDate"),
}
# Where each flow takes the currency of what it creates or looks up, once for each place.
CURRENCY = {
    "Create_Sales_Agreement_From_Quote": ["Get_Quote.CurrencyIsoCode"] * 2,
    "Create_Work_Order_DRO": ["planSourceIdentifierId.CurrencyIsoCode"],
    "Quote_to_ServiceContract": ["get_Quote_Details.CurrencyIsoCode"],
    "RCA_Create_Quote_From_Contract": ["get_Contract_Details.CurrencyIsoCode"],
    "Sales_Agreement_Order_Execution": ["get_Sales_Agreement_details.CurrencyIsoCode"],
    "Service_Contract_Quoting": ["get_Running_User.DefaultCurrencyIsoCode"],
}
READ = {"Contract": ("SourceQuoteId",), "SalesAgreementProductSchedule": ("PlannedQuantity", "SalesPrice")}


def text(element, path):
    return element.findtext("/".join(NS + p for p in path.split("/")))


def load_flows():
    return {p.name.split(".")[0].removeprefix("RLM_MFG_"): ET.parse(p).getroot()
            for p in sorted(FLOWS.glob("*.flow-meta.xml"))}


def value(element, path):
    found = element.find("/".join(NS + p for p in path.split("/")))
    return "" if found is None else "".join(found.itertext()).strip()


def route(root, name, seen=()):
    """The path from an element, up to the next element that saves, acts, loops or calls a flow.

    A decision shows its conditions and where each outcome goes. An assignment shows the value it
    gives isSuccess, if any. "end" is where the flow stops, "back to X" where it returns to X.
    """
    if name is None:
        return "end"
    if name in seen:
        return f"back to {name}"
    seen += (name,)
    element = next((e for e in root if text(e, "name") == name), None)
    if element is None:
        return f"{name} (no such element)"
    tag = element.tag.removeprefix(NS)
    if tag in STOP:
        return name
    if tag == "decisions":
        outcomes = []
        for rule in element.findall(NS + "rules"):
            conditions = f" {text(rule, 'conditionLogic')} ".join(
                " ".join((text(c, "leftValueReference"), text(c, "operator"), value(c, "rightValue")))
                for c in rule.findall(NS + "conditions"))
            outcomes.append(f"{conditions}: {route(root, text(rule, 'connector/targetReference'), seen)}")
        otherwise = route(root, text(element, "defaultConnector/targetReference"), seen)
        return f"{name} ({'; '.join(outcomes)}; else: {otherwise})"
    if tag == "assignments":
        for item in element.findall(NS + "assignmentItems"):
            if text(item, "assignToReference") == "isSuccess":
                name = f"{name} [isSuccess = {value(item, 'value')}]"
    following = text(element, "connector/targetReference")
    return name if following is None else f"{name} > {route(root, following, seen)}"


def test_fault_routes():
    flows = load_flows()
    found = set()
    for flow, root in flows.items():
        for element in root:
            target = text(element, "faultConnector/targetReference")
            if target is None and element.tag.removeprefix(NS) not in FAULTABLE:
                continue
            key = f"{flow}.{text(element, 'name')}"
            found.add(key)
            check(f"{key} has the fault path that FAULT_ROUTES gives it",
                  route(root, target) if target else "no fault connector", FAULT_ROUTES.get(key, "not in FAULT_ROUTES"))
    check("FAULT_ROUTES names no element that is gone", sorted(set(FAULT_ROUTES) - found), [])


def test_after_routes():
    flows = load_flows()
    for key, expected in AFTER_ROUTES.items():
        flow, name = key.split(".")
        root = flows.get(flow, ())
        element = next((e for e in root if text(e, "name") == name), None)
        kind = "connector" if element is None or element.tag != NS + "loops" else "noMoreValuesConnector"
        check(f"after {key}, the flow takes the path that AFTER_ROUTES gives it",
              element is not None and route(root, text(element, f"{kind}/targetReference")), expected)
    reporting = {"RLM_MFG_" + flow for flow, root in flows.items() if "isSuccess" in outputs(root)}
    called = {f"{flow}.{text(e, 'name')}" for flow, root in flows.items() for e in root.findall(NS + "subflows")
              if text(e, "flowName") in reporting}
    check("every call of a flow that reports isSuccess is in AFTER_ROUTES", sorted(called - set(AFTER_ROUTES)), [])


def outputs(root):
    return {text(v, "name") for v in root.findall(NS + "variables") if text(v, "isOutput") == "true"}


def test_flow_state():
    flows = load_flows()
    check("the flows were found", bool(flows), True)
    for flow, root in flows.items():
        check(f"{flow} is Active", text(root, "status"), "Active")
        if any(text(i, "assignToReference") == "isSuccess" for i in root.iter(NS + "assignmentItems")):
            check(f"{flow} returns isSuccess", "isSuccess" in outputs(root), True)


def test_seller_field_access():
    granted = {text(e, "field"): (text(e, "readable"), text(e, "editable"))
               for e in ET.parse(RCA).getroot().findall(NS + "fieldPermissions")}
    for fields, level in ((EDIT, ("true", "true")), (READ, ("true", "false"))):
        for name in (f"{obj}.{f}" for obj, fs in fields.items() for f in fs):
            check(f"RLM_MFG_RCA grants {name} (readable, editable)", granted.get(name), level)


def test_currency_is_carried():
    for flow, root in load_flows().items():
        used = [e.text for e in root.iter(NS + "elementReference") if (e.text or "").endswith("CurrencyIsoCode")]
        check(f"{flow} takes the currency from the record it starts from", used, CURRENCY.get(flow, []))


def test_step_error_screen():
    root = ET.parse(FLOWS / "RLM_MFG_Order_to_Svc_Contract_DRO_Task.flow-meta.xml").getroot()
    screens = {text(s, "name"): s for s in root.findall(NS + "screens")}
    for read in root.findall(NS + "recordLookups"):
        screen = screens.get(text(read, "faultConnector/targetReference"))
        check(f"{text(read, 'name')} faults to a screen with no Finish and no footer",
              screen is not None and (text(screen, "allowFinish"), text(screen, "showFooter")), ("false", "false"))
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
