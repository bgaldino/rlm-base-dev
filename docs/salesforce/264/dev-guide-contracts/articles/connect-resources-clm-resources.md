---
page_id: connect-resources-clm-resources
title: CLM Resources
source_url: https://developer.salesforce.com/docs/revenue/clm-developer/guide/connect-resources-clm-resources.html
release: 264
release_name: Winter '27
deliverable: clm_developer_guide
api_version: 68.0
section: Salesforce Contracts
parent_page: clm-apis-resources
legacy_page_id: connect_resources_clm_resources.htm
fetched_at: 2026-11-29
---

# CLM Resources

Manage Salesforce Contracts CLM resources. Check in and check out a contract document. Get and delete content document details. Execute actions for a contract based on the status. Update and create contracts. Get and create contract document versions. Get the status of document generation process. Get the list of configured templates for a usage type. Get a list of actions possible for a particular contract. Lock and unlock an active contract document version. Change a template in a contract document version.

Available resources are:

| Resource | Description |
| --- | --- |
| [`/connect/clm/contract-document-version/$CONTRACT_DOCUMENT_VERSION_ID/​checkIn`](./connect-resources-checkin-doc-version.md) | Check in a contract document version using contract document version ID. |
| [`/connect/clm/contract-document-version/$CONTRACT_DOCUMENT_VERSION_ID/​checkout`](./connect-resources-checkout-doc-version.md) | Check out a contract document version for modification. |
| [`/connect/clm/contract-document-version/$CONTRACT_DOCUMENT_VERSION_ID/​content-documents`](./connect-resources-content-document-details.md) | Get content document details associated with a contract document version. |
| [`/connect/clm/contract/$CONTRACT_ID`](./connect-resources-contract-actions.md) | Execute possible actions for a contract based on the status. Actions can trigger work flows and change the status for a contract. |
| [`/connect/clm/contract`](./connect-resources-contracts.md) | Update and create contracts using the object ID. |
| [`/connect/clm/contract/$CONTRACT_ID/​contract-document-version`](./connect-resources-details-doc-version.md) | Get and create contract document versions. |
| [`/connect/clm/document-generation-process/status`](./connect-resources-doc-generation-process.md) | Get the status of document generation process for a given contract document version ID. |
| [`/connect/clm/document-template`](./connect-resources-doc-template.md) | Get the list of configured templates for a usage type. |
| [`/connect/clm/contract/$CONTRACT_ID/contract-actions`](./connect-resources-list-of-contract-actions.md) | Get the list of actions possible for a particular contract. |
| [`/connect/clm/contract-document-version/$CONTRACT_DOCUMENT_VERSION_ID/​lock`](./connect-resources-lock-doc-version.md) | Lock an active contract document version for modification. |
| [`/connect/clm/contract-document-version/$CONTRACT_DOCUMENT_VERSION_ID/​unlock`](./connect-resources-unlock-doc-version.md) | Unlock latest contract document version. |
| [`/connect/clm/contract-document-version/$CONTRACT_DOCUMENT_VERSION_ID`](./connect-resources-template-doc-version.md) | Change the template in a contract document version. |

- 

**[Check In Contract Document Version](./connect-resources-checkin-doc-version.md)**

Check in a contract document version using contract document version ID.

- 

**[Check Out Contract Document Version](./connect-resources-checkout-doc-version.md)**

Check out a contract document version for modification.

- 

**[Content Document Details (GET, DELETE, PATCH)](./connect-resources-content-document-details.md)**

Get content document details associated with a contract document version. Delete content document details associated with a contract document version. Update the content document details associated with a contract document version.

- 

**[Contracts (PATCH, POST)](./connect-resources-contracts.md)**

Update and create contracts using the object ID.

- 

**[Contract Actions](./connect-resources-contract-actions.md)**

Execute possible actions for a contract based on the status. Actions can trigger work flows and change the status for a contract.

- 

**[Contract Document Risk Analysis](./connect-resources-contract-risk-analysis.md)**

Start an asynchronous risk analysis for a contract document version, or get the status and results of the most recent risk analysis run.

- 

**[Contract Document Version Template](./connect-resources-template-doc-version.md)**

Change the template in a contract document version.

- 

**[Details of Contract Document Versions](./connect-resources-details-doc-version.md)**

Get and create contract document versions.

- 

**[Document Generation Process](./connect-resources-doc-generation-process.md)**

Get the status of document generation process for a given contract document version ID.

- 

**[Document Template](./connect-resources-doc-template.md)**

Get the list of configured templates for a usage type.

- 

**[List of Contract Actions](./connect-resources-list-of-contract-actions.md)**

Get the list of actions possible for a particular contract.

- 

**[Lock Document Version](./connect-resources-lock-doc-version.md)**

Lock an active contract document version for modification.

- 

**[Unlock Document Version](./connect-resources-unlock-doc-version.md)**

Unlock latest contract document version.

---

> **Source attribution and limited-use note.** This file is a captured copy of publicly readable Salesforce developer documentation ([source](https://developer.salesforce.com/docs/revenue/clm-developer/guide/connect-resources-clm-resources.html)), © Salesforce, Inc., kept in this repository as grounding material for people and AI agents. It is not an official or authoritative copy: the source URL is the system of record, and if this text differs from the live page, the live page wins. Do not republish it elsewhere without confirming Salesforce's terms.
