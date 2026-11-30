---
page_id: connect-resources-checkout-doc-version
title: Check Out Contract Document Version
source_url: https://developer.salesforce.com/docs/revenue/clm-developer/guide/connect-resources-checkout-doc-version.html
release: 264
release_name: Winter '27
deliverable: clm_developer_guide
api_version: 68.0
section: Salesforce Contracts
parent_page: connect-resources-clm-resources
legacy_page_id: connect_resources_checkout_doc_version.htm
fetched_at: 2026-11-29
---

# Check Out Contract Document Version

Check out a contract document version for modification.

## Resource

```
/connect/clm/contract-document-version/$CONTRACT_DOCUMENT_VERSION_ID/checkout
```

## Available Version

56.0

## HTTP Methods

POST

## Example for POST

```
https://YOUR_INSTANCE.salesforce.com/services/data/v68.0/connect/clm/contract-document-version/$0qtXXXXXXX/checkout
```

## Request Body for POST

**JSON Example**

```
{
  "templateId": "2dtxx000000004rAAA",
  "isExternalReviewImport": false,
  "externalReviewType": "OnlineMicrosoft365"
}
```

**Properties**

| Name | Type | Description | Required or Optional | Available Version |
| --- | --- | --- | --- | --- |
| `external​Review​Type` | String | Type of external review. Possible values are `OnlineMicrosoft365` or `OfflineMicrosoftWord`. | Optional | 60.0 |
| `isExternal​Review​Import` | Boolean | Indicates whether the checkout is for an external review import (`true`) or not (`false`). | Optional | 59.0 |
| `pdf​Document​Id` | String | ID for Contract PDF document. | Optional | 56.0 |
| `templateId` | String | Template ID with key prefix 2dt used to generate document. | Required | 56.0 |
| `word​Document​Id` | String | ID for Contract word document. | Optional | 56.0 |

## Response Body for POST

[Document Generate](./connect-responses-document-generate.md)

---

> **Source attribution and limited-use note.** This file is a captured copy of publicly readable Salesforce developer documentation ([source](https://developer.salesforce.com/docs/revenue/clm-developer/guide/connect-resources-checkout-doc-version.html)), © Salesforce, Inc., kept in this repository as grounding material for people and AI agents. It is not an official or authoritative copy: the source URL is the system of record, and if this text differs from the live page, the live page wins. Do not republish it elsewhere without confirming Salesforce's terms.
