---
page_id: connect-resources-customer-community-user
title: Customer Community Resources
source_url: https://developer.salesforce.com/docs/revenue/clm-developer/guide/connect-resources-customer-community-user.html
release: 264
release_name: Winter '27
deliverable: clm_developer_guide
api_version: 68.0
section: Salesforce Contracts
parent_page: clm-apis-resources
legacy_page_id: connect_resources_customer_community_user.htm
fetched_at: 2026-11-29
---

# Customer Community Resources

Manage document control for Customer Community (CC) users by using Salesforce’s Contract Lifecycle Management (CLM). Using CLM, CC users can securely access the most recent contract document versions. Use the Contract Document Version resource to streamline document sharing for external reviews and digital signing, ensuring access is granted only for the latest and relevant contract versions in compliance with the user’s account and contract status.

Available resources are:

| Resource | Description |
| --- | --- |
| [`/connect/clm/cc/contract/${contractId}/contract-document-version` (GET)](./connect-resources-cc-user-contract-doc-version.md) | Get latest details of a contract document version based on a contract ID. |
| [`/connect/clm/cc/documentRecipient?contractDocumentVersion=${contractDocumentVersionId}` (GET)](./connect-resources-document-recipient.md) | Fetch recipient status for contract document versions to monitor e-signature progress and identify decline reasons. |

- 

**[Contract Document Version for Customer Community User (GET)](./connect-resources-cc-user-contract-doc-version.md)**

Get latest details of a contract document version based on a contract ID.

- 

**[Document Recipient (GET)](./connect-resources-document-recipient.md)**

Fetch recipient status for contract document versions to monitor e-signature progress and identify decline reasons.

---

> **Source attribution and limited-use note.** This file is a captured copy of publicly readable Salesforce developer documentation ([source](https://developer.salesforce.com/docs/revenue/clm-developer/guide/connect-resources-customer-community-user.html)), © Salesforce, Inc., kept in this repository as grounding material for people and AI agents. It is not an official or authoritative copy: the source URL is the system of record, and if this text differs from the live page, the live page wins. Do not republish it elsewhere without confirming Salesforce's terms.
