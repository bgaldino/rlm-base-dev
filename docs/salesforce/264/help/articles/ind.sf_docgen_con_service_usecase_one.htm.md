---
article_id: ind.sf_docgen_con_service_usecase_one.htm
title: "Example: Generating a Contract Document by Using Context Service"
source_url: https://help.salesforce.com/s/articleView?id=ind.sf_docgen_con_service_usecase_one.htm&type=5&release=264
release: 264
release_name: Winter '27
area: docgen
parent_article: ind.sf_docgen_con_service_docgen_one.htm
fetched_at: 2026-12-17
---

# Example: Generating a Contract Document by Using Context Service

Understand how Context Service can streamline contract document generation by mapping structured Salesforce data to template tokens. This setup supports dynamic content, hyperlinks, images, and live updates using a reusable context definition and mapping. Review the context definition structure, mapping, and JSON output that illustrate how Context Service can support contract document generation. It includes elements such as dynamic content, hyperlinks, images, and live updates by using a reusable context definition.

REQUIRED EDITIONS
Available in: Lightning Experience
Available in: Professional, Enterprise, Unlimited, and Developer Editions

A contract author needs to generate a customer-specific contract that includes account details, key dates, rich formatting such aslogos and hyperlinks, and editable status fields. Context Service makes this possible without Apex or custom data mappers.

Context Definition Structure

This table shows example nodes, attributes, and their purposes when defining a context structure for contract documents.

NODE	ATTRIBUTE	PURPOSE
Contract	StartDate	Show contract start date
Contract	DT_Status	Allow editable contract status
Contract	Name	Show customer account name
Contract	BillingCity	Include city in billing address
Contract	IMG_CompanyLogo_src (image)	Embed company logo
Contract	HYP_TermsLink (hyperlink)	Add terms and conditions link

Context Mapping Example

CONTEXT ATTRIBUTE	MAPPED FIELD IN SALESFORCE	TOKEN FORMAT IN TEMPLATE
StartDate	Contract.StartDate	{{StartDate}}
DT_Status (True-up)	Contract.Status	{{DT_Status}}
Acccount_Name	Contract.Account.Name	{{Account_Name}}
Billing_City	Contract.Account.BillingCity	{{Billing_City}}
IMG_CompanyLogo_src (Image)	Contract.CompanyLogoFileName	{{IMG_CompanyLogo}}
HYP_TermsLink_url(Hyperlink)	Contract.TermsURL	{{HYP_TermsLink}}
HYP_TermsLink_text (Hyperlink Label)	Contract.TermsText	{{HYP_TermsLink}}

Sample JSON Output

{
  "StartDate": "2025-08-01",
  "Name": "Acme Corporation",
  "Billing_City": "San Francisco",
  "IMG_CompanyLogo": {
    "src": "0697x00000XYZ123"
  }
},
  "HYP_TermsLink": {
    "url": "https://acme.com/terms",
    "text": "View Terms"
  },
  "DT_Status": {
    "objectId": "8007x00000ABC456",
    "objectName": "Contract",
    "fieldName": "Status",
    "fieldValue": "Draft"
  }
}

NOTE To use this context definition in a Document Generation Process (DGP), set Additional Input Type to Context Service and enter the Contract record ID as the Additional Input. This links the document generation process to the correct contract.

---

> **Source attribution and limited-use note.** This file is a captured copy of publicly readable Salesforce Help content ([source](https://help.salesforce.com/s/articleView?id=ind.sf_docgen_con_service_usecase_one.htm&type=5&release=264)), © Salesforce, Inc., kept in this repository as grounding material for people and AI agents. It is not an official or authoritative copy: the source URL is the system of record, and if this text differs from the live page, the live page wins. Do not republish it elsewhere without confirming Salesforce's terms.
