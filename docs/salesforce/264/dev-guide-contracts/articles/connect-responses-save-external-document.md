---
page_id: connect-responses-save-external-document
title: Save External Document Output
source_url: https://developer.salesforce.com/docs/revenue/clm-developer/guide/connect-responses-save-external-document.html
release: 264
release_name: Winter '27
deliverable: clm_developer_guide
api_version: 68.0
section: Salesforce Contracts
parent_page: clm-apis-responses
legacy_page_id: connect_responses_save_external_document.htm
fetched_at: 2026-11-29
---

# Save External Document Output

Output representation for save external document operation.

## Properties

| Property Name | Type | Description | Filter Group and Version | Available Version |
| --- | --- | --- | --- | --- |
| `id` | String | ID of an external document. | Small, 58.0 | 58.0 |
| `isSuccess` | Boolean | The isSuccess flag for save external document operation. | Small, 58.0 | 58.0 |
| `message` | String | The response message for save external document. | Small, 58.0 | 58.0 |

## JSON Example

```
{
   "id":"XXXXXXXX",
    "isSuccess":true,
   "message":"XYZ"
}
```

---

> **Source attribution and limited-use note.** This file is a captured copy of publicly readable Salesforce developer documentation ([source](https://developer.salesforce.com/docs/revenue/clm-developer/guide/connect-responses-save-external-document.html)), © Salesforce, Inc., kept in this repository as grounding material for people and AI agents. It is not an official or authoritative copy: the source URL is the system of record, and if this text differs from the live page, the live page wins. Do not republish it elsewhere without confirming Salesforce's terms.
