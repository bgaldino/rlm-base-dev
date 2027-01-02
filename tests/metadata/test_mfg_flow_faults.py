#!/usr/bin/env python3
"""The manufacturing flows handle a failed save, and users have the field access they need.

Rules, most of them broken before, none of which gives an error at deploy time:
- Every element that reads or saves data or runs an action has a fault connector, and the path from
  it is the one in FAULT_ROUTES: through the rollback where there is one, to an error screen or to
  an assignment of isSuccess = false. The flow that runs after a contract is saved goes on to the
  next element instead. A new element without a connector ends in an unhandled flow error.
- A flow that calls a subflow which reports isSuccess acts on it, by the path in AFTER_ROUTES. The
  quote flow takes that output in a way that an org with an older subflow accepts.
- Every flow is Active.
- RLM_MFG_RCA grants the standard fields the flows read and write, directly or through their Apex
  classes. Some losses are silent when the grant is missing: an order saved at a unit price of 0,
  a discounted quote's agreement saved at list price, entitlements saved without their
  contract. So the list is kept whole, at the level measured on an org.
- Where a flow names a currency, it is the one CURRENCY gives: of the record it starts from, except in
  the service contract quote, which takes the default currency of the user. The test reads the
  references. It cannot tell that a create or a lookup which names no currency needs one.
- Nothing is saved, and no action runs, before a flow has checked that the quote lines are priced.
- The values a refactoring could drop with no deploy error are in VALUES, and the lookup filters and
  sorts that decide which records are used are in LOOKUPS.
- No manufacturing flow gives a contract a term. The prices of a contract that is linked to a sales agreement end with the
  agreement at the latest, and the screen checks the dates before the agreement is saved.
- The sample obligations of a new contract have the names and texts in OBLIGATIONS.
- A new contract's address comes from its own account, never from the quote's. Where the account has no
  value, the contract keeps its own: writing the empty value would erase what a user typed.
- A screen asks for a number of terms only when a product is sold for a term, and for a start date only
  when one is sold for a term or billed until it is cancelled. The most terms it takes is the maximum
  of the Apex classes.
- Only the screens in OFFERS_PREVIOUS allow Previous. None of them leads back past a save today; the
  test sees the screens, not a path that is changed to reach one after a save.
- For a one-time sales agreement the screen asks for the end date, in place of the schedule count: the
  platform requires the date and takes only a count of 1. For any other frequency the flow sends no
  end date, and the platform calculates it.
- A second order date starts from empty lists and an empty choice of products.
- The error screens of the fulfillment step flow offer no Finish. Finishing the flow completes the
  step, so a Finish there completed it with no service contract. After a failed read there is no
  screen to go back to either, so that one has no footer.

Run from the repo root: python tests/metadata/test_mfg_flow_faults.py (no org, no dependencies).
"""
import os
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

# tests/ itself, for the shared harness (_harness.py).
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.realpath(__file__))))
from _harness import Harness  # noqa: E402

harness = Harness("mfg flow faults")
check = harness.equal
REPO = Path(__file__).resolve().parents[2]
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
    "Contracts_Add_Obligations.Update_Contract_Fields": "On_Time_Delivery_Obligation",
    "Contracts_Add_Obligations.On_Time_Delivery_Obligation": "Product_Conformance_Obligation",
    "Contracts_Add_Obligations.Product_Conformance_Obligation": "Regulatory_Compliance_Obligation",
    "Contracts_Add_Obligations.Regulatory_Compliance_Obligation": "Safe_Handling_and_Use_Obligation",
    "Contracts_Add_Obligations.Safe_Handling_and_Use_Obligation":
        "Payment_and_Acceptance_Obligation",
    "Contracts_Add_Obligations.Payment_and_Acceptance_Obligation": "Absorb_Obligation_Fault",
    "Create_Sales_Agreement_From_Quote.Get_Quote": "Sales_Agreement_Creation_Error",
    "Create_Sales_Agreement_From_Quote.Get_Unpriced_Quote_Lines": "Sales_Agreement_Creation_Error",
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
    "RCA_Create_Quote_From_Contract.Get_Term_Selling_Models": "Quote_Creation_Error",
    "RCA_Create_Quote_From_Contract.Get_Term_Product": "Quote_Creation_Error",
    "RCA_Create_Quote_From_Contract.Get_Evergreen_Selling_Models": "Quote_Creation_Error",
    "RCA_Create_Quote_From_Contract.Get_Evergreen_Product": "Quote_Creation_Error",
    "RCA_Create_Quote_From_Contract.Create_Quote": "Quote_Creation_Error",
    "RCA_Create_Quote_From_Contract.open_Quote": "Open_Quote_Error",
    "RC_Create_Contract_From_Quote.GetQuoteLineItemsWithPrice": CONTRACT_READ_FAULT,
    "RC_Create_Contract_From_Quote.GetQuoteLineItemsWithDiscount": CONTRACT_READ_FAULT,
    "RC_Create_Contract_From_Quote.CreateContract": CONTRACT_FAULT,
    "RC_Create_Contract_From_Quote.Get_Sales_Agreement_End": CONTRACT_FAULT,
    "RC_Create_Contract_From_Quote.End_Contract_Prices": CONTRACT_FAULT,
    "RC_Create_Contract_From_Quote.Update_Contract_SalesAgreementId_Field": CONTRACT_FAULT,
    "RC_Create_Sales_Agreement_From_Contract.get_Contract": "Contract_Details_Error",
    "Sales_Agreement_Order_Execution.get_Sales_Agreement_details": "Order_Creation_Error",
    "Sales_Agreement_Order_Execution.get_SA_Product_Schedules": "Order_Creation_Error",
    "Sales_Agreement_Order_Execution.Get_Term_Selling_Models": "Order_Creation_Error",
    "Sales_Agreement_Order_Execution.Get_Term_Entry": "Order_Creation_Error",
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
    "Contracts_Add_Obligations.Update_Contract_Fields": "On_Time_Delivery_Obligation",
    "Contracts_Add_Obligations.On_Time_Delivery_Obligation": "Product_Conformance_Obligation",
    "Contracts_Add_Obligations.Product_Conformance_Obligation": "Regulatory_Compliance_Obligation",
    "Contracts_Add_Obligations.Regulatory_Compliance_Obligation": "Safe_Handling_and_Use_Obligation",
    "Contracts_Add_Obligations.Safe_Handling_and_Use_Obligation": "Payment_and_Acceptance_Obligation",
    "Contracts_Add_Obligations.Payment_and_Acceptance_Obligation": "end",
    "Add_QuoteLineItem_to_Quote.PlaceSalesTransactionIA": "Get_Quote_Lines_After",
    "Add_QuoteLineItem_to_Quote.Get_Quote_Lines_After":
        "Count_Quote_Lines_After > Was_Quote_Line_Saved "
        "(QuoteLinesAfter GreaterThanOrEqualTo ExpectedLineCount: Populate_Output_Message [isSuccess = true]; "
        "else: Populate_Refused_Message [isSuccess = false])",
    # Without the loop the first screen does not know the start dates of the lines.
    "Create_Sales_Agreement_From_Quote.Get_Quote_Line_Items": "Find_Repeated_Products",
    "RC_Create_Contract_From_Quote.CreateContract":
        "SetOutputVariables [isSuccess = true] > Check_if_SalesAgreement_Exists "
        "(salesAgreementId IsBlank false: Get_Sales_Agreement_End; else: end)",
    "RCA_Create_Quote_From_Contract.add_QL_Items":
        "Were_Lines_Added (LinesAdded EqualTo true: Pricing > open_Quote; "
        "else: Roll_Back_Quote > Quote_Line_Error)",
    # The products are read before the first screen, which asks for a start date and a term only if one needs them.
    "RCA_Create_Quote_From_Contract.each_Contract_Item":
        "Has_Products (ContractProductIds IsEmpty false: Get_Term_Selling_Models; else: New_Quote > Create_Quote)",
    "RCA_Create_Quote_From_Contract.each_Term_Selling_Model": "Get_Term_Product",
    "RCA_Create_Quote_From_Contract.Get_Term_Product": "Get_Evergreen_Selling_Models",
    "RCA_Create_Quote_From_Contract.each_Evergreen_Selling_Model": "Get_Evergreen_Product",
    "RCA_Create_Quote_From_Contract.Get_Evergreen_Product": "New_Quote > Create_Quote",
    "RCA_Create_Quote_From_Contract.Create_Quote":
        "Were_Products_Found (ContractProductIds IsEmpty false: add_QL_Items; else: Pricing > open_Quote)",
    "Quote_to_ServiceContract.get_Svc_Contract_Parent_QL":
        "Is_There_a_Service_Contract_Line (get_Svc_Contract_Parent_QL IsNull true: No_Service_Contract_Line_Error; "
        "else: Is_Line_Priced (get_Svc_Contract_Parent_QL.NetUnitPrice IsNull true: Line_Not_Priced_Error; "
        "else: get_Quote_Line_Entitlements))",
    "Sales_Agreement_Order_Execution.get_SA_Product_Schedules": "Start_Entry_List > each_Product_Schedule",
    # With no way round Get_Term_Entry, a date without products cannot keep the answer for an earlier date.
    "Sales_Agreement_Order_Execution.each_Product_Schedule": "Get_Term_Selling_Models",
    "Sales_Agreement_Order_Execution.each_Term_Selling_Model": "Get_Term_Entry",
    "Sales_Agreement_Order_Execution.Get_Term_Entry": "Select_Products > create_Order",
    "Create_Sales_Agreement_From_Quote.Name_Unpriced_Lines": "Quote_Not_Priced_Error",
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
# The path for each item of a loop that finds something out.
EACH_ROUTES = {
    "Create_Sales_Agreement_From_Quote.Name_Unpriced_Lines": "Add_Unpriced_Line > Name_Unpriced_Lines",
    "RCA_Create_Quote_From_Contract.each_Contract_Item":
        "Is_Item_a_Product (each_Contract_Item.ItemId StartsWith 01t: Collect_Product > each_Contract_Item; "
        "else: each_Contract_Item)",
    "RCA_Create_Quote_From_Contract.each_Term_Selling_Model": "Collect_Term_Selling_Model > each_Term_Selling_Model",
    "RCA_Create_Quote_From_Contract.each_Evergreen_Selling_Model":
        "Collect_Evergreen_Selling_Model > each_Evergreen_Selling_Model",
    "Sales_Agreement_Order_Execution.each_Product_Schedule": "Collect_Price_Book_Entry > each_Product_Schedule",
    "Sales_Agreement_Order_Execution.each_Term_Selling_Model": "Collect_Term_Selling_Model > each_Term_Selling_Model",
    "Create_Sales_Agreement_From_Quote.Find_Repeated_Products":
        "Note_Line_Start > Is_Product_Repeated (seenProductIds Contains Find_Repeated_Products.Product2Id: "
        "Note_Repeated_Product > Find_Repeated_Products; else: Note_Product > Find_Repeated_Products)",
}
# The sample obligations of a new contract, in the owner's words: element, name, party and text.
OBLIGATIONS = [
    ("On_Time_Delivery_Obligation", "On-Time Delivery Obligation", "FIRST_PARTY",
     "Badger will ensure 95% on-time delivery of the products in this contract."),
    ("Product_Conformance_Obligation", "Product Conformance Obligation", "FIRST_PARTY",
     "Badger will ensure that the products in this contract meet the agreed specifications."),
    ("Regulatory_Compliance_Obligation", "Regulatory Compliance Obligation", "FIRST_PARTY",
     "Badger will produce and deliver the products in this contract in compliance with the laws and standards that "
     "apply to them."),
    ("Safe_Handling_and_Use_Obligation", "Safe Handling and Use Obligation", "OTHER_PARTY",
     "The customer will handle, store and use the products in this contract in compliance with the laws, regulations "
     "and permits that apply, and according to the documentation supplied with them."),
    ("Payment_and_Acceptance_Obligation", "Payment and Acceptance Obligation", "OTHER_PARTY",
     "The customer will pay the full agreed price for the products in this contract, in the currency and on the "
     "payment terms that the contract specifies, and will accept delivery of products that conform to it."),
]
EDIT = {
    # No manufacturing flow sets the term: the user types it on the contract. The platform's contract action fills
    # the source quote only for a user with edit on it, and the obligations flow starts only when it is filled.
    "Contract": ("ContractTerm", "SalesAgreementId", "SourceQuoteId"),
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
# For each lookup, the filters and sort that decide which records it gives. Without IsActive the
# service contract quote takes an inactive price; without the sort the lines change order.
LOOKUPS = {
    "Create_Sales_Agreement_From_Quote.Get_Quote_Line_Items": ["QuoteId EqualTo recordId", "sort LineNumber Asc"],
    "Create_Sales_Agreement_From_Quote.Get_Unpriced_Quote_Lines":
        ["NetUnitPrice IsNull true", "QuoteId EqualTo recordId", "sort LineNumber Asc"],
    "RC_Create_Contract_From_Quote.Get_Sales_Agreement_End": ["Id EqualTo salesAgreementId"],
    "RC_Create_Contract_From_Quote.Update_Contract_SalesAgreementId_Field": ["Id EqualTo outputContractId"],
    "RCA_Create_Quote_From_Contract.Get_Term_Selling_Models": ["SellingModelType EqualTo TermDefined"],
    "RCA_Create_Quote_From_Contract.Get_Term_Product":
        ["IsDefault EqualTo true", "Product2Id In ContractProductIds", "ProductSellingModelId In TermSellingModelIds"],
    "RCA_Create_Quote_From_Contract.Get_Evergreen_Selling_Models": ["SellingModelType EqualTo Evergreen"],
    "RCA_Create_Quote_From_Contract.Get_Evergreen_Product":
        ["IsDefault EqualTo true", "Product2Id In ContractProductIds", "ProductSellingModelId In EvergreenSellingModelIds"],
    # Both dates belong to the period: the next one starts the day after EndDate. With GreaterThan, an
    # order dated on the last day of a period found no products.
    "Sales_Agreement_Order_Execution.get_SA_Product_Schedules":
        ["EndDate GreaterThanOrEqualTo Order_Date", "RLM_MFG_SalesAgreementId__c EqualTo salesagreementIdLEFT",
         "StartDate LessThanOrEqualTo Order_Date"],
    "Sales_Agreement_Order_Execution.Get_Term_Selling_Models": ["SellingModelType EqualTo TermDefined"],
    "Sales_Agreement_Order_Execution.Get_Term_Entry":
        ["Id In ScheduleEntryIds", "ProductSellingModelId In TermSellingModelIds"],
    "Service_Contract_Quoting.get_PB_Entry_for_Service_Contract":
        ["CurrencyIsoCode EqualTo get_Running_User.DefaultCurrencyIsoCode", "IsActive EqualTo true",
         "Pricebook2Id EqualTo SelectPricebook2.firstSelectedRow.Id",
         "Product2Id EqualTo ServiceContracts.firstSelectedRow.Id"],
}
# The lookups that must give every record they find: a list that is looped over, shown or counted.
ALL_RECORDS = [
    "Add_QuoteLineItem_to_Quote.Get_Quote_Lines_After",
    "Create_Sales_Agreement_From_Quote.Get_Quote_Line_Items",
    "Create_Sales_Agreement_From_Quote.Get_Unpriced_Quote_Lines",
    "RCA_Create_Quote_From_Contract.Get_Evergreen_Selling_Models",
    "RCA_Create_Quote_From_Contract.Get_Term_Selling_Models",
    "Quote_to_ServiceContract.get_Quote_Line_Entitlements",
    "RCA_Create_Quote_From_Contract.get_contract_line_items",
    "RC_Create_Contract_From_Quote.GetQuoteLineItemsWithDiscount",
    "RC_Create_Contract_From_Quote.GetQuoteLineItemsWithPrice",
    "Sales_Agreement_Order_Execution.Get_Term_Selling_Models",
    "Sales_Agreement_Order_Execution.get_SA_Product_Schedules",
    "Service_Contract_Quoting.get_Assets",
    "Service_Contract_Quoting.get_Pricebooks",
    "Service_Contract_Quoting.get_Prod2_Service_Contract",
]
# The only screens that allow Previous (Order_Details_Error has no footer, so it shows none). None of
# them leads back past a save, which could make a second record: the pages of a subflow count too,
# because its caller may have saved.
OFFERS_PREVIOUS = [
    "Create_Sales_Agreement_From_Quote.New_Sales_Agreement",
    "Order_to_Svc_Contract_DRO_Task.Contract_Creation_Error",
    "Order_to_Svc_Contract_DRO_Task.Order_Details_Error",
    "Order_to_Svc_Contract_DRO_Task.Service_Contract_Details",
    "Quote_to_ServiceContract.Service_Contract_Details",
    "RCA_Create_Quote_From_Contract.New_Quote",
    "RC_Create_Contract_From_Quote.CreateContractPricesConfirmationScreen",
    "RC_Create_Sales_Agreement_From_Contract.Quote_Doesn_t_Exist",
    "Sales_Agreement_Order_Execution.Select_Products",
    "Sales_Agreement_Order_Execution.Select_an_Order_Date",
    "Service_Contract_Quoting.AssetsScreen",
    "Service_Contract_Quoting.Select_Pricebook",
    "Service_Contract_Quoting.Service_Contract_Offerings",
]
# The assignments that build or empty a list or a text, or that count. "Add" keeps what is there,
# "Assign" replaces it and "AssignCount" stores the number of records. NoEntryIds is never set, so assigning it empties a list.
ASSIGNMENTS = {
    "Add_QuoteLineItem_to_Quote.Count_Quote_Lines_After": ["QuoteLinesAfter AssignCount Get_Quote_Lines_After"],
    "Create_Sales_Agreement_From_Quote.Add_SA_Prod_to_List":
        ["recsSAProducts Add loopSAProduct", "productIdList Add loopSAProduct.ProductId"],
    "Create_Sales_Agreement_From_Quote.Note_Line_Start":
        ["firstLineStart Assign FirstLineStartNext", "lastLineStart Assign LastLineStartNext"],
    "Create_Sales_Agreement_From_Quote.Note_Product": ["seenProductIds Add Find_Repeated_Products.Product2Id"],
    "Create_Sales_Agreement_From_Quote.Note_Repeated_Product":
        ["repeatedProductIds Add Find_Repeated_Products.Product2Id"],
    "Quote_to_ServiceContract.Assign_Maintenance_Entitlement_Collection_Counter":
        ["EntitlementCollection Add EntitlementVar", "MaintenanceCounter Add 1.0"],
    "Quote_to_ServiceContract.Assign_Non_Maintenance_Entitlement_Collection":
        ["EntitlementCollection Add EntitlementVar"],
    "RC_Create_Contract_From_Quote.SetQuoteLineItemsRecordsCountForDiscount":
        ["RecordsCount AssignCount GetQuoteLineItemsWithDiscount"],
    "RC_Create_Contract_From_Quote.SetQuoteLineItemsRecordsCountForPrice":
        ["RecordsCount AssignCount GetQuoteLineItemsWithPrice"],
    "Create_Sales_Agreement_From_Quote.Add_Unpriced_Line": ["unpricedLineNames Assign UnpricedLineNamesNext"],
    "RCA_Create_Quote_From_Contract.Collect_Product": ["ContractProductIds Add each_Contract_Item.ItemId"],
    "RCA_Create_Quote_From_Contract.Collect_Term_Selling_Model": ["TermSellingModelIds Add each_Term_Selling_Model.Id"],
    "RCA_Create_Quote_From_Contract.Collect_Evergreen_Selling_Model":
        ["EvergreenSellingModelIds Add each_Evergreen_Selling_Model.Id"],
    "Sales_Agreement_Order_Execution.Start_Entry_List":
        ["ScheduleEntryIds Assign NoEntryIds", "TermSellingModelIds Assign NoEntryIds"],
    "Sales_Agreement_Order_Execution.Collect_Price_Book_Entry":
        ["ScheduleEntryIds Add each_Product_Schedule.RLM_MFG_PricebookEntryId__c"],
    "Sales_Agreement_Order_Execution.Collect_Term_Selling_Model": ["TermSellingModelIds Add each_Term_Selling_Model.Id"],
}
# A new contract's address, field by field: its own account's value, or the contract's where the account has none.
ADDRESS_FIELDS = [side + part for side in ("Billing", "Shipping")
                  for part in ("Street", "City", "State", "PostalCode", "Country")]
# Formulas whose value goes into a message or a saved record.
FORMULAS = {
    **{f"Contracts_Add_Obligations.Contract{field}":
       f"BLANKVALUE({{!$Record.Account.{field}}}, {{!$Record.{field}}})" for field in ADDRESS_FIELDS},
    # Every name so far, then this one, with the line number: a product can be on two unpriced lines.
    "Create_Sales_Agreement_From_Quote.UnpricedLineNamesNext":
        'IF(ISBLANK({!unpricedLineNames}), "", {!unpricedLineNames} + ", ") + '
        '{!Name_Unpriced_Lines.RLM_MFG_Product_Name_formula__c} + " (line " + {!Name_Unpriced_Lines.LineNumber} + ")"',
    "Create_Sales_Agreement_From_Quote.AgreementEndDate": 'IF({!Schedule_Frequency} = "Onetime", {!End_Date}, NULL)',
    "Create_Sales_Agreement_From_Quote.AgreementScheduleCount":
        'IF({!Schedule_Frequency} = "Onetime", 1, {!Schedule_Count})',
    "Create_Sales_Agreement_From_Quote.AgreementStartDefault":
        "IF({!Create_Pricing_Contract}, {!PricingContractStart}, {!$Flow.CurrentDate})",
    # The platform's own end date for an agreement of whole months: from 30 April, one month ends on
    # 29 May. ADDMONTHS from the start date itself goes from month end to month end, which gives 30 May.
    "Create_Sales_Agreement_From_Quote.AgreementMonths":
        '{!Schedule_Count} * CASE({!Schedule_Frequency}, "Monthly", 1, "Quarterly", 3, "Yearly", 12, 0)',
    "Create_Sales_Agreement_From_Quote.AgreementEndMonth":
        "ADDMONTHS(DATE(YEAR({!Start_Date}), MONTH({!Start_Date}), 1), {!AgreementMonths})",
    "Create_Sales_Agreement_From_Quote.AgreementLastDay":
        'IF({!Schedule_Frequency} = "Onetime", {!End_Date}, IF({!Schedule_Frequency} = "Weekly", '
        "{!Start_Date} + 7 * {!Schedule_Count} - 1, "
        "IF(DAY({!Start_Date}) > DAY(ADDMONTHS({!AgreementEndMonth}, 1) - 1), "
        "ADDMONTHS({!AgreementEndMonth}, 1) - 2, {!AgreementEndMonth} + DAY({!Start_Date}) - 2)))",
    # The platform dates a contract in UTC: today, or the first start date of a line if that is earlier.
    "Create_Sales_Agreement_From_Quote.TodayInUtc": "DATEVALUE(LEFT(TEXT({!$Flow.CurrentDateTime}), 10))",
    "Create_Sales_Agreement_From_Quote.LineStart":
        "IF(ISNULL({!Find_Repeated_Products.StartDate}), {!TodayInUtc}, {!Find_Repeated_Products.StartDate})",
    "Create_Sales_Agreement_From_Quote.FirstLineStartNext":
        "IF(ISNULL({!firstLineStart}), {!LineStart}, "
        "IF({!LineStart} < {!firstLineStart}, {!LineStart}, {!firstLineStart}))",
    "Create_Sales_Agreement_From_Quote.LastLineStartNext":
        "IF(ISNULL({!lastLineStart}), {!LineStart}, IF({!LineStart} > {!lastLineStart}, {!LineStart}, {!lastLineStart}))",
    "Create_Sales_Agreement_From_Quote.PricingContractStart":
        "IF(OR(ISNULL({!firstLineStart}), {!firstLineStart} > {!TodayInUtc}), {!TodayInUtc}, {!firstLineStart})",
    "RC_Create_Contract_From_Quote.LastPriceMoment":
        'DATETIMEVALUE(TEXT({!Get_Sales_Agreement_End.EndDate}) & " 23:59:59")',
    "RCA_Create_Quote_From_Contract.LineStartDate": 'IF(ISNULL({!Line_Start_Date}), "", TEXT({!Line_Start_Date}))',
}
# What an element sets or passes on, by field, input or variable name.
VALUES = {
    "Add_QuoteLineItem_to_Quote.Build_Quote_Line_Graph.numberOfTerms": "NumberOfTerms",
    "Add_QuoteLineItem_to_Quote.Build_Quote_Line_Graph.productIds": "ProductIds",
    "Add_QuoteLineItem_to_Quote.Build_Quote_Line_Graph.startDate": "StartDate",
    "Contracts_Add_Obligations.Update_Contract_Fields.Name": "$Record.SourceQuote.Name",
    **{f"Contracts_Add_Obligations.Update_Contract_Fields.{field}": f"Contract{field}" for field in ADDRESS_FIELDS},
    "Create_Sales_Agreement_From_Quote.Create_New_Sales_Agreement.EndDate": "AgreementEndDate",
    "Create_Sales_Agreement_From_Quote.Create_New_Sales_Agreement.ScheduleCount": "AgreementScheduleCount",
    "Create_Sales_Agreement_From_Quote.Create_New_Sales_Agreement.ScheduleFrequency": "Schedule_Frequency",
    # The loop reuses one record, so the mark is taken off for each line before the first of a repeat gets it.
    "Create_Sales_Agreement_From_Quote.Mark_for_Actuals_Calculation.IsActualsCalculationProduct": "true",
    "Create_Sales_Agreement_From_Quote.Set_new_SA_Product.IsActualsCalculationProduct": "false",
    "Create_Sales_Agreement_From_Quote.Set_new_SA_Product.SalesPrice": "Loop_through_Quote_Products.NetUnitPrice",
    # Without the agreement's Id the contract is made, but its prices are not ended and it is not linked.
    "Create_Sales_Agreement_From_Quote.Create_Contract_w_agreement.salesAgreementId": "Create_New_Sales_Agreement",
    "RC_Create_Contract_From_Quote.Update_Contract_SalesAgreementId_Field.SalesAgreementId": "salesAgreementId",
    "RCA_Create_Quote_From_Contract.add_QL_Items.NumberOfTerms": "Number_of_Terms",
    "RCA_Create_Quote_From_Contract.add_QL_Items.ProductIds": "ContractProductIds",
    "RCA_Create_Quote_From_Contract.add_QL_Items.StartDate": "LineStartDate",
    "Sales_Agreement_Order_Execution.create_Order.numberOfTerms": "Number_of_Terms",
    "Sales_Agreement_Order_Execution.create_Order.orderDate": "Order_Date",
    "Sales_Agreement_Order_Execution.create_Order.salesagreementProductSchedules": "Products.selectedRows",
}
# The decision in each flow that stops an unpriced quote, and where its outcomes go.
PRICE_GATES = {
    "Create_Sales_Agreement_From_Quote.Is_Quote_Priced":
        "Is_Quote_Priced (Get_Unpriced_Quote_Lines IsEmpty true: Check_if_AccountId_Is_Null "
        "(Get_Quote.QuoteAccountId IsNull true: Update_QuoteAccountId; else: Get_Quote_Line_Items); "
        "else: Name_Unpriced_Lines)",
    "Quote_to_ServiceContract.Is_Line_Priced":
        "Is_Line_Priced (get_Svc_Contract_Parent_QL.NetUnitPrice IsNull true: Line_Not_Priced_Error; "
        "else: get_Quote_Line_Entitlements)",
}
# The fields that appear only for some products, and the lookups of which one must have found a product.
TERM_FIELDS = {
    "RCA_Create_Quote_From_Contract": {
        "Term_Text": ["Get_Term_Product.Id"],
        "Line_Start_Date": ["Get_Term_Product.Id", "Get_Evergreen_Product.Id"],
        "Number_of_Terms": ["Get_Term_Product.Id"]},
    "Sales_Agreement_Order_Execution": {
        "Term_Text": ["Get_Term_Entry.Id"], "Number_of_Terms": ["Get_Term_Entry.Id"]},
}
GRAPH_CLASS = REPO / "unpackaged/post_manufacturing_core/classes/RLM_MFG_QuoteLineGraph.cls"
APEX_CLASSES = ["RLM_MFG_OrderToServiceContract", "RLM_MFG_QuoteLineGraph", "RLM_MFG_SalesAgreementRLMOrder",
                "RLM_MFG_ServiceContractQuote"]
READ = {"SalesAgreementProductSchedule": ("PlannedQuantity", "SalesPrice")}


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
    for key, expected in EACH_ROUTES.items():
        flow, name = key.split(".")
        check(f"for each item, {key} takes the path that EACH_ROUTES gives it",
              route(flows[flow], text(named(flows[flow], name), "nextValueConnector/targetReference")), expected)
    reporting = {"RLM_MFG_" + flow for flow, root in flows.items() if "isSuccess" in outputs(root)}
    called = {f"{flow}.{text(e, 'name')}" for flow, root in flows.items() for e in root.findall(NS + "subflows")
              if text(e, "flowName") in reporting}
    check("every call of a flow that reports isSuccess is in AFTER_ROUTES", sorted(called - set(AFTER_ROUTES)), [])
    # An org whose active subflow has no such output refuses a reference to the subflow element, but
    # not an output assignment, so the whole bundle deploys in one step.
    source = ET.tostring(flows["RCA_Create_Quote_From_Contract"], encoding="unicode")
    call = named(flows["RCA_Create_Quote_From_Contract"], "add_QL_Items")
    check("the outputs of add_QL_Items come through output assignments",
          sorted((text(o, "name"), text(o, "assignToReference")) for o in call.findall(NS + "outputAssignments")),
          [("errorMessage", "LinesError"), ("isSuccess", "LinesAdded")])
    check("nothing refers to an output of the element add_QL_Items", "add_QL_Items." in source, False)
    check("LinesAdded and LinesError are variables of the right type",
          [text(named(flows["RCA_Create_Quote_From_Contract"], n), "dataType") for n in ("LinesAdded", "LinesError")],
          ["Boolean", "String"])
    # The subflow handles its fault itself, so $Flow.FaultMessage would be blank on this screen.
    check("the screen for refused lines shows the message of the subflow",
          "{!LinesError}" in "".join(named(flows["RCA_Create_Quote_From_Contract"], "Quote_Line_Error").itertext()), True)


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
    classes = sorted(text(e, "apexClass") for e in ET.parse(RCA).getroot().findall(NS + "classAccesses")
                     if text(e, "enabled") == "true")
    check("RLM_MFG_RCA gives access to the Apex classes of the flows", classes, APEX_CLASSES)


def test_currency_is_carried():
    for flow, root in load_flows().items():
        used = [e.text for e in root.iter(NS + "elementReference") if (e.text or "").endswith("CurrencyIsoCode")]
        check(f"{flow} takes the currency from the record it starts from", used, CURRENCY.get(flow, []))


def named(root, name):
    return next((e for e in root if text(e, "name") == name), ET.Element("missing"))


def test_error_screens_show_the_error():
    for flow, root in load_flows().items():
        screens = {text(s, "name"): s for s in root.findall(NS + "screens")}
        formulas = {text(f, "name"): text(f, "expression") for f in root.findall(NS + "formulas")}
        for element in root:
            target = text(element, "faultConnector/targetReference")
            for name in [n for n in screens if target and n in route(root, target)]:
                shown = "".join(screens[name].itertext())
                shown += "".join(e or "" for n, e in formulas.items() if "{!" + n + "}" in shown)
                kept = any("$Flow.FaultMessage" in "".join(a.itertext()) for a in root.findall(NS + "assignments"))
                check(f"{flow}.{text(element, 'name')}: the screen {name} shows the error",
                      "$Flow.FaultMessage" in shown or (kept and "essage}" in shown), True)


def test_lookups_and_values():
    flows = load_flows()
    for key, expected in LOOKUPS.items():
        flow, name = key.split(".")
        element = named(flows[flow], name)
        got = sorted(f"{text(f, 'field')} {text(f, 'operator')} {value(f, 'value')}" for f in element.findall(NS + "filters"))
        if text(element, "sortField"):
            got.append(f"sort {text(element, 'sortField')} {text(element, 'sortOrder')}")
        check(f"{key} uses the filters and sort in LOOKUPS", (text(element, "filterLogic"), got), ("and", expected))
    for key, expected in VALUES.items():
        flow, name, field = key.split(".")
        got = [value(i, "value") for i in named(flows[flow], name) if field in (
            text(i, "field"), text(i, "name"), (text(i, "assignToReference") or "").split(".")[-1])]
        check(f"{key} is set as in VALUES", got, [expected])
    for key in ALL_RECORDS:
        flow, name = key.split(".")
        check(f"{key} gives every record, not the first one",
              text(named(flows[flow], name), "getFirstRecordOnly"), "false")
    lists = {f"{flow}.{text(a, 'name')}" for flow, root in flows.items() for a in root.findall(NS + "assignments")
             if any(text(i, "operator") != "Assign" for i in a.findall(NS + "assignmentItems"))}
    check("every assignment that adds or counts is in ASSIGNMENTS", sorted(lists - set(ASSIGNMENTS)), [])
    for key, expected in ASSIGNMENTS.items():
        flow, name = key.split(".")
        got = [f"{text(i, 'assignToReference')} {text(i, 'operator')} {value(i, 'value')}"
               for i in named(flows[flow], name).findall(NS + "assignmentItems")]
        check(f"{key} assigns as in ASSIGNMENTS", got, expected)
    for key, expected in FORMULAS.items():
        flow, name = key.split(".")
        check(f"{key} is the formula in FORMULAS", text(named(flows[flow], name), "expression"), expected)


def test_going_back():
    flows = load_flows()
    offered = [f"{flow}.{text(screen, 'name')}" for flow, root in flows.items()
               for screen in root.findall(NS + "screens") if text(screen, "allowBack") != "false"]
    check("only the screens of OFFERS_PREVIOUS allow Previous", sorted(offered), sorted(OFFERS_PREVIOUS))
    order = flows["Sales_Agreement_Order_Execution"]
    table = next((f for f in order.iter(NS + "fields") if text(f, "name") == "Products"), ET.Element("missing"))
    check("a second order date starts with no product chosen", text(table, "inputsOnNextNavToAssocScrn"), "ResetValues")


def test_sample_obligations():
    creates = load_flows()["Contracts_Add_Obligations"].findall(NS + "recordCreates")
    got = []
    for element in creates:
        values = {text(i, "field"): value(i, "value") for i in element.findall(NS + "inputAssignments")}
        got.append((text(element, "name"), values.get("Name"), values.get("Party"), values.get("Description")))
        check(f"{text(element, 'name')} belongs to the contract, starts with it and is Compliant",
              (text(element, "object"), values.get("ReferenceObjectId"), values.get("StartDate"), values.get("Status")),
              ("Obligation", "$Record.Id", "$Record.StartDate", "Compliant"))
    check("the sample obligations are the five in OBLIGATIONS, word for word", sorted(got), sorted(OBLIGATIONS))


def test_contract_address_source():
    path = FLOWS / "RLM_MFG_Contracts_Add_Obligations.flow-meta.xml"
    check("the contract address takes nothing from the quote's account", "QuoteAccount" in path.read_text(encoding="utf-8"), False)


def test_discount_is_not_copied():
    source = (FLOWS / "RLM_MFG_Create_Sales_Agreement_From_Quote.flow-meta.xml").read_text(encoding="utf-8")
    check("the agreement flow does not write the discount: the net price already has it",
          "DiscountPercentage" in source, False)


def test_price_gates():
    flows = load_flows()
    for key, expected in PRICE_GATES.items():
        flow, gate = key.split(".")
        root = flows[flow]
        check(f"{key} has the outcomes in PRICE_GATES", route(root, gate), expected)
        reached, todo = set(), [text(root.find(NS + "start"), "connector/targetReference")]
        while todo:
            name = todo.pop()
            if name in reached or name == gate or name is None:
                continue
            reached.add(name)
            todo += [t.text for t in named(root, name).iter(NS + "targetReference")]
        saves = [n for n in sorted(reached) if named(root, n).tag.removeprefix(NS) in
                 ("recordCreates", "recordUpdates", "recordDeletes", "actionCalls", "subflows")]
        check(f"{key}: nothing saves or acts before it", saves, [])


def test_term_fields():
    flows = load_flows()
    maximum = GRAPH_CLASS.read_text(encoding="utf-8").split("MAX_NUMBER_OF_TERMS = ")[1].split(";")[0]
    for flow, names in TERM_FIELDS.items():
        fields = {text(f, "name"): f for f in flows[flow].iter(NS + "fields")}
        for name, references in names.items():
            field = fields.get(name, ET.Element("missing"))
            shown = [(text(c, "leftValueReference"), text(c, "operator"), value(c, "rightValue"))
                     for c in field.iter(NS + "conditions")]
            check(f"{flow}: {name} shows only with a product that needs it", shown,
                  [(reference, "IsNull", "false") for reference in references])
            if len(references) > 1:
                check(f"{flow}: one such product is enough to show {name}",
                      text(field, "visibilityRule/conditionLogic"), "or")
            if text(field, "fieldType") == "InputField":
                check(f"{flow}: {name} is required", text(field, "isRequired"), "true")
        terms = fields.get("Number_of_Terms", ET.Element("missing"))
        check(f"{flow}: the number of terms starts at 1", value(terms, "defaultValue"), "1.0")
        # With no decimals the screen rounds 1.5 to 2 before the rule sees it.
        check(f"{flow}: the number of terms takes decimals, so the rule can refuse them", text(terms, "scale"), "2")
        check(f"{flow}: the number of terms is a whole number from 1 to the maximum of the Apex classes",
              text(terms, "validationRule/formulaExpression"),
              f"AND({{!Number_of_Terms}} >= 1, {{!Number_of_Terms}} <= {maximum}, "
              "FLOOR({!Number_of_Terms}) = {!Number_of_Terms})")
        check(f"{flow}: the message gives the same maximum",
              f"from 1 to {int(maximum):,}." in (text(terms, "validationRule/errorMessage") or ""), True)
        for name in [n for n in ("Order_Date", "Line_Start_Date", "Number_of_Terms") if n in fields]:
            check(f"{flow}: {name} is kept after Previous", text(fields[name], "inputsOnNextNavToAssocScrn"), "UseStoredValues")
    passed_on = named(flows["Add_QuoteLineItem_to_Quote"], "NumberOfTerms")
    check("the subflow does not round the number of terms before Apex checks it", text(passed_on, "scale"), "2")
    dates = {text(f, "name"): f for f in flows["RCA_Create_Quote_From_Contract"].iter(NS + "fields")}
    check("the start date starts at today", value(dates.get("Line_Start_Date", ET.Element("missing")), "defaultValue"),
          "$Flow.CurrentDate")


def test_one_time_agreement():
    root = load_flows()["Create_Sales_Agreement_From_Quote"]
    fields = {text(f, "name"): f for f in root.iter(NS + "fields")}
    for name, operator in (("End_Date", "EqualTo"), ("Schedule_Count", "NotEqualTo")):
        field = fields.get(name, ET.Element("missing"))
        shown = [(text(c, "leftValueReference"), text(c, "operator"), value(c, "rightValue"))
                 for c in field.iter(NS + "conditions")]
        check(f"{name} shows by the frequency", shown, [("Schedule_Frequency", operator, "Onetime")])
        check(f"{name} is required when it shows", text(field, "isRequired"), "true")
    check("the end date may be the start date, not a day before it",
          text(fields.get("End_Date", ET.Element("missing")), "validationRule/formulaExpression"),
          "{!End_Date} >= {!Start_Date}")
    count = fields.get("Schedule_Count", ET.Element("missing"))
    check("a schedule count below 1 is refused at the count, whatever else is chosen",
          (text(count, "validationRule/formulaExpression"), text(count, "validationRule/errorMessage")),
          ("{!Schedule_Count} >= 1", "<p>Enter a schedule count of 1 or more.</p>"))


def test_contract_prices_end_with_the_agreement():
    flows = load_flows()
    check("no manufacturing flow sets a contract's term",
          sorted(f"{flow}.{text(e, 'name')}" for flow, root in flows.items() for e in root
                 if any(text(i, "field") == "ContractTerm" for i in e.findall(NS + "inputAssignments"))
                 or any((text(i, "assignToReference") or "").endswith(".ContractTerm")
                        for i in e.findall(NS + "assignmentItems"))), [])
    update = named(flows["RC_Create_Contract_From_Quote"], "End_Contract_Prices")
    check("only a price with no end or a later one gets the agreement's end",
          ([(text(f, "field"), text(f, "operator"), value(f, "value")) for f in update.findall(NS + "filters")],
           text(update, "filterLogic"), text(update, "object")),
          ([("ContractId", "EqualTo", "outputContractId"), ("EndDate", "IsNull", "true"),
            ("EndDate", "GreaterThan", "LastPriceMoment")], "1 AND (2 OR 3)", "ContractItemPrice"))
    check("End_Contract_Prices sets the end and nothing else",
          [(text(i, "field"), value(i, "value")) for i in update.findall(NS + "inputAssignments")],
          [("EndDate", "LastPriceMoment")])
    end = named(flows["RC_Create_Contract_From_Quote"], "Get_Sales_Agreement_End")
    check("the prices end before the contract is linked",
          (text(end, "connector/targetReference"), text(update, "connector/targetReference")),
          ("End_Contract_Prices", "Update_Contract_SalesAgreementId_Field"))
    fields = {text(f, "name"): f for f in flows["Create_Sales_Agreement_From_Quote"].iter(NS + "fields")}
    for name, rule in (("Start_Date", "IF({!Create_Pricing_Contract}, {!Start_Date} <= {!PricingContractStart}, TRUE)"),
                       ("Create_Pricing_Contract",
                        "IF(AND({!Create_Pricing_Contract}, NOT(ISNULL({!lastLineStart})), NOT(ISNULL({!AgreementLastDay}))), "
                        "{!lastLineStart} <= {!AgreementLastDay}, TRUE)")):
        check(f"{name}: the screen checks the dates before the agreement is saved",
              text(fields.get(name, ET.Element("missing")), "validationRule/formulaExpression"), rule)
    check("the start date follows Create Pricing Contract, so the rule does not refuse a date nobody typed",
          value(fields.get("Start_Date", ET.Element("missing")), "defaultValue"), "AgreementStartDefault")
    # The words that tell the user what to do. A rule that is right and a message that is not still stops them.
    for name, path, words in (
            ("Start_Date", "validationRule/errorMessage",
             "<p>The pricing contract would start on {!PricingContractStart}, and it can't start before the sales agreement. "
             "Choose that date or an earlier one. A pricing contract starts on the current day in UTC (GMT), or on the first "
             "start date of a quote line if that is earlier.</p>"),
            ("End_Date", "validationRule/errorMessage", "<p>Enter an end date that is on or after the start date.</p>"),
            ("Create_Pricing_Contract", "validationRule/errorMessage",
             "<p>A quote line starts after the sales agreement ends, so its price can't be in the pricing contract. Make the "
             "agreement longer, or clear this box. A line without a start date counts as starting on the current day in UTC "
             "(GMT).</p>"),
            ("Contract_Price_End_Note", "fieldText",
             "<p>Every contract price ends with the sales agreement at the latest, also one-time and evergreen prices and the "
             "prices of longer terms. The quote lines keep their own terms.</p>")):
        check(f"{name}: the text of the screen", text(fields.get(name, ET.Element("missing")), path), words)
    root = flows["Create_Sales_Agreement_From_Quote"]
    dates = ("AgreementEndDate", "AgreementEndMonth", "AgreementLastDay", "AgreementStartDefault", "FirstLineStartNext",
             "LastLineStartNext", "LineStart", "PricingContractStart", "TodayInUtc", "firstLineStart", "lastLineStart")
    check("the dates are dates", [n for n in dates if text(named(root, n), "dataType") != "Date"], [])
    check("the first and last line start are empty until a line is read",
          [n for n in ("firstLineStart", "lastLineStart") if named(root, n).find(NS + "value") is not None], [])
    note = fields.get("Contract_Price_End_Note", ET.Element("missing"))
    check("the note shows with Create Pricing Contract",
          [(text(c, "leftValueReference"), text(c, "operator"), value(c, "rightValue"))
           for c in note.iter(NS + "conditions")], [("Create_Pricing_Contract", "EqualTo", "true")])


def test_step_error_screen():
    root = ET.parse(FLOWS / "RLM_MFG_Order_to_Svc_Contract_DRO_Task.flow-meta.xml").getroot()
    # Launch Flow on a fulfillment step shows the flow's own label as the heading of the window.
    check("the flow that a fulfillment step opens has a heading for its user",
          (text(root, "label"), text(root, "interviewLabel")),
          ("Create Service Contract from Order", "Create Service Contract from Order {!$Flow.CurrentDateTime}"))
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
