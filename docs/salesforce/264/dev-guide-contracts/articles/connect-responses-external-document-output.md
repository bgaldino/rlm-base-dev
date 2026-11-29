---
page_id: connect-responses-external-document-output
title: External Document Output
source_url: https://developer.salesforce.com/docs/revenue/clm-developer/guide/connect-responses-external-document-output.html
release: 264
release_name: Winter '27
deliverable: clm_developer_guide
api_version: 68.0
section: Salesforce Contracts
parent_page: clm-apis-responses
legacy_page_id: connect_responses_external_document_output.htm
fetched_at: 2026-11-29
---

# External Document Output

Output representation of the details of an external document.

## Properties

| Property Name | Type | Description | Filter Group and Version | Available Version |
| --- | --- | --- | --- | --- |
| `contentVersionId` | String | ID of the salesforce content version. | Small, 58.0 | 58.0 |
| `externalDocumentId` | String | ID of the external document record. | Small, 58.0 | 58.0 |
| `externalUserId` | String | ID of an external user. | Small, 58.0 | 58.0 |
| `referenceObject` | String | API name for salesforce reference object. | Small, 58.0 | 58.0 |
| `referenceObjectId` | String | ID of the salesforce reference object. | Small, 58.0 | 58.0 |
| `url` | String | URL for the external document. | Small, 58.0 | 58.0 |

## JSON Example

```
{
    "contentVersionId":"",
    "externalDocumentId":""
    "externalUserId":""
    "referenceObjectId":""
    "referenceObject":""//ContractDocumentVersion”, “DocumentTemplate"
    "url":""
}
```

---

> **Source attribution and limited-use note.** This file is a captured copy of publicly readable Salesforce developer documentation ([source](https://developer.salesforce.com/docs/revenue/clm-developer/guide/connect-responses-external-document-output.html)), © Salesforce, Inc., kept in this repository as grounding material for people and AI agents. It is not an official or authoritative copy: the source URL is the system of record, and if this text differs from the live page, the live page wins. Do not republish it elsewhere without confirming Salesforce's terms.
