---
page_id: connect-responses-external-doc-creation-output
title: External Document Creation Output
source_url: https://developer.salesforce.com/docs/revenue/clm-developer/guide/connect-responses-external-doc-creation-output.html
release: 264
release_name: Winter '27
deliverable: clm_developer_guide
api_version: 68.0
section: Salesforce Contracts
parent_page: clm-apis-responses
legacy_page_id: connect_responses_external_doc_creation_output.htm
fetched_at: 2026-11-29
---

# External Document Creation Output

Output representation for the create external document request.

## Properties

| Property Name | Type | Description | Filter Group and Version | Available Version |
| --- | --- | --- | --- | --- |
| `externalDocumentDetails` | Object | Details of the external document record that is created. | Small, 58.0 | 58.0 |
| `isSuccess` | Boolean | Indicates whether the external document is created successful (`true`) or not (`false`). | Small, 58.0 | 58.0 |
| `message` | String | Provides a description of the error message in case of failure | Small, 58.0 | 58.0 |
| `ssoLinkUrl` | String | *<Need description>.* | Small, 58.0 | 58.0 |

## JSON Example

```
{
  "isSuccess": true,
  "message": "",
  "ssoLinkUrl": "",
  "ExternalDocumentDTO": {
    "contentVersionId": "",
    "ExternalDocumentId": "",
    "ExternalUserId": "",
    "referenceObjectId": "",
    "referenceObjectType": "",
    "url": "",
    "eTag": ""
  }
}
```

---

> **Source attribution and limited-use note.** This file is a captured copy of publicly readable Salesforce developer documentation ([source](https://developer.salesforce.com/docs/revenue/clm-developer/guide/connect-responses-external-doc-creation-output.html)), © Salesforce, Inc., kept in this repository as grounding material for people and AI agents. It is not an official or authoritative copy: the source URL is the system of record, and if this text differs from the live page, the live page wins. Do not republish it elsewhere without confirming Salesforce's terms.
