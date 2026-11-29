---
page_id: connect-responses-document-respons
title: Document Record
source_url: https://developer.salesforce.com/docs/revenue/clm-developer/guide/connect-responses-document-respons.html
release: 264
release_name: Winter '27
deliverable: clm_developer_guide
api_version: 68.0
section: Salesforce Contracts
parent_page: clm-apis-responses
legacy_page_id: connect_responses_document_respons.htm
fetched_at: 2026-11-29
---

# Document Record

Document record.

## Properties

| Property Name | Type | Description | Filter Group and Version | Available Version |
| --- | --- | --- | --- | --- |
| `additionalFields` | Map<String, String> | Additional fields related to document for custom implementation. | Big, 56.0 | 56.0 |
| `fileExtension` | String | The file extension of document. | Small, 56.0 | 56.0 |
| `name` | String | The name of document. | Small, 56.0 | 56.0 |
| `sourceId` | String | The source ID of document. | Small, 56.0 | 56.0 |
| `sourceType` | String | The source type of document. | Small, 56.0 | 56.0 |

## Response Example

```
{
    "documents": 
    [
       
        {
            "name":"docx-template",
            "sourceId": "800xx000000boTRAAY",
            "fileExtension":"docx",            
            "sourceType":"Content",
            "additionalFields":
                {
                    "key1": "value1"
                }
        },
        {
            "name":"annual-contract-doc",
            "sourceId": "800xx000000boQTFGS",
            "fileExtension":"pdf",            
            "sourceType":"Content",
            "additionalFields":
                {
                    "key1": "value1",
                    "key2": "value2"
                }
        }
    ]
}
```

---

> **Source attribution and limited-use note.** This file is a captured copy of publicly readable Salesforce developer documentation ([source](https://developer.salesforce.com/docs/revenue/clm-developer/guide/connect-responses-document-respons.html)), © Salesforce, Inc., kept in this repository as grounding material for people and AI agents. It is not an official or authoritative copy: the source URL is the system of record, and if this text differs from the live page, the live page wins. Do not republish it elsewhere without confirming Salesforce's terms.
